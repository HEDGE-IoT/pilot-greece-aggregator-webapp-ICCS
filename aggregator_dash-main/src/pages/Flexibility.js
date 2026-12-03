import React, { useState, useEffect, useCallback } from 'react';
import { Box, Typography, Tabs, Tab, Chip, Stack } from '@mui/material';
import { useTheme } from '@mui/material/styles';
import { useKeycloak } from '@react-keycloak/web';
import Unauthorized from '../Layout/Unauthorized';
import {
    TABS, MODEL_UNAVAILABLE_MSG, NO_PLAN_FOR_DAY_MSG, clearStoredRunById,
} from './flexibility/constants';
import { getDayPlan, getRun, getForecastData, ensureModelActive } from './flexibility/api';
import { normalizeDayPlan, normalizeRunSummary, normalizeForecastData } from './flexibility/normalize';
import DayPlanTab from './flexibility/DayPlanTab';
import ForecastDataTab from './flexibility/ForecastDataTab';
import DispatchTab from './flexibility/DispatchTab';
import CustomerOffersTab from './flexibility/CustomerOffersTab';

const Flexibility = () => {
    const { keycloak, initialized } = useKeycloak();
    const theme = useTheme();
    const auth = initialized && keycloak.authenticated;

    const [tab, setTab] = useState('plan');
    const [runId, setRunId] = useState(null);
    const [runMeta, setRunMeta] = useState(null);
    const [dayPlan, setDayPlan] = useState(null);
    const [dayPlanLoading, setDayPlanLoading] = useState(false);
    const [planEmptyMessage, setPlanEmptyMessage] = useState(null);
    const [modelId, setModelId] = useState(null);
    const [modelReady, setModelReady] = useState(false);
    const [modelLocked, setModelLocked] = useState(false);
    const [modelMessage, setModelMessage] = useState(null);

    const ensureModel = useCallback(async () => {
        const result = await ensureModelActive();
        if (!result.ok) {
            setModelId(null);
            setModelReady(false);
            setModelLocked(true);
            setModelMessage(result.message || MODEL_UNAVAILABLE_MSG);
            return result;
        }
        setModelId(result.activeModelId);
        setModelReady(true);
        setModelLocked(false);
        setModelMessage(null);
        return result;
    }, []);

    // On section open: resolve active / latest model from the API
    useEffect(() => {
        if (!auth) return;
        let cancelled = false;
        ensureModel()
            .catch((err) => {
                console.error('Model ensure failed', err);
                if (!cancelled) {
                    setModelId(null);
                    setModelReady(false);
                    setModelLocked(false);
                }
            });
        return () => { cancelled = true; };
    }, [auth, ensureModel]);

    // Load day-plan + run + forecast whenever a run exists (after restore or new execution)
    useEffect(() => {
        if (!runId) {
            setDayPlan(null);
            setRunMeta(null);
            return;
        }

        let cancelled = false;
        setDayPlanLoading(true);
        setPlanEmptyMessage(null);

        Promise.all([
            getDayPlan(runId),
            getRun(runId),
            getForecastData(runId).catch((err) => {
                if (err?.response?.status === 404) throw err;
                return null;
            }),
        ])
            .then(([planRes, runRes, forecastRes]) => {
                if (cancelled) return;
                const plan = normalizeDayPlan(planRes.data);
                if (forecastRes?.data) {
                    const forecast = normalizeForecastData(forecastRes.data);
                    if (forecast?.intervals?.length) {
                        plan.chart = plan.chart.map((c, i) => ({
                            ...c,
                            mcp: c.mcp || forecast.intervals[i]?.mcp || 0,
                        }));
                    }
                }
                setDayPlan(plan);
                setRunMeta(normalizeRunSummary(runRes.data));
                setPlanEmptyMessage(null);
            })
            .catch((err) => {
                if (cancelled) return;
                if (err?.response?.status === 404) {
                    clearStoredRunById(runId);
                    setRunId(null);
                    setDayPlan(null);
                    setRunMeta(null);
                    setPlanEmptyMessage(NO_PLAN_FOR_DAY_MSG);
                    return;
                }
                setDayPlan(null);
                setPlanEmptyMessage(err?.response?.data?.detail || 'Failed to load run data.');
            })
            .finally(() => {
                if (!cancelled) setDayPlanLoading(false);
            });

        return () => { cancelled = true; };
    }, [runId]);

    if (initialized && !auth) return <Unauthorized />;

    const runChipLabel = (() => {
        if (runId) {
            const id = String(runId).slice(0, 8);
            const date = runMeta?.date || '—';
            const when = runMeta?.createdAt
                ? new Date(runMeta.createdAt).toLocaleString(undefined, {
                    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
                })
                : null;
            return when ? `Completed · Run ${id} · ${when}` : `Completed · Run ${id} · ${date}`;
        }
        if (modelLocked) return 'Model unavailable';
        if (modelReady && modelId) return `Model ${modelId} active`;
        return 'Resolving active model…';
    })();

    return (
        <Box sx={{ p: { xs: 2, md: 3 }, bgcolor: '#F6F7F9', minHeight: 'calc(100vh - 120px)' }}>
            <Stack
                direction={{ xs: 'column', md: 'row' }}
                justifyContent="space-between"
                alignItems={{ xs: 'flex-start', md: 'center' }}
                spacing={2}
                mb={2}
            >
                <Box>
                    <Typography variant="h5" sx={{ fontWeight: 700, color: '#111827' }}>
                        Flexibility Dashboard
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                        Day-ahead optimization: market plan, forecasts, dispatch and customer offers.
                    </Typography>
                </Box>

                <Chip
                    size="small"
                    label={runChipLabel}
                    sx={{
                        fontWeight: 700,
                        fontFamily: 'ui-monospace, monospace',
                        bgcolor: modelLocked
                            ? 'rgba(220,38,38,0.1)'
                            : (runId || modelReady ? 'rgba(54,184,128,0.12)' : '#F3F4F6'),
                        color: modelLocked
                            ? '#B91C1C'
                            : (runId || modelReady ? '#2a9466' : '#6B7280'),
                    }}
                />
            </Stack>

            <Box
                sx={{
                    bgcolor: '#fff',
                    borderRadius: '14px',
                    border: '1px solid #E5E7EB',
                    mb: 3,
                    px: 1,
                }}
            >
                <Tabs
                    value={tab}
                    onChange={(_, value) => setTab(value)}
                    variant="scrollable"
                    scrollButtons="auto"
                    allowScrollButtonsMobile
                    sx={{
                        minHeight: 48,
                        '& .MuiTab-root': {
                            textTransform: 'none',
                            fontWeight: 600,
                            minHeight: 48,
                            color: '#6B7280',
                        },
                        '& .Mui-selected': {
                            color: `${theme.palette.primary.main} !important`,
                        },
                        '& .MuiTabs-indicator': {
                            background: theme.palette.gradient.main,
                            height: 3,
                            borderRadius: 2,
                        },
                    }}
                >
                    {TABS.map((item) => (
                        <Tab key={item.id} value={item.id} label={item.label} />
                    ))}
                </Tabs>
            </Box>

            <Box>
                {tab === 'plan' && (
                    <DayPlanTab
                        runId={runId}
                        setRunId={setRunId}
                        runMeta={runMeta}
                        setRunMeta={setRunMeta}
                        dayPlan={dayPlan}
                        dayPlanLoading={dayPlanLoading}
                        planEmptyMessage={planEmptyMessage}
                        setPlanEmptyMessage={setPlanEmptyMessage}
                        modelId={modelId}
                        modelLocked={modelLocked}
                        modelMessage={modelMessage}
                        ensureModel={ensureModel}
                        setModelId={setModelId}
                        setModelLocked={setModelLocked}
                        setModelMessage={setModelMessage}
                    />
                )}
                {tab === 'forecast' && <ForecastDataTab runId={runId} />}
                {tab === 'dispatch' && (
                    <DispatchTab
                        runId={runId}
                        dayPlan={dayPlan}
                        dayPlanLoading={dayPlanLoading}
                    />
                )}
                {tab === 'offers' && <CustomerOffersTab runId={runId} />}
            </Box>
        </Box>
    );
};

export default Flexibility;
