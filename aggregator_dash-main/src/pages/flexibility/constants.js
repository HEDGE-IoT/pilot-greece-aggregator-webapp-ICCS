export const DEFAULT_SEED = 13;

export const RUN_STORAGE_PREFIX = 'flexibility-run:';

export const TABS = [
    { id: 'plan', label: 'Plan & market offers' },
    { id: 'forecast', label: 'Forecast data' },
    { id: 'dispatch', label: 'Customer allocation' },
    { id: 'offers', label: 'Customer offers' },
];

export const MODEL_UNAVAILABLE_MSG =
    'The optimization model is not available. Please contact the administrator.';

export const NO_PLAN_FOR_DAY_MSG = 'No plan for this day.';

export const NO_SHIFT_OPPORTUNITIES_MSG =
    'No profitable shift opportunities were found for this day.';

export const OPTIMIZATION_LONG_RUNNING_MSG =
    'Optimization is running and may take several minutes (device forecasts and sampling). Please keep this page open until it completes.';

export const formatKwh = (value, digits = 3) => {
    if (value == null || Number.isNaN(Number(value))) return '—';
    return `${Number(value).toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    })} kWh`;
};

export const formatEuro = (value, digits = 3) => {
    if (value == null || Number.isNaN(Number(value))) return '—';
    return `${Number(value).toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    })} €`;
};

export const formatEuroPerKwh = (value, digits = 3) => {
    if (value == null || Number.isNaN(Number(value))) return '—';
    return `${Number(value).toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    })} €/kWh`;
};

export const formatTemp = (value) => {
    if (value == null || Number.isNaN(Number(value))) return '—';
    return `${Number(value).toLocaleString('en-US', {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
    })} °C`;
};

export const slotToTime = (slot) => {
    if (slot == null) return '—';
    const minutes = Number(slot) * 15;
    const h = Math.floor(minutes / 60) % 24;
    const m = minutes % 60;
    return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
};

export const timeToSlot = (time) => {
    if (!time || typeof time !== 'string') return null;
    const [h, m] = time.split(':').map(Number);
    if (Number.isNaN(h) || Number.isNaN(m)) return null;
    return h * 4 + Math.floor(m / 15);
};

export const tomorrowIso = () => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
};

export const storageKeyForDate = (date) => `${RUN_STORAGE_PREFIX}${date}`;

export const getStoredRunId = (date) => {
    if (!date) return null;
    try {
        return localStorage.getItem(storageKeyForDate(date));
    } catch (_) {
        return null;
    }
};

export const setStoredRunId = (date, runId) => {
    if (!date || !runId) return;
    try {
        localStorage.setItem(storageKeyForDate(date), String(runId));
    } catch (_) {
        // ignore quota / private mode
    }
};

export const clearStoredRunId = (date) => {
    if (!date) return;
    try {
        localStorage.removeItem(storageKeyForDate(date));
    } catch (_) {
        // ignore
    }
};

export const clearStoredRunById = (runId) => {
    if (!runId) return;
    try {
        const prefix = RUN_STORAGE_PREFIX;
        for (let i = localStorage.length - 1; i >= 0; i -= 1) {
            const key = localStorage.key(i);
            if (key?.startsWith(prefix) && localStorage.getItem(key) === String(runId)) {
                localStorage.removeItem(key);
            }
        }
    } catch (_) {
        // ignore
    }
};
