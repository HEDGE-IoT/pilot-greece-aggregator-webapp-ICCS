# Energy Aggregator Optimization System

An energy aggregation and forecasting platform for household consumption, weather-aware global models, PV production, Greek market data, analytics, and demand-response optimization.

## Overview

This system enables energy aggregators to:
- **Forecast** aggregated and household energy consumption with recursive GRU/LSTM models
- **Share** one global household model across many homes using household embeddings and household-specific lag features
- **Incorporate** calendar features, historical weather, and next-day weather forecasts
- **Optimizing** incentive offers to customers using Thompson Sampling contextual bandits
- **Learning** customer behavior from historical shift realizations
- **Generating** optimal bid curves for the day-ahead energy market using CVaR optimization
- **Analyze** consumption, demand, power quality, market, and carbon metrics

## Key Features

### Machine Learning Pipeline
- **Aggregated Forecasting**: Recursive hourly 24-hour forecasts for the monitored portfolio
- **Global Household Forecasting**: One shared model with household embeddings, per-household lags, rolling statistics, calendar features, and weather
- **Individual Forecasting**: Household short-term 15-minute forecasts and individual 24-hour weather-aware forecasts
- **PV Forecasting**: Recursive PV production forecasting from the StoreNet dataset
- **Weather Integration**: Historical and next-day weather features from Open-Meteo API
- **Per-Household Evaluation**: Overall and household-level validation metrics, including sMAPE and worst-performing households
- **Contextual Bandits**: LinTS (Thompson Sampling) for adaptive incentive optimization
- **CVaR Risk Management**: 20% CVaR with 400 Monte Carlo samples for robust profit optimization

### Optimization System
- **Multi-Action Learning**: 7 incentive levels (€0.00 to €0.18 in €0.03 steps)
- **Target-Based Clearing**: 3 clearing probabilities (45%, 55%, 65%)
- **Peak/Low Arbitrage**: Automated detection and pairing of 16 peak + 16 low slots
- **Warmup Exploration**: Coldstart strategy with forced exploration during initial days
- **Persistent State**: Versioned forecasting models and optimization artifacts stored in MinIO

### Real-Time Market Integration
- **ENEX Market Data**: Live day-ahead market clearing prices (MCP) from Greek energy exchange
- **Dynamic Spreads**: Automatic detection of price arbitrage opportunities
- **Adaptive Bidding**: Thompson Sampling selects optimal incentives per customer per slot

## Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                         FastAPI Service                        │
│  ┌────────────────┐  ┌────────────────┐  ┌──────────────────┐  │
│  │   Forecasting  │  │  Optimization  │  │  Market Data     │  │
│  │   - GRU Models │  │  - Bandits     │  │  - ENEX MCP      │  │
│  │   - Weather    │  │  - CVaR        │  │  - Open-Meteo    │  │
│  └────────────────┘  └────────────────┘  └──────────────────┘  │
└────────────────────────────────────────────────────────────────┘
           │                    │                      │
           ▼                    ▼                      ▼
    ┌───────────┐        ┌──────────┐         ┌──────────────┐
    │ PostgreSQL│        │  MinIO   │         │  External    │
    │  - EHS DB │        │  Models  │         │  - ENEX API  │
    │  - MCP DB │        │  Bandits │         │  - Weather   │
    └───────────┘        └──────────┘         └──────────────┘
```

## Prerequisites

- **Docker & Docker Compose**: For containerized deployment
- **Python 3.9+**: For local development
- **PostgreSQL 12+**: Primary database (hedgeiot.epu.ntua.gr:31432)
- **MinIO**: S3-compatible object storage for ML models and optimization artifacts (API port `9000`)
- **MLflow** (optional): Experiment tracking

## Installation

### 1. Clone the Repository
```bash
git clone <repository-url>
cd aggregator-backend
```

### 2. Environment Setup

Create `.env` file in project root:
```env
# PostgreSQL Primary (EHS Database)
DB_HOST=hedgeiot.epu.ntua.gr
DB_PORT=31432
DB_NAME=ehs
DB_USER=admin
DB_PASSWORD=hedge1ot!!root

# PostgreSQL MCP (Optional - Market Data)
MCP_DB_HOST=localhost
MCP_DB_PORT=5432
MCP_DB_NAME=henex
MCP_DB_USER=user
MCP_DB_PASSWORD=password

# MinIO Object Storage
# Use the S3 API port (9000), not the web console port (9001).
MINIO_URL=http://localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET=mlflow-bucket

# API Configuration
API_HOST=0.0.0.0
API_PORT=8000
```

### 3. Start Services

```bash
# Start the FastAPI service
docker-compose up -d

# Check logs
docker-compose logs -f api

# Verify health
curl http://localhost:8000/health
```

The API will be available at `http://localhost:8000`  
Interactive documentation: `http://localhost:8000/docs`

