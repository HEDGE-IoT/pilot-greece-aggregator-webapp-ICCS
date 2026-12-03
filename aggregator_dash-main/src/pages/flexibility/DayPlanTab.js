import React, { useMemo, useState, useEffect } from 'react';
import {
    Box, Button, TextField, Stack, Typography, Alert, Skeleton,
    CircularProgress, Chip, Table, TableBody, TableCell, TableHead, TableRow,
} from '@mui/material';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import { PageHeader, Panel, MetricCard } from './ui';
import { createRun } from './api';
import { buildBidsFromOffer, normalizeRunSummary } from './normalize';
import {
    DEFAULT_SEED, tomorrowIso, formatKwh, formatEuroPerKwh,
    getStoredRunId, setStoredRunId, NO_SHIFT_OPPORTUNITIES_MSG,
    MODEL_UNAVAILABLE_MSG, OPTIMIZATION_LONG_RUNNING_MSG,
} from './constants';

const DayPlanTab = ({
    runId, setRunId, runMeta, setRunMeta, dayPlan, dayPlanLoading,
    planEmptyMessage, setPlanEmptyMessage,
    modelId, modelLocked, modelMessage, ensureModel,
    setModelId, setModelLocked, setModelMessage,
}) => {
    const [date, setDate] = useState(tomorrowIso());
    const [running, setRunning] = useState(false);
    const [error, setError] = useState(null);
    const [selectedSlot, setSelectedSlot] = useState(null);

    // Restore stored run for the selected day (guide step 4)
    useEffect(() => {
        const stored = getStoredRunId(date);
        setError(null);
        setPlanEmptyMessage?.(null);
        if (stored) {
            setRunId(stored);
        } else {
            setRunId(null);
            setRunMeta(null);
        }
    }, [date, setRunId, setRunMeta, setPlanEmptyMessage]);

    useEffect(() => {
        const first = dayPlan?.offerSlots?.[0]?.slot;
        if (first == null) {
            setSelectedSlot(null);
            return;
        }
        setSelectedSlot((prev) => {
            if (prev != null && dayPlan.offerSlots.some((o) => o.slot === prev)) return prev;
            return first;
        });
    }, [dayPlan]);

    const selectedOffer = useMemo(
        () => dayPlan?.offerSlots?.find((o) => o.slot === selectedSlot) || null,
        [dayPlan, selectedSlot]
    );

    const bids = useMemo(() => buildBidsFromOffer(selectedOffer), [selectedOffer]);

    const handleRun = async () => {
        if (modelLocked) return;
        setRunning(true);
        setError(null);
        setPlanEmptyMessage?.(null);
        try {
            const ensured = await ensureModel();
            if (!ensured?.ok) {
                setModelLocked(true);
                setModelMessage(ensured?.message || MODEL_UNAVAILABLE_MSG);
                setError(ensured?.message || MODEL_UNAVAILABLE_MSG);
                return;
            }
            const resolvedModelId = ensured.activeModelId || modelId;
            if (resolvedModelId) setModelId?.(resolvedModelId);
            if (!resolvedModelId) {
                setError(MODEL_UNAVAILABLE_MSG);
                return;
            }
            const res = await createRun({
                date,
                modelId: resolvedModelId,
                seed: DEFAULT_SEED,
            });
            const summary = normalizeRunSummary(res.data);
            setStoredRunId(date, summary.runId);
            setRunMeta(summary);
            setRunId(summary.runId);
        } catch (err) {
            setError(err?.response?.data?.detail || 'Optimization run failed.');
        } finally {
            setRunning(false);
        }
    };

    const handleDateChange = (nextDate) => {
        setDate(nextDate);
    };

    const chartOptions = useMemo(() => {
        if (!dayPlan?.chart?.length) return null;
        const categories = dayPlan.chart.map((c) => c.time);
        const colors = dayPlan.chart.map((c) => {
            if (c.kind === 'peak' || c.offer) return '#E8A317';
            if (c.kind === 'valley') return '#36B880';
            return '#D1D5DB';
        });
        return {
            chart: { type: 'column', height: 320, backgroundColor: 'transparent' },
            title: { text: null },
            credits: { enabled: false },
            legend: { enabled: false },
            xAxis: {
                categories,
                tickInterval: 12,
                labels: { style: { color: '#6B7280', fontSize: '11px' } },
                lineColor: '#E5E7EB',
            },
            yAxis: {
                title: { text: 'MCP (€/kWh)', style: { color: '#6B7280', fontWeight: 600 } },
                gridLineColor: '#F3F4F6',
            },
            tooltip: {
                formatter() {
                    const idx = this.point?.index;
                    const point = Number.isInteger(idx) ? dayPlan.chart[idx] : null;
                    const time = point?.time ?? this.point?.category ?? this.x ?? '';
                    return `<b>${time}</b><br/>MCP: ${Highcharts.numberFormat(this.y, 3)} €/kWh`;
                },
            },
            plotOptions: {
                column: {
                    borderWidth: 0,
                    pointPadding: 0.05,
                    groupPadding: 0.05,
                    colorByPoint: true,
                },
            },
            series: [{
                name: 'MCP',
                data: dayPlan.chart.map((c, i) => ({ y: c.mcp, color: colors[i] })),
            }],
        };
    }, [dayPlan]);

    const bidChartOptions = useMemo(() => {
        if (!bids?.steps?.length) return null;
        return {
            chart: { type: 'bar', height: 200, backgroundColor: 'transparent' },
            title: { text: null },
            credits: { enabled: false },
            legend: { enabled: false },
            xAxis: {
                categories: bids.steps.map((s) => `Step ${s.index}`),
                labels: { style: { fontWeight: 600, color: '#6B7280' } },
            },
            yAxis: {
                title: { text: null },
                gridLineColor: '#F3F4F6',
            },
            tooltip: {
                pointFormat: '{point.y:.3f} €/kWh · {point.quantity:.3f} kWh',
            },
            plotOptions: {
                bar: {
                    borderRadius: 6,
                    pointWidth: 22,
                    dataLabels: {
                        enabled: true,
                        format: '{y:.3f} €/kWh',
                        style: { fontWeight: 700, color: '#9A7600', textOutline: 'none' },
                    },
                },
            },
            series: [{
                name: 'Price',
                data: bids.steps.map((s) => ({ y: s.price, quantity: s.quantity })),
                color: '#E8A317',
            }],
        };
    }, [bids]);

    const summary = dayPlan?.summary || runMeta;
    const emptyBidded = Boolean(dayPlan && !dayPlanLoading && !dayPlan.offerSlots?.length);

    return (
        <Box>
            <PageHeader
                title="Daily offer plan"
                subtitle="15-minute intervals selected for market offers: peak reduction, load transfer window, quantity and average incentive."
            />

            <Panel sx={{ mb: 3 }}>
                <Stack
                    direction={{ xs: 'column', lg: 'row' }}
                    spacing={2}
                    alignItems={{ xs: 'stretch', lg: 'center' }}
                    flexWrap="wrap"
                    useFlexGap
                >
                    <TextField
                        label="Day"
                        type="date"
                        size="small"
                        value={date}
                        onChange={(e) => handleDateChange(e.target.value)}
                        InputLabelProps={{ shrink: true }}
                        sx={{ minWidth: 160 }}
                    />
                    <Button
                        variant="contained"
                        onClick={handleRun}
                        disabled={running || modelLocked}
                        startIcon={running ? <CircularProgress size={16} color="inherit" /> : null}
                        sx={{
                            textTransform: 'none',
                            fontWeight: 700,
                            color: '#fff',
                            background: (theme) => theme.palette.gradient.main,
                            px: 2.5,
                            whiteSpace: 'nowrap',
                            '&:hover': {
                                background: (theme) => theme.palette.gradient.main,
                                opacity: 0.92,
                            },
                        }}
                    >
                        {running ? 'Running optimization…' : 'Execute optimization'}
                    </Button>
                    <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                        {runId && (
                            <Chip
                                size="small"
                                color="success"
                                variant="outlined"
                                label={`Completed · ${String(runId).slice(0, 8)}`}
                                sx={{ fontWeight: 700 }}
                            />
                        )}
                        <Typography variant="caption" color="text.secondary">
                            {modelId ? `Model ${modelId}` : 'No model resolved'} · seed {DEFAULT_SEED}
                        </Typography>
                    </Stack>
                </Stack>
                {running && (
                    <Alert severity="info" sx={{ mt: 2 }}>
                        {OPTIMIZATION_LONG_RUNNING_MSG}
                    </Alert>
                )}
                {(error || modelMessage) && (
                    <Alert severity="warning" sx={{ mt: 2 }}>
                        {error || modelMessage}
                    </Alert>
                )}
                {planEmptyMessage && !running && (
                    <Alert severity="info" sx={{ mt: 2 }}>
                        {planEmptyMessage}
                        {' '}
                        Run a new optimization for this day.
                    </Alert>
                )}
            </Panel>

            <Box
                display="grid"
                gridTemplateColumns={{ xs: '1fr 1fr', md: 'repeat(5, 1fr)' }}
                gap={2}
                mb={3}
            >
                <MetricCard label="15-min intervals" value={summary?.intervalsTotal ?? 96} />
                <MetricCard label="With offer" value={summary?.intervalsWithOffer ?? summary?.withOffer ?? '—'} />
                <MetricCard label="Total quantity" value={formatKwh(summary?.totalQuantity, 2)} />
                <MetricCard label="Avg incentive" value={formatEuroPerKwh(summary?.avgIncentive)} />
                <MetricCard label="Devices" value={summary?.deviceCount ?? '—'} />
            </Box>

            <Panel sx={{ mb: 3 }}>
                <Typography variant="subtitle1" fontWeight={700} mb={0.5}>
                    MCP price per 15-min and shift pairs
                </Typography>
                <Stack direction="row" spacing={2} mb={2} flexWrap="wrap" useFlexGap>
                    <Typography variant="caption" sx={{ color: '#E8A317', fontWeight: 700 }}>● Peak with offer (load reduction)</Typography>
                    <Typography variant="caption" sx={{ color: '#36B880', fontWeight: 700 }}>● Low price (load transfer)</Typography>
                    <Typography variant="caption" sx={{ color: '#9CA3AF', fontWeight: 700 }}>● Without offer</Typography>
                </Stack>
                {dayPlanLoading ? (
                    <Skeleton height={300} />
                ) : chartOptions ? (
                    <HighchartsReact highcharts={Highcharts} options={chartOptions} />
                ) : (
                    <Alert severity="info">
                        {planEmptyMessage || 'Execute an optimization to populate the day plan chart.'}
                    </Alert>
                )}
            </Panel>

            <Box display="grid" gridTemplateColumns={{ xs: '1fr', lg: '1.3fr 1fr' }} gap={2}>
                <Panel>
                    <Typography variant="subtitle1" fontWeight={700} mb={2}>
                        15-min intervals with offer
                    </Typography>
                    {dayPlanLoading ? (
                        <Skeleton height={200} />
                    ) : emptyBidded ? (
                        <Alert severity="info">{NO_SHIFT_OPPORTUNITIES_MSG}</Alert>
                    ) : !dayPlan?.offerSlots?.length ? (
                        <Alert severity="info">
                            Execute an optimization to see offered intervals.
                        </Alert>
                    ) : (
                        <Table size="small">
                            <TableHead>
                                <TableRow>
                                    <TableCell sx={{ fontWeight: 700 }}>Peak</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Transfer to</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>MCP peak</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Quantity</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Avg incentive</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Offers</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Target</TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {dayPlan.offerSlots.map((row) => (
                                    <TableRow
                                        key={row.slot}
                                        hover
                                        selected={selectedSlot === row.slot}
                                        onClick={() => setSelectedSlot(row.slot)}
                                        sx={{
                                            cursor: 'pointer',
                                            '&.Mui-selected': { bgcolor: 'rgba(54,184,128,0.12)' },
                                        }}
                                    >
                                        <TableCell sx={{ fontWeight: 700 }}>{row.peakTime}</TableCell>
                                        <TableCell>{row.transferTo}</TableCell>
                                        <TableCell>{formatEuroPerKwh(row.mcpPeak)}</TableCell>
                                        <TableCell>{formatKwh(row.quantity)}</TableCell>
                                        <TableCell>{formatEuroPerKwh(row.avgIncentive)}</TableCell>
                                        <TableCell>
                                            {row.offersTotal
                                                ? `${row.offersCount}/${row.offersTotal}`
                                                : (row.offersCount || '—')}
                                        </TableCell>
                                        <TableCell>{row.targetPct ? `${row.targetPct}%` : '—'}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    )}
                </Panel>

                <Panel>
                    <Typography variant="subtitle1" fontWeight={700} mb={1}>
                        Offer curve · {selectedOffer?.peakTime || '—'}
                    </Typography>
                    {bids?.steps?.length ? (
                        <>
                            <Typography variant="body2" color="text.secondary" mb={1}>
                                Shift {bids.peakTime} → {bids.transferTo}
                                {bids.targetPct ? ` · clearing target ${bids.targetPct}%` : ''}
                            </Typography>
                            {bidChartOptions && (
                                <HighchartsReact highcharts={Highcharts} options={bidChartOptions} />
                            )}
                            <Stack direction="row" justifyContent="space-between" mt={1}>
                                <Typography variant="body2" fontWeight={700}>
                                    MTU total
                                </Typography>
                                <Typography variant="body2" fontWeight={700}>
                                    {formatKwh(bids.total)}
                                </Typography>
                            </Stack>
                            <Typography variant="caption" color="text.secondary" display="block" mt={1}>
                                Price steps parsed from day-plan <code>bids_steps</code> (quantity@price).
                            </Typography>
                        </>
                    ) : (
                        <Alert severity="info">Select an offered interval to view its bid curve.</Alert>
                    )}
                </Panel>
            </Box>
        </Box>
    );
};

export default DayPlanTab;
