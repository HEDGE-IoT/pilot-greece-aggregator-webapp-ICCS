import axios from 'axios';
import { DEFAULT_SEED, MODEL_UNAVAILABLE_MSG } from './constants';

export const getOptimizationInfo = () => axios.get('/optimization/info');

export const getModels = () => axios.get('/optimization/models');

export const activateModel = (modelId) =>
    axios.post(`/optimization/models/${modelId}/activate`);

/**
 * Resolve the current optimization model from GET /optimization/models.
 * Prefers active_model_id; otherwise the most recently created model (and activates it).
 * @returns {{ ok: true, activeModelId: string } | { ok: false, unavailable: true, message: string }}
 */
export const ensureModelActive = async () => {
    let activeModelId = null;
    let models = [];

    try {
        const res = await getModels();
        activeModelId = res.data?.active_model_id ?? null;
        models = Array.isArray(res.data?.models) ? res.data.models : [];
    } catch (_) {
        // Fall back to /optimization/info if models list is unavailable
        try {
            const info = await getOptimizationInfo();
            activeModelId = info.data?.active_model_id ?? null;
        } catch (__) {
            activeModelId = null;
        }
    }

    if (activeModelId) {
        return { ok: true, activeModelId };
    }

    const latest = [...models]
        .filter((m) => m?.model_id)
        .sort((a, b) => new Date(b.created_at || 0) - new Date(a.created_at || 0))[0];

    if (!latest?.model_id) {
        return {
            ok: false,
            unavailable: true,
            message: MODEL_UNAVAILABLE_MSG,
        };
    }

    try {
        const res = await activateModel(latest.model_id);
        return {
            ok: true,
            activeModelId: res.data?.active_model_id ?? latest.model_id,
        };
    } catch (err) {
        if (err?.response?.status === 404) {
            return {
                ok: false,
                unavailable: true,
                message: MODEL_UNAVAILABLE_MSG,
            };
        }
        throw err;
    }
};

export const createRun = ({ date, modelId, seed = DEFAULT_SEED }) =>
    axios.post('/optimization/run', null, {
        params: { date, model_id: modelId, seed },
        timeout: 600000,
    });

export const getRun = (runId) => axios.get(`/optimization/runs/${runId}`);

export const getForecastData = (runId) =>
    axios.get(`/optimization/runs/${runId}/forecast-data`);

export const getDayPlan = (runId) =>
    axios.get(`/optimization/runs/${runId}/day-plan`);

export const getDispatchPlan = (runId, slot) =>
    axios.get(`/optimization/runs/${runId}/dispatch-plan`, { params: { slot } });

export const getCustomerOffers = (runId) =>
    axios.get(`/optimization/runs/${runId}/customer-offers`);