### Main Forecasting Endpoints

- `GET /forecast/next-24-hours-recursive`: aggregated next-calendar-day forecast
- `GET /forecast/today-recursive`: today's actual values plus remaining-hour forecasts
- `POST /train/household-global/24h-recursive-weather`: train one global household model
- `GET /forecast/household-global/{device_id}/24h-recursive-weather`: forecast a household with the global model
- `POST /optimization/retrain`: train the flexibility-optimization bandit model
- `POST /optimization/run`: generate an optimization run using the global household forecasts

## Configuration

### Optimizer Parameters

Edit `OptimizerConfig` in [service.py](fast_api/apisrc/service.py):

```python
OptimizerConfig(
    n_peak_slots=16,        # Number of high-price periods
    n_low_slots=16,         # Number of low-price periods
    incentive_levels=[      # Incentive offers (€/kWh)
        0.00, 0.03, 0.06, 0.09, 0.12, 0.15, 0.18
    ],
    target_clearings=[      # Clearing probability targets
        0.45, 0.55, 0.65
    ],
    cvar_alpha=0.20,        # CVaR risk level
    n_mc_samples=400,       # Monte Carlo samples
    warmup_days=3,          # Exploration days
    bandit_prior_std=1.0,   # Prior uncertainty
    noise_std=0.1           # Observation noise
)
```

## API Reference

### Core Endpoints

#### 1. Training
```bash
POST /optimization/retrain
Content-Type: application/json

{
  "training_start": "2026-07-20",
  "training_end": "2026-07-21"
}
```
Trains contextual bandits on historical data. Returns model metrics and saves to MinIO.

#### 2. Operational Run
```bash
POST /optimization/run?date=2026-07-22&seed=13
```
Generates optimized bids for target date using trained model.

**Response:**
```json
{
  "status": "success",
  "date": "2026-07-22",
  "bidded_slots": 12,
  "total_bid_q": 45.67,
  "devices_engaged": 87,
  "bid_curve": [
    {"price": 0.085, "quantity": 12.5},
    {"price": 0.095, "quantity": 25.3},
    ...
  ]
}
```

#### 3. Market Data
```bash
GET /mcp/2026-07-22
```
Fetches day-ahead market clearing prices from ENEX (96 quarter-hourly values).

#### 4. Forecasting
```bash
GET /forecast/house/{device_id}/24h-recursive-weather
```
Returns 24-hour consumption forecast with weather integration.

### Additional Endpoints

- `GET /health` - Service health check
- `GET /devices` - List available devices
- `GET /houses` - List households with metadata
- `POST /export/monthly` - Export consumption data
- `GET /weather/{date}` - Weather forecast for date

## Usage Examples

### Complete Workflow

```bash
# 1. Train the optimization model
curl -X POST http://localhost:8000/optimization/retrain \
  -H "Content-Type: application/json" \
  -d '{
    "training_start": "2026-07-15",
    "training_end": "2026-07-21"
  }'

# 2. Generate bids for tomorrow
curl -X POST "http://localhost:8000/optimization/run?date=2026-07-22&seed=42"

# 3. Check market prices
curl http://localhost:8000/mcp/2026-07-22

# 4. Get individual forecast
curl http://localhost:8000/forecast/house/hedge-iot-01/24h-recursive-weather
```

### Python Client Example

```python
import requests
import json

API_BASE = "http://localhost:8000"

# Train model
training_params = {
    "training_start": "2026-07-15",
    "training_end": "2026-07-21"
}
response = requests.post(
    f"{API_BASE}/optimization/retrain",
    json=training_params
)
print(f"Training status: {response.json()['status']}")

# Generate bids
target_date = "2026-07-22"
response = requests.post(
    f"{API_BASE}/optimization/run",
    params={"date": target_date, "seed": 42}
)
result = response.json()

print(f"Bidded slots: {result['bidded_slots']}")
print(f"Total quantity: {result['total_bid_q']:.2f} kWh")
print(f"Devices engaged: {result['devices_engaged']}")

# Extract bid curve
for bid in result['bid_curve']:
    print(f"  Price: €{bid['price']:.3f}/kWh, Quantity: {bid['quantity']:.2f} kWh")
```

## Technical Details

### Optimization Algorithm

The system uses a **two-stage optimization**:

1. **Incentive Selection (Thompson Sampling)**
   - Context vector: `[hour, dow, temp, base_load, mcp_peak, mcp_low, spread, p_clear]`
   - Action space: 7 incentive levels × 3 clearing targets = 21 actions
   - Update rule: Bayesian linear regression with posterior sampling
   - Exploration: Warmup phase forces uniform exploration for first N days

