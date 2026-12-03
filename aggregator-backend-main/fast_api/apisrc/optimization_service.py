import math
import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, validator
import uvicorn


# =============================================================================
# FastAPI app
# =============================================================================
app = FastAPI(
    title="Aggregator Flexibility Optimization Service",
    description=(
        "Production-oriented flexibility optimization service for the aggregator app. "
        "The service separates training from operational runs: /optimization/retrain trains "
        "and stores a model artifact, /optimization/run uses the active model to generate "
        "day-ahead bids, dispatch plans and customer offers."
    ),
    version="5.0.0",
)


# =============================================================================
# In-memory stores
# Replace with persistent DB / object storage / model registry in production.
# =============================================================================
RUN_STORE: Dict[str, Dict[str, Any]] = {}
MODEL_STORE: Dict[str, Dict[str, Any]] = {}
ACTIVE_MODEL_ID: Optional[str] = None


# =============================================================================
# API schemas
# =============================================================================
class CustomerForecast(BaseModel):
    customer_id: str = Field(..., description="Customer/household identifier. Must match the model customer order.")
    load_forecast_kwh: List[float] = Field(..., description="96 forecasted load values in kWh, one per 15-minute MTU.")

    @validator("load_forecast_kwh")
    def validate_load_forecast(cls, v: List[float]) -> List[float]:
        if len(v) != 96:
            raise ValueError("load_forecast_kwh must contain exactly 96 values")
        if any((x is None) or (not np.isfinite(x)) or (x < 0) for x in v):
            raise ValueError("load_forecast_kwh must contain finite non-negative values")
        return v


class ForecastPayload(BaseModel):
    """
    Optional body for /optimization/run.

    If omitted, /optimization/run uses the current source adapter, which is CSV -> df_oper.
    Later, the aggregator app can send this payload directly or populate the same dataframe
    from a database/message bus without changing downstream endpoints.
    """

    price_forecast_eur_kwh: List[float] = Field(..., description="96 forecasted price values in €/kWh.")
    temperature_forecast_c: List[float] = Field(..., description="96 forecasted or expected temperature values in °C.")
    customers: List[CustomerForecast] = Field(..., description="Customer-level load forecasts.")

    @validator("price_forecast_eur_kwh", "temperature_forecast_c")
    def validate_96_values(cls, v: List[float]) -> List[float]:
        if len(v) != 96:
            raise ValueError("forecast arrays must contain exactly 96 values")
        if any((x is None) or (not np.isfinite(x)) for x in v):
            raise ValueError("forecast arrays must contain finite values")
        return v

    @validator("customers")
    def validate_customers(cls, v: List[CustomerForecast]) -> List[CustomerForecast]:
        if not v:
            raise ValueError("at least one customer forecast is required")
        ids = [c.customer_id for c in v]
        if len(ids) != len(set(ids)):
            raise ValueError("customer_id values must be unique")
        return v


class RetrainRequest(BaseModel):
    """
    Body for /optimization/retrain.

    In CSV mode, this selects the historical training period from the CSV.
    Later, the same dates can select the historical period from DB/API.
    """

    training_start: str = Field(..., description="Training start date, YYYY-MM-DD.")
    training_end: str = Field(..., description="Training end date, YYYY-MM-DD.")
    split_year: int = Field(2025, description="Year used for original Jan-Aug split logic if needed.")
    seed: int = Field(13, description="Random seed for reproducible training.")
    csv_path: Optional[str] = Field(None, description="Optional CSV path. If omitted, uses project data/df_1_group_1.csv.")
    notes: Optional[str] = Field(None, description="Free text notes for model registry metadata.")

    @validator("training_start", "training_end")
    def validate_dates(cls, v: str) -> str:
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("dates must be in YYYY-MM-DD format") from exc
        return v


class SettlementRequest(BaseModel):
    """
    Body for /optimization/runs/{run_id}/settlement.

    Current implementation performs price-based market clearing:
    a bid step is cleared when actual_price[mtu] >= bid_price.
    Optional fields are included for future physical settlement using metered delivery.
    """

    actual_prices_eur_kwh: List[float] = Field(..., description="96 realized market price values in €/kWh.")
    actual_loads_kwh: Optional[List[CustomerForecast]] = Field(None, description="Optional realized customer loads for physical settlement.")
    accepted_offers: Optional[List[Dict[str, Any]]] = Field(None, description="Optional accepted customer offers.")
    delivered_energy: Optional[List[Dict[str, Any]]] = Field(None, description="Optional delivered flexibility records.")

    @validator("actual_prices_eur_kwh")
    def validate_actual_prices(cls, v: List[float]) -> List[float]:
        if len(v) != 96:
            raise ValueError("actual_prices_eur_kwh must contain exactly 96 values")
        if any((x is None) or (not np.isfinite(x)) for x in v):
            raise ValueError("actual_prices_eur_kwh must contain finite values")
        return v


# =============================================================================
# Optimizer configuration and model artifact
# =============================================================================
@dataclass
class OptimizerConfig:
    n_peak: int = 16
    n_low: int = 16
    incentives: Tuple[float, ...] = (0.00, 0.03, 0.06, 0.09, 0.12, 0.15, 0.18)
    agg_targets: Tuple[float, ...] = (0.45, 0.55, 0.65)
    max_steps_per_day: int = 6
    fallback_q_frac: float = 0.50
    fallback_bid_q: float = 0.50
    alpha_cvar: float = 0.20
    steps_per_curve: int = 5
    mc_samples: int = 400
    max_downshift_frac_per_mtu: float = 0.30
    min_load_mtu: float = 0.0
    eps0: float = 0.15
    eps_min: float = 0.02
    eps_tau: float = 60.0
    low_spread_stop: float = 0.04
    penalty_under: float = 0.02
    max_offers_per_day_per_customer: int = 8
    warmup_days: int = 21
    warmup_p_force_nonzero: float = 0.60
    warmup_min_nonzero_arm: int = 1
    d_feat: int = 8


class DataDrivenCustomer:
    def __init__(self, flex_day: float, sensitivity: float, curvature: float, eve_bias: float, weekend_mult: float, noise_rel: float):
        self.flex_day = float(flex_day)
        self.sensitivity = float(sensitivity)
        self.curvature = float(curvature)
        self.eve_bias = float(eve_bias)
        self.weekend_mult = float(weekend_mult)
        self.noise_rel = float(noise_rel)

    def ctx_scale(self, hour_peak: float, dow: int) -> float:
        s = math.sin(2 * math.pi * hour_peak / 24.0)
        scale = 1.0 + max(0.0, self.eve_bias * s)
        if dow in (5, 6):
            scale *= self.weekend_mult
        return scale

    def exp_shift(self, incentive: float, hour_peak: float, dow: int) -> float:
        if incentive <= 1e-12:
            return 0.0
        base = self.flex_day * self.ctx_scale(hour_peak, dow)
        resp = base * (1 - math.exp(-self.sensitivity * incentive)) ** self.curvature
        return float(min(resp, 0.35 * self.flex_day))

    def realized(self, incentive: float, hour_peak: float, dow: int, rng: np.random.Generator) -> float:
        """Historical training simulation only; operational run does not require future actual loads."""
        if incentive <= 1e-12:
            return 0.0
        mu = self.exp_shift(incentive, hour_peak, dow)
        sigma = max(0.05, self.noise_rel) * max(0.05, mu)
        eps = max(-0.8 * mu, rng.normal(0, sigma))
        return max(0.0, mu + eps)


class LinTS:
    def __init__(self, actions: Tuple[float, ...], d: int, v: float = 0.4, l2: float = 1.0):
        self.actions = list(actions)
        self.K = len(self.actions)
        self.d = d
        self.v = v
        self.A = [np.eye(d) * l2 for _ in range(self.K)]
        self.b = [np.zeros((d,)) for _ in range(self.K)]

    def update(self, k: int, x: np.ndarray, r: float) -> None:
        x = x.reshape(-1,)
        self.A[k] += np.outer(x, x)
        self.b[k] += r * x


class OnlineVar:
    def __init__(self):
        self.n = 0
        self.mean = 0.0
        self.M2 = 0.0

    def update(self, x: float) -> None:
        self.n += 1
        dx = x - self.mean
        self.mean += dx / self.n
        self.M2 += dx * (x - self.mean)

    def var(self) -> float:
        return (self.M2 / (self.n - 1)) if self.n > 1 else 0.0

    def std(self, floor: float = 0.005) -> float:
        return max(floor, math.sqrt(self.var()))


# =============================================================================
# Data source adapter: CSV now, DB/API/request later
# =============================================================================
def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_csv_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "df_1_group_1.csv"