2. **Bid Curve Generation (CVaR)**
   - Monte Carlo sampling of customer shift responses
   - 20% CVaR profit quantile optimization
   - Constraint: Non-decreasing bid curve (sorted by price)

### Model Architecture

**Forecasting Models:**
- Bidirectional GRU: 2 layers, 64 units per direction
- Input: Historical consumption (168h lookback) + temperature
- Output: 96 quarter-hourly predictions
- Training: 80/20 train/val split, Adam optimizer, MSE loss

**Bandit State:**
- Per-customer, per-action matrices: `A` (8×8) and `b` (8×1)
- Persistence: Pickle serialization to MinIO
- Validation: Total `||b||` norm > 1.0 indicates trained state

### Data Flow

1. **Training Phase:**
   - Load historical consumption from PostgreSQL (`quarterly_data`)
   - Fetch MCP prices via `/mcp/{date}` endpoint (ENEX data)
   - Fetch weather from Open-Meteo API
   - Generate forecasts using loaded TensorFlow models
   - Simulate shifts and update bandit posteriors
   - Save trained model to MinIO

2. **Operational Phase:**
   - Load trained model from MinIO (auto-activates latest)
   - Fetch tomorrow's MCP forecast and weather
   - Generate consumption forecasts for all devices
   - Thompson Sampling selects incentives per customer
   - CVaR optimization aggregates to bid curve
   - Return bids to aggregator

## Development

### Project Structure

```
aggregator-backend/
├── fast_api/
│   ├── Dockerfile              # API container config
│   ├── requirements_api.txt    # Python dependencies
│   └── apisrc/
│       ├── service.py          # Main FastAPI app (6500+ lines)
│       ├── export_data.py      # Data export utilities
│       ├── model_diffusion.py  # Diffusion model experiments
│       ├── *.h5                # Trained TensorFlow models
│       ├── *.keras             # Keras model files
│       └── *.ipynb             # Jupyter notebooks (experiments)
├── mlflow-minio/
│   ├── docker-compose.yml      # MLflow + MinIO setup
│   └── docker-*/               # Service configurations
├── docker-compose.yml          # Main service orchestration
└── README.md                   # This file
```

### Key Dependencies

- **FastAPI 0.111.0**: Web framework
- **TensorFlow 2.14.0**: Deep learning models
- **NumPy/SciPy**: Numerical optimization
- **Pandas**: Data manipulation
- **PostgreSQL (psycopg2)**: Database connectivity
- **MinIO (boto3)**: Object storage
- **httpx**: Async HTTP client

### Adding New Models

1. Train model in Jupyter notebook (see `fast_api/apisrc/group_*.ipynb`)
2. Save as `.h5` or `.keras` format
3. Place in `fast_api/apisrc/` directory
4. Update model path in `service.py` forecast endpoints
5. Rebuild Docker image: `docker-compose up -d --build`

### Debugging

Enable detailed logging:
```python
# In service.py, search for print statements prefixed with "====="
# Add more diagnostic prints as needed:
print(f"===== DEBUG: variable_name={variable_name}")
```

View logs:
```bash
# Real-time logs
docker-compose logs -f api

# Search for specific events
docker-compose logs api | grep "===== BANDIT"
docker-compose logs api | grep "MCP LOADED"
docker-compose logs api | grep "PAIR tp="
```

## Performance

### Typical Metrics

- **Training**: ~30-60 seconds for 2-day window (200 customers)
- **Operational Run**: ~5-10 seconds (including forecasts + optimization)
- **Model Size**: ~15-25 MB per trained state (bandits + config)
- **Memory**: ~2-4 GB during training, ~1 GB operational

### Scaling Considerations

- **Customers**: Linear scaling up to ~1000 devices (tested: 200)
- **Forecast Horizon**: Fixed at 96 periods (regulatory constraint)
- **Training Window**: Recommend 7-14 days for stable convergence
- **Caching**: 15-minute TTL for weather, infinite for TF models

## Troubleshooting

### Common Issues

**1. "No active model" error**
```bash
# Solution: Train a model first
curl -X POST http://localhost:8000/optimization/retrain \
  -H "Content-Type: application/json" \
  -d '{"training_start": "2026-07-20", "training_end": "2026-07-21"}'
```

**2. Zero bids generated**
- Check MCP data availability: `curl http://localhost:8000/mcp/2026-07-22`
- Verify price spreads exist (peak > low by at least €0.02/kWh)
- Ensure bandits are trained: Look for `total_bandit_norm > 1.0` in logs

**3. API rate limits (429 errors)**
- Open-Meteo has rate limits; wait 60 seconds between training runs
- Consider caching weather data for repeated experiments

**4. Database connection errors**
- Verify PostgreSQL is accessible: `psql -h hedgeiot.epu.ntua.gr -p 31432 -U admin -d ehs`
- Check credentials in environment variables