def default_output_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "outputs"


def parse_date(date_str: str):
    try:
        return pd.to_datetime(date_str).date()
    except Exception as exc:
        raise ValueError("date must be in YYYY-MM-DD format") from exc


# IMPORTANT FOR DB INTEGRATION:
# Every data source, whether CSV, PostgreSQL, API, or message bus, must be converted
# to this exact dataframe schema before entering the optimizer:
#
# datetime | customer_1 | customer_2 | ... | temp_c | mcp_price
#
# Rules:
# - One row per 15-minute MTU.
# - Exactly 96 rows per complete day.
# - Customer columns must be placed between datetime and temp_c.
# - temp_c and mcp_price must exist.
# - All customer load values must be numeric kWh.
# - mcp_price must be in EUR/kWh.
# - temp_c must be in Celsius.
#
# The optimizer should not know whether the data came from CSV or DB.

def prepare_service_df(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalizes any source into optimizer-compatible dataframe format:
        datetime | customer columns | temp_c | ... | mcp_price

    This is the only layer that should change when replacing CSV with DB/API.
    """
    for col in ["datetime", "mcp_price", "temp_c"]:
        if col not in df.columns:
            raise ValueError(f"Missing required column: {col}")

    df = df.copy()
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    df = df.dropna(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)

    cols = list(df.columns)
    i_dt = cols.index("datetime")
    i_temp = cols.index("temp_c")
    if i_temp <= i_dt + 1:
        raise ValueError("No customer/load columns found between datetime and temp_c")

    cust_cols = cols[i_dt + 1:i_temp]
    for col in cust_cols + ["mcp_price", "temp_c"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    if df[cust_cols + ["mcp_price", "temp_c"]].isna().any().any():
        raise ValueError("Input contains NaN/non-numeric values in load, mcp_price or temp_c")

    df["date"] = df["datetime"].dt.date
    counts = df.groupby("date").size()
    good_days = counts[counts == 96].index
    df = df[df["date"].isin(good_days)].sort_values("datetime").reset_index(drop=True)
    df["slot"] = df.groupby("date").cumcount().astype(int)
    return df


def get_customer_columns(df: pd.DataFrame) -> List[str]:
    cols = list(df.columns)
    i_dt = cols.index("datetime")
    i_temp = cols.index("temp_c")
    return cols[i_dt + 1:i_temp]


#This should be deleted as soon as the DB integration is ready
def load_csv_as_df(csv_path: Optional[str] = None) -> pd.DataFrame:
    path = Path(csv_path) if csv_path else default_csv_path()
    if not path.exists():
        raise ValueError(f"CSV not found: {path}")
    return prepare_service_df(pd.read_csv(path))


# DB integration point:
# Replace this function, or add build_training_df_from_db(...), so that it fetches
# historical measured data from the database for training_start <= datetime <= training_end.
#
# Required returned dataframe:
# datetime | customer columns | temp_c | mcp_price
#
# Training uses historical measured load per customer/device.
# It also needs historical mcp_price and temp_c for each 15-minute slot.
def build_training_df(training_start: str, training_end: str, csv_path: Optional[str] = None) -> Tuple[pd.DataFrame, str]:
    """Current training adapter: CSV -> historical training dataframe."""
    start = parse_date(training_start)
    end = parse_date(training_end)
    if end < start:
        raise ValueError("training_end must be >= training_start")

    df_all = load_csv_as_df(csv_path)
    df_train = df_all[(df_all["date"] >= start) & (df_all["date"] <= end)].copy().sort_values("datetime").reset_index(drop=True)
    if len(df_train) == 0:
        raise ValueError("No training rows found for requested period")

    return df_train, str(Path(csv_path) if csv_path else default_csv_path())



# OPERATIONAL DATA ADAPTER:
# Current implementation reads one target day from CSV and treats those values
# as forecast proxies.
#
# For a day-ahead run, this must return the forecasted next-day dataframe:
# - 96 rows for the requested date
# - forecast load per customer/device in kWh
# - forecast mcp_price in EUR/kWh
# - forecast temp_c in Celsius
# This should be forecast data, not realized historical measurements,
# when running a real day-ahead optimization.
def build_operational_df_from_csv(date: str, csv_path: Optional[str] = None) -> Tuple[pd.DataFrame, str]:
    """
    Current operational adapter: CSV -> target-day dataframe.
    The selected day values are treated as forecast proxies until real forecasts are connected.
    """
    target = parse_date(date)
    df_all = load_csv_as_df(csv_path)
    df_oper = df_all[df_all["date"] == target].copy().sort_values("datetime").reset_index(drop=True)
    if len(df_oper) != 96:
        raise ValueError(f"Target date {date} must have exactly 96 rows. Found {len(df_oper)}.")
    return df_oper, str(Path(csv_path) if csv_path else default_csv_path())


# Instead of reading from CSV/DB, the caller can send the forecasts directly
# in the request body.
#
# The DB adapter should eventually build the same structure internally:
# 96 price values, 96 temperature values, and 96 load values per customer.

# payload customer IDs must match model["customer_cols"] exactly.
def build_operational_df_from_payload(date: str, payload: ForecastPayload, model_customer_cols: List[str]) -> pd.DataFrame:
    """Future operational adapter: request body -> target-day dataframe."""
    datetimes = pd.date_range(start=pd.Timestamp(date), periods=96, freq="15min")
    provided = [c.customer_id for c in payload.customers]
    if provided != model_customer_cols:
        raise ValueError(
            "Payload customer IDs must match active model customer columns exactly and in the same order. "
            f"model={model_customer_cols}, payload={provided}"
        )

    data: Dict[str, Any] = {"datetime": datetimes}
    for customer in payload.customers:
        data[customer.customer_id] = customer.load_forecast_kwh
    data["temp_c"] = payload.temperature_forecast_c
    data["mcp_price"] = payload.price_forecast_eur_kwh
    return prepare_service_df(pd.DataFrame(data))


# =============================================================================
# Math helpers
# =============================================================================
def iqr(a: np.ndarray, axis: int = 0) -> np.ndarray:
    q75 = np.nanquantile(a, 0.75, axis=axis)
    q25 = np.nanquantile(a, 0.25, axis=axis)
    return q75 - q25


def cyc_feat(x: float, period: float) -> Tuple[float, float]:
    return (math.sin(2 * math.pi * x / period), math.cos(2 * math.pi * x / period))


def gini(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=float)
    if np.allclose(x.sum(), 0.0):
        return 0.0
    x = np.sort(x)
    n = x.size
    cumx = np.cumsum(x)
    return float((n + 1 - 2 * np.sum(cumx) / cumx[-1]) / n)


def cvar_of_profits(samples: np.ndarray, alpha: float) -> float:
    s = np.sort(samples)
    idx = max(1, int(math.ceil(alpha * len(s))))
    tail = s[:idx]
    return float(tail.mean()) if len(tail) > 0 else 0.0


def parse_bid_steps(steps: str) -> List[Dict[str, float]]:
    if not steps:
        return []
    out: List[Dict[str, float]] = []
    for item in str(steps).split(";"):
        if not item.strip():
            continue
        q_str, p_str = item.split("@")
        out.append({"quantity_kwh": float(q_str), "price_eur_kwh": float(p_str)})
    return out


def build_day_plan(df_oper: pd.DataFrame, pairs_df: pd.DataFrame, target_date_str: str) -> pd.DataFrame:
    target_date = parse_date(target_date_str)
    day_df = df_oper.copy()
    if "date" not in day_df.columns:
        day_df["date"] = day_df["datetime"].dt.date
    if "slot" not in day_df.columns:
        day_df["slot"] = day_df.groupby("date").cumcount().astype(int)

    day_df = day_df[day_df["date"] == target_date].copy().sort_values("datetime")
    if len(day_df) != 96:
        raise ValueError(f"Target day {target_date_str} not available as complete day. Found {len(day_df)} rows.")

    plan = day_df[["datetime", "slot", "mcp_price", "temp_c"]].copy()
    plan["bids_steps"] = ""
    plan["bid_Q_total"] = 0.0
    plan["incentive_avg_pred"] = 0.0
    plan["offers_sent"] = 0
    plan["pct_zero_incentive"] = 0.0
    plan["target_clear"] = 0.0
    plan["t_low"] = -1

    pday = pairs_df[pairs_df["date"] == str(target_date)].copy()
    for _, row in pday.iterrows():
        tp = int(row["t_peak"])
        tl = int(row["t_low"])
        steps = str(row.get("bid_steps", "") or "")

        plan.loc[plan["slot"] == tp, "bids_steps"] = steps
        plan.loc[plan["slot"] == tp, "t_low"] = tl
        plan.loc[plan["slot"] == tp, "incentive_avg_pred"] = float(row.get("incentive_avg_pred", 0.0))
        plan.loc[plan["slot"] == tp, "offers_sent"] = int(row.get("offers_sent", 0))
        plan.loc[plan["slot"] == tp, "pct_zero_incentive"] = float(row.get("pct_zero_incentive", 0.0))
        plan.loc[plan["slot"] == tp, "target_clear"] = float(row.get("target_clear", 0.0))

        if steps.strip():
            qtot = 0.0
            for item in steps.split(";"):
                q_str, _ = item.split("@")
                qtot += float(q_str)
            plan.loc[plan["slot"] == tp, "bid_Q_total"] = qtot

    return plan


# =============================================================================
# Training: historical dataframe -> model artifact
# =============================================================================
def train_model_artifact(
    df_train: pd.DataFrame,
    training_start: str,
    training_end: str,
    split_year: int = 2025,
    seed: int = 13,
    config: Optional[OptimizerConfig] = None,
) -> Dict[str, Any]:
    """
    Trains the learning brain once and returns a reusable model artifact.

    What it calculates:
    - customer flexibility parameters from historical load
    - trained customer incentive bandits
    - trained aggregator target-clearing bandit
    - customer shift-noise estimators
    - historical price buffer used for probabilistic price quantiles
    """
    cfg = config or OptimizerConfig()
    rng = np.random.default_rng(seed)
    random.seed(seed)

    df_train = prepare_service_df(df_train)
    cust_cols = get_customer_columns(df_train)
    n_cust = len(cust_cols)

    train_days = list(sorted(df_train["date"].unique()))
    if not train_days:
        raise ValueError("No complete training days available")

    n_days = len(train_days)
    Y = df_train[cust_cols].to_numpy(dtype=float).reshape(n_days, 96, n_cust)
    Y = np.where(np.isfinite(Y), Y, np.nan)
    Y = np.where(Y < 0, 0.0, Y)

    # Customer parameter estimation.
    eve_idx = np.arange(17 * 4, 23 * 4)
    daily_total = np.nansum(Y, axis=1)
    eve_total = np.nansum(Y[:, eve_idx, :], axis=1)

    dows = np.array([pd.Timestamp(d).weekday() for d in train_days])
    is_weekend = np.isin(dows, [5, 6])

    eve_slot_iqr = iqr(Y[:, eve_idx, :], axis=0)
    eve_slot_med = np.nanmedian(Y[:, eve_idx, :], axis=0)
    var_proxy = np.nanmedian(eve_slot_iqr / (eve_slot_med + 1e-6), axis=0)
    var_proxy = np.clip(var_proxy, 0.0, 3.0)
    var01 = var_proxy / (var_proxy + 1.0)

    eve_share = np.nanmedian(eve_total / (daily_total + 1e-9), axis=0)
    eve_share = np.clip(eve_share, 0.0, 1.0)

    wk_eve = np.nanmedian(eve_total[is_weekend, :], axis=0) if np.any(is_weekend) else np.nanmedian(eve_total, axis=0)
    wd_eve = np.nanmedian(eve_total[~is_weekend, :], axis=0) if np.any(~is_weekend) else np.nanmedian(eve_total, axis=0)
    weekend_mult = np.clip((wk_eve + 1e-6) / (wd_eve + 1e-6), 1.0, 1.35)

    base_daily = np.nanmedian(daily_total, axis=0)
    finite_base = base_daily[np.isfinite(base_daily)]
    fallback_base = np.nanmedian(finite_base) if len(finite_base) else 1.0
    base_daily = np.where(np.isfinite(base_daily), base_daily, fallback_base)

    flex_day = 0.25 * base_daily * (0.6 + 1.4 * eve_share) * (0.4 + 1.2 * var01)
    flex_day = np.clip(flex_day, 0.15, 0.20 * base_daily)

    sensitivity = np.clip(0.6 + 2.0 * (0.55 * var01 + 0.45 * eve_share), 0.5, 3.0)
    curvature = np.clip(0.9 - 0.35 * var01, 0.45, 1.0)
    eve_bias = np.clip(0.05 + 0.30 * np.clip((eve_share - 0.15) / 0.45, 0.0, 1.0), 0.05, 0.35)

    eve_slot_std = np.nanmedian(np.nanstd(Y[:, eve_idx, :], axis=0), axis=0)
    noise_rel = np.clip((eve_slot_std / (np.nanmedian(Y[:, eve_idx, :], axis=(0, 1)) + 1e-6)), 0.10, 0.60)

    customers = [
        DataDrivenCustomer(flex_day[i], sensitivity[i], curvature[i], eve_bias[i], weekend_mult[i], noise_rel[i])
        for i in range(n_cust)
    ]

    # Model state.
    cust_bandits = [LinTS(cfg.incentives, d=cfg.d_feat, v=0.4, l2=1.0) for _ in range(n_cust)]
    agg_bandit = LinTS(cfg.agg_targets, d=cfg.d_feat, v=0.5, l2=1.0)
    cust_shift_noise = [[OnlineVar() for _ in range(len(cfg.incentives))] for _ in range(n_cust)]

    day_to_idx = {d: i for i, d in enumerate(train_days)}

    def eps_schedule(day_index: int) -> float:
        return max(cfg.eps_min, cfg.eps0 * math.exp(-day_index / cfg.eps_tau))

    def mtu_cap_hist(day, tp: int, ci: int) -> float:
        day_idx = day_to_idx.get(day)
        if day_idx is None:
            return 0.0
        load = float(Y[day_idx, tp, ci])
        if (not np.isfinite(load)) or (load < cfg.min_load_mtu):
            return 0.0
        return cfg.max_downshift_frac_per_mtu * load

    def build_forecast_quantiles(past_actual_prices: List[np.ndarray], base_sigma: float = 0.006, K: int = 7):
        if len(past_actual_prices) == 0:
            mu = np.ones(96) * df_train["mcp_price"].mean()
            sigma = np.ones(96) * 0.01
        else:
            last_K = past_actual_prices[-min(K, len(past_actual_prices)):]
            stack = np.vstack(last_K)
            mu = np.nanmean(stack, axis=0)
            sigma = np.nanstd(stack, axis=0)
            sigma = np.maximum(sigma, base_sigma)
        qdict = {}
        zgrid = np.random.normal(0, 1, 20000)
        for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]:
            z = float(np.quantile(zgrid, q))
            qdict[q] = mu + z * sigma
        return mu, qdict, sigma

    def expected_shift(ci: int, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(cust_bandits[ci].A[a_idx])
        mu = Ainv @ cust_bandits[ci].b[a_idx]
        m = max(0.0, float(mu @ x))
        return min(m, customers[ci].flex_day)

    def ts_sample_shift(bandit: LinTS, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(bandit.A[a_idx])
        mu = Ainv @ bandit.b[a_idx]
        theta = rng.multivariate_normal(mu, (bandit.v ** 2) * Ainv)
        return max(0.0, float(theta @ x))

    def select_target_clear(x: np.ndarray, eps: float) -> Tuple[float, int]:
        if rng.random() < eps:
            k = int(rng.integers(0, len(cfg.agg_targets)))
            return cfg.agg_targets[k], k
        scores = []
        for k in range(len(cfg.agg_targets)):
            Ainv = np.linalg.inv(agg_bandit.A[k])
            mu = Ainv @ agg_bandit.b[k]
            theta = rng.multivariate_normal(mu, (agg_bandit.v ** 2) * Ainv)
            scores.append(theta @ x)
        k = int(np.argmax(scores))
        return cfg.agg_targets[k], k

    def select_incentive(ci: int, x: np.ndarray, spread_fore: float, p_clear_hat: float, eps: float) -> Tuple[float, int]:
        if rng.random() < eps:
            a_idx = int(rng.integers(0, len(cfg.incentives)))
            return cfg.incentives[a_idx], a_idx
        best_score = -1e18
        best_a_idx = 0
        for a_idx, a in enumerate(cfg.incentives):
            s_hat = ts_sample_shift(cust_bandits[ci], a_idx, x)
            s_hat = min(s_hat, customers[ci].flex_day)
            unit_margin = spread_fore * p_clear_hat - a
            score = s_hat * unit_margin
            if score > best_score:
                best_score = score
                best_a_idx = a_idx
        return cfg.incentives[best_a_idx], best_a_idx

    def sample_delivered_Q(assignments, x, day, tp):
        Q = 0.0
        for _, lst in assignments.items():
            for (ci, a_idx) in lst:
                m = expected_shift(ci, a_idx, x)
                s = cust_shift_noise[ci][a_idx].std(floor=0.005)
                q = max(0.0, rng.normal(m, s))
                q = min(q, customers[ci].flex_day)
                q = min(q, mtu_cap_hist(day, tp, ci))
                Q += q
        return Q

    def choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, day, tp, spread_z, target_clear):
        if cfg.steps_per_curve <= 0 or Q_total_pred <= 1e-6:
            return []
        if spread_z < 0.30:
            max_steps = 1
        elif spread_z < 0.80:
            max_steps = 2
        elif spread_z < 1.50:
            max_steps = 3
        else:
            max_steps = cfg.steps_per_curve

        mu_p, mu_l = q_peak[0.5], q_low[0.5]
        sig_p = max(0.003, (q_peak[0.9] - q_peak[0.1]) / (2 * 1.2816))
        sig_l = max(0.003, (q_low[0.9] - q_low[0.1]) / (2 * 1.2816))
        zgrid = np.random.normal(0, 1, 100000)

        def ppf(p):
            return float(np.quantile(zgrid, p))

        p_targets = np.array([target_clear + 0.15, target_clear + 0.05, target_clear - 0.05, target_clear - 0.15, target_clear - 0.25])
        p_targets = np.clip(p_targets, 0.15, 0.90)[:max_steps]
        cand_bids = [mu_p + sig_p * ppf(1.0 - p) for p in p_targets]

        p_peak_s = rng.normal(mu_p, sig_p, size=cfg.mc_samples)
        p_low_s = rng.normal(mu_l, sig_l, size=cfg.mc_samples)
        spread_s = np.maximum(0.0, p_peak_s - p_low_s)
        Q_deliv_s = np.array([sample_delivered_Q(assignments, x, day, tp) for _ in range(cfg.mc_samples)])

        best_cvar = -1e18
        best_n = 0
        for n in range(1, max_steps + 1):
            q_chunk = Q_total_pred / n
            Q_cleared = np.zeros(cfg.mc_samples)
            for i in range(n):
                Q_cleared += q_chunk * (p_peak_s > cand_bids[i])
            Q_exec = np.minimum(Q_deliv_s, Q_cleared)
            under = np.maximum(0.0, Q_cleared - Q_deliv_s)
            profit_s = (spread_s - incentive_avg) * Q_exec - cfg.penalty_under * under
            cvar = cvar_of_profits(profit_s, cfg.alpha_cvar)
            if cvar > best_cvar:
                best_cvar = cvar
                best_n = n
        if best_n > 0:
            q_chunk = Q_total_pred / best_n
            return [(q_chunk, cand_bids[i]) for i in range(best_n)]
        return []

    # Historical training loop.
    past_actual_prices: List[np.ndarray] = []
    train_metrics: List[Dict[str, Any]] = []

    for di, day in enumerate(train_days):
        day_df = df_train[df_train["date"] == day].copy()
        actual = day_df["mcp_price"].to_numpy(float)
        temp = day_df["temp_c"].to_numpy(float)
        if np.isnan(temp).any():
            fill_val = np.nanmean(temp) if np.isfinite(temp).any() else 15.0
            temp = np.where(np.isfinite(temp), temp, fill_val)

        mu, qfore, _ = build_forecast_quantiles(past_actual_prices, base_sigma=0.006, K=7)
        peak_idx = list(np.argsort(mu)[-cfg.n_peak:])
        low_idx = list(np.argsort(mu)[:cfg.n_low])
        peak_idx.sort()
        low_idx.sort()

        pairs_scored = []
        for tp, tl in zip(reversed(peak_idx), low_idx):
            spread_fore_med = float(qfore[0.5][tp] - qfore[0.5][tl])
            pairs_scored.append((tp, tl, spread_fore_med))
        pairs_scored.sort(key=lambda t: t[2], reverse=True)
        pairs_scored = pairs_scored[: min(cfg.max_steps_per_day, len(pairs_scored))]

        eps_base = eps_schedule(di)
        offers_today = np.zeros(n_cust, dtype=int)
        daily_profit = 0.0
        daily_Q_pred = 0.0

        hist_spreads = [mu[tp] - mu[tl] for tp, tl, _ in pairs_scored]
        m_spread = float(np.mean(hist_spreads)) if hist_spreads else 0.0
        s_spread = float(np.std(hist_spreads)) + 1e-6
        m_temp = float(np.mean(temp))
        s_temp = float(np.std(temp)) + 1e-6

        for tp, tl, _ in pairs_scored:
            dow = pd.Timestamp(day).weekday()
            hour_peak = (tp * 15) / 60.0
            spread_mu = mu[tp] - mu[tl]
            z = (spread_mu - m_spread) / s_spread
            hs, hc = cyc_feat(hour_peak, 24.0)
            ds, dc = cyc_feat(dow, 7.0)
            zt = (temp[tp] - m_temp) / s_temp
            x = np.array([1.0, z, z * z, hs, hc, ds, dc, zt], float)

            eps_target = max(cfg.eps_min, eps_base * 0.5)
            eps_incent = max(cfg.eps_min, eps_base * (0.5 if z > 1.0 else 1.0))
            target_clear, target_idx = select_target_clear(x, eps=eps_target)
            p_clear_hat = float(target_clear)
            spread_fore = max(0.0, float(qfore[0.5][tp] - qfore[0.5][tl]))

            assignments: Dict[float, List[Tuple[int, int]]] = {}
            if spread_fore < cfg.low_spread_stop:
                a0_idx = list(cfg.incentives).index(0.00)
                for ci in range(n_cust):
                    assignments.setdefault(0.00, []).append((ci, a0_idx))
            else:
                for ci in range(n_cust):
                    if offers_today[ci] >= cfg.max_offers_per_day_per_customer:
                        a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                    else:
                        a, a_idx = select_incentive(ci, x, spread_fore, p_clear_hat, eps_incent)
                        if di < cfg.warmup_days:
                            if rng.random() < cfg.warmup_p_force_nonzero and a <= 1e-12:
                                a_idx = cfg.warmup_min_nonzero_arm
                                a = cfg.incentives[a_idx]
                            if spread_fore * p_clear_hat - a <= 0.0:
                                a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                        else:
                            s_mean = min(expected_shift(ci, a_idx, x), mtu_cap_hist(day, tp, ci))
                            if s_mean * (spread_fore * p_clear_hat - a) <= 0.0:
                                a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                    assignments.setdefault(a, []).append((ci, a_idx))
                    if a > 1e-12:
                        offers_today[ci] += 1

            Q_total_pred = 0.0
            cost_total_pred = 0.0
            for a, lst in assignments.items():
                for (ci, a_idx) in lst:
                    s = min(expected_shift(ci, a_idx, x), mtu_cap_hist(day, tp, ci))
                    Q_total_pred += s
                    cost_total_pred += a * s
            incentive_avg = (cost_total_pred / Q_total_pred) if Q_total_pred > 1e-9 else 0.0

            q_peak = {q: float(qfore[q][tp]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
            q_low = {q: float(qfore[q][tl]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
            steps = choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, day, tp, z, target_clear)
            if not steps and spread_fore >= cfg.low_spread_stop and Q_total_pred > 1e-9:
                steps = [(float(max(0.0, cfg.fallback_q_frac * Q_total_pred)), float(q_peak[cfg.fallback_bid_q]))]

            realized_shifts = np.zeros(n_cust, float)
            inc_cost_total = 0.0
            for a, lst in assignments.items():
                for (ci, a_idx) in lst:
                    shift_i = customers[ci].realized(a, hour_peak, dow, rng)
                    shift_i = min(shift_i, mtu_cap_hist(day, tp, ci))
                    realized_shifts[ci] += shift_i
                    cust_bandits[ci].update(a_idx, x, shift_i)
                    pred_mean = expected_shift(ci, a_idx, x)
                    cust_shift_noise[ci][a_idx].update(shift_i - pred_mean)
                    inc_cost_total += a * shift_i

            Q_realized = float(realized_shifts.sum())
            p_peak = float(actual[tp])
            p_low = float(actual[tl])
            spread_real = max(0.0, p_peak - p_low)
            Q_cleared = 0.0
            steps_sorted = sorted(steps, key=lambda t: t[1]) if steps else []
            for qk, bk in steps_sorted:
                if p_peak >= bk:
                    Q_cleared += float(qk)
            Q_exec = min(Q_realized, Q_cleared)
            exec_frac = (Q_exec / Q_realized) if Q_realized > 1e-9 else 0.0
            revenue = spread_real * Q_exec
            inc_cost_exec = inc_cost_total * exec_frac
            under_delivery = max(0.0, Q_cleared - Q_realized)
            penalty = cfg.penalty_under * under_delivery
            profit_pair = revenue - inc_cost_exec - penalty
            agg_bandit.update(target_idx, x, profit_pair)
            daily_profit += profit_pair
            daily_Q_pred += Q_total_pred

        past_actual_prices.append(actual)
        for b in cust_bandits:
            b.v = max(0.25, b.v * 0.995)
        agg_bandit.v = max(0.25, agg_bandit.v * 0.997)
        train_metrics.append({"date": str(day), "profit": float(daily_profit), "Q_pred_sum": float(daily_Q_pred)})

    model_artifact = {
        "model_id": f"model-{uuid.uuid4().hex[:8]}",
        "created_at": utc_now(),
        "training_start": training_start,
        "training_end": training_end,
        "split_year": split_year,
        "seed": seed,
        "customer_cols": cust_cols,
        "n_customers": n_cust,
        "config": cfg,
        "customers": customers,
        "cust_bandits": cust_bandits,
        "agg_bandit": agg_bandit,
        "cust_shift_noise": cust_shift_noise,
        "past_actual_prices": past_actual_prices,
        "train_metrics_df": pd.DataFrame(train_metrics),
    }
    return model_artifact


# =============================================================================
# Operational run: df_oper + trained model -> day plan / dispatch / bids / offers
# =============================================================================
def run_operational_optimization(
    df_oper: pd.DataFrame,
    model: Dict[str, Any],
    target_date_str: str,
    seed: int = 13,
    save_outputs: bool = True,
    out_prefix: str = "group1",
) -> Dict[str, Any]:
    """
    Uses an already-trained model to produce operational outputs for one target day.

    Calculates:
    - day-level bid plan
    - pair log with bid steps
    - customer-level dispatch plan
    - customer offers
    - operational metrics
    """
    rng = np.random.default_rng(seed)
    cfg: OptimizerConfig = model["config"]
    customers: List[DataDrivenCustomer] = model["customers"]
    cust_bandits: List[LinTS] = model["cust_bandits"]
    agg_bandit: LinTS = model["agg_bandit"]
    cust_shift_noise: List[List[OnlineVar]] = model["cust_shift_noise"]
    past_actual_prices: List[np.ndarray] = model["past_actual_prices"]
    cust_cols: List[str] = model["customer_cols"]

    df_oper = prepare_service_df(df_oper)
    if get_customer_columns(df_oper) != cust_cols:
        raise ValueError("Operational dataframe customer columns do not match active model")

    target_date = parse_date(target_date_str)
    day_df = df_oper[df_oper["date"] == target_date].copy().sort_values("datetime")
    if len(day_df) != 96:
        raise ValueError("Operational dataframe must contain exactly one complete 96-slot target day")

    load_forecast_day = day_df[cust_cols].to_numpy(dtype=float)
    price_forecast_day = day_df["mcp_price"].to_numpy(dtype=float)
    temp = day_df["temp_c"].to_numpy(dtype=float)
    n_cust = len(cust_cols)

    def mtu_cap_oper(tp: int, ci: int) -> float:
        load = float(load_forecast_day[tp, ci])
        if (not np.isfinite(load)) or (load < cfg.min_load_mtu):
            return 0.0
        return cfg.max_downshift_frac_per_mtu * load

    def expected_shift(ci: int, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(cust_bandits[ci].A[a_idx])
        mu = Ainv @ cust_bandits[ci].b[a_idx]
        m = max(0.0, float(mu @ x))
        return min(m, customers[ci].flex_day)

    def ts_sample_shift(bandit: LinTS, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(bandit.A[a_idx])
        mu = Ainv @ bandit.b[a_idx]
        theta = rng.multivariate_normal(mu, (bandit.v ** 2) * Ainv)
        return max(0.0, float(theta @ x))

    def select_target_clear(x: np.ndarray) -> Tuple[float, int]:
        scores = []
        for k in range(len(cfg.agg_targets)):
            Ainv = np.linalg.inv(agg_bandit.A[k])
            mu = Ainv @ agg_bandit.b[k]
            theta = rng.multivariate_normal(mu, (agg_bandit.v ** 2) * Ainv)
            scores.append(theta @ x)
        k = int(np.argmax(scores))
        return cfg.agg_targets[k], k

    def select_incentive(ci: int, x: np.ndarray, spread_fore: float, p_clear_hat: float) -> Tuple[float, int]:
        best_score = -1e18
        best_a_idx = 0
        for a_idx, a in enumerate(cfg.incentives):
            s_hat = ts_sample_shift(cust_bandits[ci], a_idx, x)
            s_hat = min(s_hat, customers[ci].flex_day)
            unit_margin = spread_fore * p_clear_hat - a
            score = s_hat * unit_margin
            if score > best_score:
                best_score = score
                best_a_idx = a_idx
        return cfg.incentives[best_a_idx], best_a_idx

    def build_forecast_quantiles_around_operational_price():
        if len(past_actual_prices) == 0:
            sigma = np.ones(96) * 0.01
        else:
            stack = np.vstack(past_actual_prices[-min(7, len(past_actual_prices)):])
            sigma = np.maximum(np.nanstd(stack, axis=0), 0.006)
        qdict = {}
        zgrid = np.random.normal(0, 1, 20000)
        for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]:
            z = float(np.quantile(zgrid, q))
            qdict[q] = price_forecast_day + z * sigma
        return price_forecast_day, qdict

    def sample_delivered_Q(assignments, x, tp):
        Q = 0.0
        for _, lst in assignments.items():
            for (ci, a_idx) in lst:
                m = expected_shift(ci, a_idx, x)
                s = cust_shift_noise[ci][a_idx].std(floor=0.005)
                q = max(0.0, rng.normal(m, s))
                q = min(q, customers[ci].flex_day)
                q = min(q, mtu_cap_oper(tp, ci))
                Q += q
        return Q

    def choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, tp, spread_z, target_clear):
        if cfg.steps_per_curve <= 0 or Q_total_pred <= 1e-6:
            return []
        if spread_z < 0.30:
            max_steps = 1
        elif spread_z < 0.80:
            max_steps = 2
        elif spread_z < 1.50:
            max_steps = 3
        else:
            max_steps = cfg.steps_per_curve

        mu_p, mu_l = q_peak[0.5], q_low[0.5]
        sig_p = max(0.003, (q_peak[0.9] - q_peak[0.1]) / (2 * 1.2816))
        sig_l = max(0.003, (q_low[0.9] - q_low[0.1]) / (2 * 1.2816))
        zgrid = np.random.normal(0, 1, 100000)

        def ppf(p):
            return float(np.quantile(zgrid, p))

        p_targets = np.array([target_clear + 0.15, target_clear + 0.05, target_clear - 0.05, target_clear - 0.15, target_clear - 0.25])
        p_targets = np.clip(p_targets, 0.15, 0.90)[:max_steps]
        cand_bids = [mu_p + sig_p * ppf(1.0 - p) for p in p_targets]
        p_peak_s = rng.normal(mu_p, sig_p, size=cfg.mc_samples)
        p_low_s = rng.normal(mu_l, sig_l, size=cfg.mc_samples)
        spread_s = np.maximum(0.0, p_peak_s - p_low_s)
        Q_deliv_s = np.array([sample_delivered_Q(assignments, x, tp) for _ in range(cfg.mc_samples)])

        best_cvar = -1e18
        best_n = 0
        for n in range(1, max_steps + 1):
            q_chunk = Q_total_pred / n
            Q_cleared = np.zeros(cfg.mc_samples)
            for i in range(n):
                Q_cleared += q_chunk * (p_peak_s > cand_bids[i])
            Q_exec = np.minimum(Q_deliv_s, Q_cleared)
            under = np.maximum(0.0, Q_cleared - Q_deliv_s)
            profit_s = (spread_s - incentive_avg) * Q_exec - cfg.penalty_under * under
            cvar = cvar_of_profits(profit_s, cfg.alpha_cvar)
            if cvar > best_cvar:
                best_cvar = cvar
                best_n = n
        if best_n > 0:
            q_chunk = Q_total_pred / best_n
            return [(q_chunk, cand_bids[i]) for i in range(best_n)]
        return []

    mu, qfore = build_forecast_quantiles_around_operational_price()
    peak_idx = list(np.argsort(mu)[-cfg.n_peak:])
    low_idx = list(np.argsort(mu)[:cfg.n_low])
    peak_idx.sort()
    low_idx.sort()

    pairs_scored = []
    for tp, tl in zip(reversed(peak_idx), low_idx):
        spread_fore = float(qfore[0.5][tp] - qfore[0.5][tl])
        pairs_scored.append((tp, tl, spread_fore))
    pairs_scored.sort(key=lambda t: t[2], reverse=True)
    pairs_scored = pairs_scored[: min(cfg.max_steps_per_day, len(pairs_scored))]

    offers_today = np.zeros(n_cust, dtype=int)
    shifted_today = np.zeros(n_cust, dtype=float)
    pair_log: List[Dict[str, Any]] = []
    dispatch_log: List[Dict[str, Any]] = []
    offer_log: List[Dict[str, Any]] = []

    hist_spreads = [mu[tp] - mu[tl] for tp, tl, _ in pairs_scored]
    m_spread = float(np.mean(hist_spreads)) if hist_spreads else 0.0
    s_spread = float(np.std(hist_spreads)) + 1e-6
    m_temp = float(np.mean(temp))
    s_temp = float(np.std(temp)) + 1e-6

    daily_Q_pred = 0.0
    steps_total_day = 0
    expected_cleared_total = 0.0
    mean_incent = []
    mean_nonzero_incent = []

    for tp, tl, _ in pairs_scored:
        dow = pd.Timestamp(target_date).weekday()
        hour_peak = (tp * 15) / 60.0
        spread_mu = mu[tp] - mu[tl]
        z = (spread_mu - m_spread) / s_spread
        hs, hc = cyc_feat(hour_peak, 24.0)
        ds, dc = cyc_feat(dow, 7.0)
        zt = (temp[tp] - m_temp) / s_temp
        x = np.array([1.0, z, z * z, hs, hc, ds, dc, zt], float)

        target_clear, _ = select_target_clear(x)
        p_clear_hat = float(target_clear)
        spread_fore = max(0.0, float(qfore[0.5][tp] - qfore[0.5][tl]))

        assignments: Dict[float, List[Tuple[int, int]]] = {}
        chosen_incentives: List[float] = []

        if spread_fore < cfg.low_spread_stop:
            a0_idx = list(cfg.incentives).index(0.00)
            for ci in range(n_cust):
                assignments.setdefault(0.00, []).append((ci, a0_idx))
                chosen_incentives.append(0.00)
        else:
            for ci in range(n_cust):
                if offers_today[ci] >= cfg.max_offers_per_day_per_customer:
                    a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                else:
                    a, a_idx = select_incentive(ci, x, spread_fore, p_clear_hat)
                    s_mean = min(expected_shift(ci, a_idx, x), mtu_cap_oper(tp, ci))
                    if s_mean * (spread_fore * p_clear_hat - a) <= 0.0:
                        a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                assignments.setdefault(a, []).append((ci, a_idx))
                chosen_incentives.append(a)
                offer_log.append({"date": str(target_date), "t_peak": int(tp), "customer": cust_cols[ci], "incentive": float(a)})
                if a > 1e-12:
                    offers_today[ci] += 1

        mean_incent.append(float(np.mean(chosen_incentives)) if chosen_incentives else 0.0)
        nz = [a for a in chosen_incentives if a > 1e-12]
        mean_nonzero_incent.append(float(np.mean(nz)) if nz else 0.0)

        Q_total_pred = 0.0
        cost_total_pred = 0.0
        for a, lst in assignments.items():
            for (ci, a_idx) in lst:
                s = min(expected_shift(ci, a_idx, x), mtu_cap_oper(tp, ci))
                Q_total_pred += s
                cost_total_pred += a * s
                shifted_today[ci] += s
                dispatch_log.append({
                    "date": str(target_date),
                    "customer": cust_cols[ci],
                    "t_low": int(tl),
                    "t_peak": int(tp),
                    "from_slot": int(tl),
                    "to_slot": int(tp),
                    "incentive": float(a),
                    "pred_shift_kwh": float(s),
                })

        incentive_avg = (cost_total_pred / Q_total_pred) if Q_total_pred > 1e-9 else 0.0
        q_peak = {q: float(qfore[q][tp]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
        q_low = {q: float(qfore[q][tl]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
        steps = choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, tp, z, target_clear)
        if not steps and spread_fore >= cfg.low_spread_stop and Q_total_pred > 1e-9:
            steps = [(float(max(0.0, cfg.fallback_q_frac * Q_total_pred)), float(q_peak[cfg.fallback_bid_q]))]
        steps_sorted = sorted(steps, key=lambda t: t[1]) if steps else []
        steps_total_day += len(steps_sorted)
        expected_cleared = sum(float(qk) * float(target_clear) for qk, _ in steps_sorted)
        expected_cleared_total += expected_cleared
        daily_Q_pred += Q_total_pred
        steps_txt = ";".join([f"{float(qk):.6f}@{float(bk):.6f}" for qk, bk in steps_sorted]) if steps_sorted else ""

        pair_log.append({
            "date": str(target_date),
            "t_peak": int(tp),
            "t_low": int(tl),
            "hour_peak": float(hour_peak),
            "dow": int(dow),
            "spread_fore_med": float(spread_fore),
            "target_clear": float(target_clear),
            "incentive_avg_pred": float(incentive_avg),
            "offers_sent": int(sum(1 for a in chosen_incentives if a > 1e-12)),
            "pct_zero_incentive": float(np.mean([1.0 if a <= 1e-12 else 0.0 for a in chosen_incentives])),
            "Q_pred": float(Q_total_pred),
            "Q_cleared_expected": float(expected_cleared),
            "n_steps": int(len(steps_sorted)),
            "bid_steps": steps_txt,
        })

    metrics_df = pd.DataFrame([{
        "date": str(target_date),
        "Q_pred_sum": float(daily_Q_pred),
        "Q_cleared_expected_sum": float(expected_cleared_total),
        "steps_total_day": int(steps_total_day),
        "mean_incentive": float(np.mean(mean_incent)) if mean_incent else 0.0,
        "mean_nonzero_incentive": float(np.mean(mean_nonzero_incent)) if mean_nonzero_incent else 0.0,
        "gini_offers": float(gini(offers_today)),
    }])
    pairs_df = pd.DataFrame(pair_log)
    dispatch_df = pd.DataFrame(dispatch_log)
    offers_df = pd.DataFrame(offer_log)
    plan_df = build_day_plan(day_df, pairs_df, target_date_str)

    out_dir = default_output_dir()
    paths = {
        "metrics": str(out_dir / f"{out_prefix}_operational_metrics.csv"),
        "pairs": str(out_dir / f"{out_prefix}_operational_pair_log.csv"),
        "dispatch": str(out_dir / f"{out_prefix}_operational_dispatch_log.csv"),
        "offers": str(out_dir / f"{out_prefix}_operational_offer_log.csv"),
    }
    if save_outputs:
        out_dir.mkdir(parents=True, exist_ok=True)
        metrics_df.to_csv(paths["metrics"], index=False)
        pairs_df.to_csv(paths["pairs"], index=False)
        dispatch_df.to_csv(paths["dispatch"], index=False)
        offers_df.to_csv(paths["offers"], index=False)

    return {
        "metrics_df": metrics_df,
        "pairs_df": pairs_df,
        "dispatch_df": dispatch_df,
        "offers_df": offers_df,
        "plan_df": plan_df,
        "paths": paths,
    }


# =============================================================================
# Store helpers
# =============================================================================
def require_active_model() -> Dict[str, Any]:
    if ACTIVE_MODEL_ID is None or ACTIVE_MODEL_ID not in MODEL_STORE:
        raise HTTPException(status_code=409, detail="No active model. Call POST /optimization/retrain first, then activate the model if needed.")
    return MODEL_STORE[ACTIVE_MODEL_ID]


def validate_run_exists(run_id: str) -> Dict[str, Any]:
    run = RUN_STORE.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    return run


# =============================================================================
# System endpoints
# =============================================================================
@app.get("/health", tags=["SYSTEM"], summary="Liveness check")
async def health():
    """Returns basic service liveness. Does not check model availability."""
    return {"status": "ok", "timestamp": utc_now()}


@app.get("/ready", tags=["SYSTEM"], summary="Readiness check")
async def ready():
    """Returns whether a trained active model is available for operational runs."""
    return {
        "status": "ready" if ACTIVE_MODEL_ID else "no_active_model",
        "active_model_id": ACTIVE_MODEL_ID,
        "models_available": len(MODEL_STORE),
        "runs_in_memory": len(RUN_STORE),
        "timestamp": utc_now(),
    }


@app.get("/optimization/info", tags=["OPTIMIZATION"], summary="Describe service lifecycle and endpoints")
async def optimization_info():
    """Shows how the aggregator app should use the service."""
    return {
        "service": "Aggregator Flexibility Optimization Service",
        "version": "5.0.0",
        "lifecycle": [
            "1. POST /optimization/retrain to train a model artifact from historical data.",
            "2. POST /optimization/models/{model_id}/activate if the new model should become active.",
            "3. POST /optimization/run?date=YYYY-MM-DD to generate bids/dispatch/offers for a target day.",
            "4. GET run outputs by run_id: day-plan, dispatch-plan, market-bids, customer-offers.",
            "5. POST /optimization/runs/{run_id}/settlement after market results are known.",
        ],
        "current_data_source": "CSV adapter. Replace only dataframe builders when DB/API forecasts are connected.",
        "active_model_id": ACTIVE_MODEL_ID,
        "required_model_before_run": True,
    }


@app.post("/optimization/validate-inputs", tags=["OPTIMIZATION"], summary="Validate available input data")
async def validate_inputs(
    date: str = Query(..., description="Operational target date in YYYY-MM-DD format."),
    csv_path: Optional[str] = Query(None, description="Optional CSV path. If omitted, uses project data/df_1_group_1.csv."),
    payload: Optional[ForecastPayload] = None,
):
    """
    Validates either:
    - CSV target-day data, if no body is provided; or
    - explicit forecast payload, if a body is provided.

    It does not train or run optimization.
    """
    try:
        if payload is None:
            df_oper, source_ref = build_operational_df_from_csv(date, csv_path)
            mode = "csv_to_df"
        else:
            model = require_active_model()
            df_oper = build_operational_df_from_payload(date, payload, model["artifact"]["customer_cols"])
            source_ref = "request_payload"
            mode = "request_to_df"
        return {
            "valid": True,
            "date": date,
            "source_mode": mode,
            "source_ref": source_ref,
            "operational_rows": int(len(df_oper)),
            "customers": get_customer_columns(df_oper),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# =============================================================================
# Model lifecycle endpoints
# =============================================================================
@app.post("/optimization/retrain", tags=["OPTIMIZATION"], summary="Train a new optimizer model artifact")
async def retrain(req: RetrainRequest):
    """
    Trains the learning brain from historical data and stores a model artifact.

    Input:
    - training_start / training_end: date range used for historical learning.
    - csv_path: optional current data source.

    Calculates:
    - customer flexibility parameters,
    - customer incentive bandits,
    - aggregator target-clearing bandit,
    - delivery-noise estimators,
    - historical price buffer.

    Output:
    - model_id, which can be activated and then used by /optimization/run.
    """
    global ACTIVE_MODEL_ID
    try:
        # This call should be replaced with:
        # df_train, source_ref = await build_training_df_from_db(req.training_start, req.training_end)
        # The returned df_train must already be normalized through prepare_service_df(...).
        df_train, source_ref = build_training_df(req.training_start, req.training_end, req.csv_path)
        artifact = train_model_artifact(
            df_train=df_train,
            training_start=req.training_start,
            training_end=req.training_end,
            split_year=req.split_year,
            seed=req.seed,
        )
        model_id = artifact["model_id"]
        MODEL_STORE[model_id] = {
            "model_id": model_id,
            "status": "trained",
            "created_at": artifact["created_at"],
            "training_start": req.training_start,
            "training_end": req.training_end,
            "source_ref": source_ref,
            "notes": req.notes,
            "artifact": artifact,
        }
        if ACTIVE_MODEL_ID is None:
            MODEL_STORE[model_id]["status"] = "active"
            ACTIVE_MODEL_ID = model_id
        return {
            "model_id": model_id,
            "status": MODEL_STORE[model_id]["status"],
            "active_model_id": ACTIVE_MODEL_ID,
            "training_rows": int(len(df_train)),
            "customers": artifact["customer_cols"],
            "train_days": len(artifact["past_actual_prices"]),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/optimization/models", tags=["OPTIMIZATION"], summary="List trained models")
async def list_models():
    """Lists model metadata. The full artifact is not returned to keep the response small."""
    models = []
    for model_id, rec in MODEL_STORE.items():
        artifact = rec["artifact"]
        models.append({
            "model_id": model_id,
            "status": rec["status"],
            "created_at": rec["created_at"],
            "training_start": rec["training_start"],
            "training_end": rec["training_end"],
            "source_ref": rec["source_ref"],
            "n_customers": artifact["n_customers"],
            "train_days": len(artifact["past_actual_prices"]),
            "notes": rec.get("notes"),
        })
    return {"active_model_id": ACTIVE_MODEL_ID, "models": models}


@app.get("/optimization/models/{model_id}", tags=["OPTIMIZATION"], summary="Get model metadata")
async def get_model(model_id: str):
    """Returns metadata for one trained model, not the full in-memory artifact."""
    rec = MODEL_STORE.get(model_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Model not found: {model_id}")
    artifact = rec["artifact"]
    return {
        "model_id": model_id,
        "status": rec["status"],
        "created_at": rec["created_at"],
        "training_start": rec["training_start"],
        "training_end": rec["training_end"],
        "source_ref": rec["source_ref"],
        "customers": artifact["customer_cols"],
        "n_customers": artifact["n_customers"],
        "train_days": len(artifact["past_actual_prices"]),
        "notes": rec.get("notes"),
    }


@app.post("/optimization/models/{model_id}/activate", tags=["OPTIMIZATION"], summary="Activate a trained model")
async def activate_model(model_id: str):
    """Sets which trained model /optimization/run will use by default."""
    global ACTIVE_MODEL_ID
    if model_id not in MODEL_STORE:
        raise HTTPException(status_code=404, detail=f"Model not found: {model_id}")
    for rec in MODEL_STORE.values():
        rec["status"] = "trained"
    MODEL_STORE[model_id]["status"] = "active"
    ACTIVE_MODEL_ID = model_id
    return {"active_model_id": ACTIVE_MODEL_ID, "status": "active"}


# =============================================================================
# Operational run endpoints
# =============================================================================
@app.post("/optimization/run", tags=["OPTIMIZATION"], summary="Generate day-ahead optimization run")
async def create_optimization_run(
    date: str = Query(..., description="Target operational date in YYYY-MM-DD format."),
    model_id: Optional[str] = Query(None, description="Optional model_id. If omitted, uses the active model."),
    seed: int = Query(13, description="Random seed for operational Monte Carlo sampling."),
    csv_path: Optional[str] = Query(None, description="Optional CSV path. Used only when no payload body is provided."),
    save_outputs: bool = Query(True, description="Whether to save operational CSV logs under outputs/."),
    payload: Optional[ForecastPayload] = None,
):
    """
    Generates one operational optimization run for the aggregator app.

    Current use:
    - call without body: uses CSV target-day rows as df_oper forecast proxy.

    Future use:
    - call with ForecastPayload body: uses request forecasts as df_oper.

    Requires:
    - a trained active model from /optimization/retrain.

    Calculates:
    - day plan,
    - market bid steps,
    - customer dispatch plan,
    - customer offers.
    """
    try:
        model_rec = MODEL_STORE.get(model_id) if model_id else require_active_model()
        if model_rec is None:
            raise HTTPException(status_code=404, detail=f"Model not found: {model_id}")
        model = model_rec["artifact"]

        # DB integration point:
        # Replace this call with:
        #   df_oper, source_ref = await build_operational_df_from_db(date)
        #   source_mode = "db_to_df"
        #
        # df_oper must contain the next-day forecasts, not historical actuals,
        # when this endpoint is used for real day-ahead planning.
        if payload is None:
            df_oper, source_ref = build_operational_df_from_csv(date, csv_path)
            source_mode = "csv_to_df"
        else:
            df_oper = build_operational_df_from_payload(date, payload, model["customer_cols"])
            source_ref = "request_payload"
            source_mode = "request_to_df"

        result = run_operational_optimization(
            df_oper=df_oper,
            model=model,
            target_date_str=date,
            seed=seed,
            save_outputs=save_outputs,
        )

        run_id = str(uuid.uuid4())
        RUN_STORE[run_id] = {
            "run_id": run_id,
            "status": "completed",
            "created_at": utc_now(),
            "date": date,
            "model_id": model_rec["model_id"],
            "source_mode": source_mode,
            "source_ref": source_ref,
            "result": result,
            "settlement": None,
        }

        plan_df = result["plan_df"]
        bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)]
        return {
            "run_id": run_id,
            "status": "completed",
            "date": date,
            "model_id": model_rec["model_id"],
            "source_mode": source_mode,
            "summary": {
                "total_slots": int(len(plan_df)),
                "bidded_slots": int(len(bidded)),
                "total_bid_q": float(bidded["bid_Q_total"].sum()) if len(bidded) else 0.0,
                "avg_incentive": float(bidded["incentive_avg_pred"].mean()) if len(bidded) else 0.0,
                "paths": result["paths"],
            },
        }
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/optimization/runs/{run_id}", tags=["OPTIMIZATION"], summary="Get run metadata")
async def get_run(run_id: str):
    """Returns metadata and output counts for a completed optimization run."""
    run = validate_run_exists(run_id)
    result = run["result"]
    return {
        "run_id": run_id,
        "status": run["status"],
        "created_at": run["created_at"],
        "date": run["date"],
        "model_id": run["model_id"],
        "source_mode": run["source_mode"],
        "source_ref": run["source_ref"],
        "summary": {
            "slots": int(len(result["plan_df"])),
            "pairs": int(len(result["pairs_df"])),
            "dispatch_rows": int(len(result["dispatch_df"])),
            "offers": int(len(result["offers_df"])),
            "has_settlement": run["settlement"] is not None,
            "paths": result["paths"],
        },
    }


@app.get("/optimization/runs/{run_id}/day-plan", tags=["OPTIMIZATION"], summary="Get day-ahead bid plan")
async def get_run_day_plan(run_id: str):
    """Returns bidded MTUs and bid curves for the target day."""
    run = validate_run_exists(run_id)
    plan_df = run["result"]["plan_df"].copy()
    bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)].copy()
    bidded["datetime"] = bidded["datetime"].astype(str)
    return {
        "run_id": run_id,
        "date": run["date"],
        "model_id": run["model_id"],
        "summary": {
            "total_slots": int(len(plan_df)),
            "bidded_slots": int(len(bidded)),
            "total_bid_q": float(bidded["bid_Q_total"].sum()) if len(bidded) else 0.0,
            "avg_incentive": float(bidded["incentive_avg_pred"].mean()) if len(bidded) else 0.0,
        },
        "bidded_slots": bidded[[
            "datetime", "slot", "t_low", "mcp_price", "temp_c", "bid_Q_total", "bids_steps",
            "incentive_avg_pred", "offers_sent", "pct_zero_incentive", "target_clear"
        ]].to_dict(orient="records"),
    }


@app.get("/optimization/runs/{run_id}/dispatch-plan", tags=["OPTIMIZATION"], summary="Get customer dispatch plan for one MTU")
async def get_run_dispatch_plan(
    run_id: str,
    slot: int = Query(..., ge=0, le=95, description="Target MTU/slot, 0-95."),
):
    """Returns selected customers, incentives and expected shifted energy for a specific bidded slot."""
    run = validate_run_exists(run_id)
    dispatch_df = run["result"]["dispatch_df"].copy()
    dispatch_df = dispatch_df[dispatch_df["t_peak"] == slot].copy()
    if len(dispatch_df) == 0:
        raise HTTPException(status_code=404, detail=f"No dispatch plan found for run={run_id}, slot={slot}")
    dispatch_df = dispatch_df.sort_values(["incentive", "pred_shift_kwh"], ascending=[False, False]).reset_index(drop=True)
    return {
        "run_id": run_id,
        "date": run["date"],
        "slot": int(slot),
        "from_slot": int(dispatch_df["from_slot"].iloc[0]),
        "to_slot": int(dispatch_df["to_slot"].iloc[0]),
        "summary": {
            "customers_selected": int(len(dispatch_df)),
            "total_pred_shift_kwh": float(dispatch_df["pred_shift_kwh"].sum()),
            "avg_incentive": float(dispatch_df["incentive"].mean()),
        },
        "customers": dispatch_df[["customer", "incentive", "pred_shift_kwh", "from_slot", "to_slot"]].to_dict(orient="records"),
    }


@app.get("/optimization/runs/{run_id}/market-bids", tags=["OPTIMIZATION"], summary="Get market bid payload")
async def get_market_bids(run_id: str):
    """Returns bid payload in market-friendly format: MTU, quantity and price steps."""
    run = validate_run_exists(run_id)
    plan_df = run["result"]["plan_df"].copy()
    bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)].copy()
    bids = []
    for _, r in bidded.iterrows():
        bids.append({
            "mtu": int(r["slot"]),
            "from_slot": int(r["t_low"]),
            "to_slot": int(r["slot"]),
            "total_quantity_kwh": float(r["bid_Q_total"]),
            "steps": parse_bid_steps(str(r["bids_steps"])),
        })
    return {"run_id": run_id, "date": run["date"], "bids": bids}


@app.get("/optimization/runs/{run_id}/customer-offers", tags=["OPTIMIZATION"], summary="Get customer-facing flexibility offers")
async def get_customer_offers(run_id: str):
    """Returns customer offers for the aggregator app/customer app integration."""
    run = validate_run_exists(run_id)
    dispatch_df = run["result"]["dispatch_df"].copy()
    offers_df = dispatch_df[dispatch_df["incentive"] > 1e-12].copy()
    offers_df = offers_df.sort_values(["t_peak", "incentive", "pred_shift_kwh"], ascending=[True, False, False])
    offers = []
    for _, r in offers_df.iterrows():
        offers.append({
            "customer_id": str(r["customer"]),
            "slot": int(r["t_peak"]),
            "from_slot": int(r["from_slot"]),
            "to_slot": int(r["to_slot"]),
            "incentive_eur_kwh": float(r["incentive"]),
            "expected_shift_kwh": float(r["pred_shift_kwh"]),
        })
    return {"run_id": run_id, "date": run["date"], "offers": offers}


@app.post("/optimization/runs/{run_id}/settlement", tags=["OPTIMIZATION"], summary="Settle a completed run")
async def post_settlement(run_id: str, settlement: SettlementRequest):
    """
    Performs current price-based market clearing.

    Required input:
    - actual_prices_eur_kwh: 96 realized prices.

    Current calculation:
    - each bid step clears if actual_price[mtu] >= bid_price.

    Optional physical settlement fields are stored for future use.
    """
    run = validate_run_exists(run_id)
    price = np.asarray(settlement.actual_prices_eur_kwh, dtype=float)
    plan_df = run["result"]["plan_df"].copy()
    bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)].copy()

    cleared_q = 0.0
    cleared_steps = 0
    total_steps = 0
    for _, r in bidded.iterrows():
        mtu = int(r["slot"])
        for step in parse_bid_steps(str(r["bids_steps"])):
            total_steps += 1
            if price[mtu] >= step["price_eur_kwh"]:
                cleared_steps += 1
                cleared_q += step["quantity_kwh"]

    settlement_summary = {
        "settled_at": utc_now(),
        "cleared_steps": int(cleared_steps),
        "total_steps": int(total_steps),
        "cleared_quantity_kwh": float(cleared_q),
        "accepted_offers_count": len(settlement.accepted_offers or []),
        "delivered_energy_records": len(settlement.delivered_energy or []),
    }
    run["settlement"] = {"request": settlement.dict(), "summary": settlement_summary}
    return {"run_id": run_id, "date": run["date"], "settlement": settlement_summary}


# =============================================================================
# Backward-compatible convenience shortcuts
# =============================================================================
@app.get("/optimization/day-plan", tags=["OPTIMIZATION LEGACY"], summary="Shortcut: run then return day plan")
async def legacy_day_plan(
    date: str = Query(..., description="Target operational date in YYYY-MM-DD format."),
    seed: int = Query(13, description="Random seed."),
    csv_path: Optional[str] = Query(None, description="Optional CSV path."),
    save_outputs: bool = Query(True, description="Save output logs."),
):
    """Convenience endpoint for old integrations. Requires an active trained model."""
    created = await create_optimization_run(date=date, model_id=None, seed=seed, csv_path=csv_path, save_outputs=save_outputs, payload=None)
    return await get_run_day_plan(created["run_id"])


@app.get("/optimization/dispatch-plan", tags=["OPTIMIZATION LEGACY"], summary="Shortcut: run then return dispatch plan")
async def legacy_dispatch_plan(
    date: str = Query(..., description="Target operational date in YYYY-MM-DD format."),
    slot: int = Query(..., ge=0, le=95, description="Target MTU/slot."),
    seed: int = Query(13, description="Random seed."),
    csv_path: Optional[str] = Query(None, description="Optional CSV path."),
    save_outputs: bool = Query(True, description="Save output logs."),
):
    """Convenience endpoint for old integrations. Requires an active trained model."""
    created = await create_optimization_run(date=date, model_id=None, seed=seed, csv_path=csv_path, save_outputs=save_outputs, payload=None)
    return await get_run_dispatch_plan(created["run_id"], slot)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
