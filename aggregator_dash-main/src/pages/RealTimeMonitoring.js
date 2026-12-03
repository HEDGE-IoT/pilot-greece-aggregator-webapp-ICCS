import React, { useState, useEffect, useMemo, useRef } from 'react';
import {
    Box, Paper, Grid, Skeleton, Alert, Typography, Chip, Button, ButtonGroup, Stack,
    FormControl, InputLabel, Select, MenuItem,
} from '@mui/material';
import ZoomInIcon from '@mui/icons-material/ZoomIn';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import HighchartsExporting from 'highcharts/modules/exporting';
import moment from 'moment';
import axios from 'axios';
import { useKeycloak } from "@react-keycloak/web";
import { useTheme } from '@mui/material/styles';
import Unauthorized from "../Layout/Unauthorized";

HighchartsExporting(Highcharts);

const SPAN_OPTIONS = [
    { id: '3h', label: '3h', hours: 3 },
    { id: '6h', label: '6h', hours: 6 },
    { id: '12h', label: '12h', hours: 12 },
    { id: '24h', label: '24h', hours: 24 },
];

const HOUSE_IDS = Array.from({ length: 14 }, (_, i) => String(i + 1));
const DEFAULT_HOUSE_ID = '1';

const parseTs = (value) => moment(value, 'YYYY-MM-DD HH:mm:ss').valueOf();

const chartBoxStyle = {
    display: 'flex',
    flexDirection: 'column',
    justifyContent: 'center',
    padding: '24px',
    backgroundColor: '#fff',
    borderRadius: '16px',
    width: '100%',
    maxWidth: '100%',
    overflow: 'hidden',
    boxShadow: '0 1px 3px rgba(0, 0, 0, 0.1)',
};

const getSpanExtremes = (spanId, bounds) => {
    if (!bounds) return null;
    const option = SPAN_OPTIONS.find((item) => item.id === spanId);
    if (!option) return bounds;
    return {
        min: Math.max(bounds.end - option.hours * 3600 * 1000, bounds.start),
        max: bounds.end,
    };
};

const FILL_PAIR = {
    '#36B880': '#FFC60B',
    '#FFC60B': '#36B880',
};

const createLiveChartOptions = ({ points, windowBounds, span, accent, label }) => {
    if (!points.length || !windowBounds) return null;

    const extremes = getSpanExtremes(span, windowBounds);
    const fillAccent = FILL_PAIR[accent] ?? accent;

    return {
        chart: {
            type: 'areaspline',
            height: 420,
            backgroundColor: 'transparent',
            zoomType: 'x',
            panning: true,
            panKey: 'shift',
            style: { fontFamily: '"Nebula Sans", Segoe UI, Roboto, sans-serif' },
            resetZoomButton: {
                theme: {
                    fill: '#fff',
                    stroke: accent,
                    r: 8,
                    style: { color: accent, fontWeight: '600' },
                    states: { hover: { fill: '#E8F7F0', style: { color: '#2a9466' } } },
                },
                position: { align: 'right', verticalAlign: 'top', x: -10, y: 10 },
            },
        },
        title: { text: null },
        credits: { enabled: false },
        exporting: {
            enabled: true,
            buttons: {
                contextButton: {
                    menuItems: [
                        'viewFullscreen', 'downloadPNG', 'downloadJPEG',
                        'downloadPDF', 'downloadSVG', 'separator',
                        'downloadCSV', 'downloadXLS',
                    ],
                },
            },
        },
        xAxis: {
            type: 'datetime',
            min: extremes.min,
            max: extremes.max,
            tickPixelInterval: 90,
            lineColor: '#E5E7EB',
            tickColor: '#E5E7EB',
            gridLineWidth: 1,
            gridLineColor: '#F3F4F6',
            crosshair: {
                width: 1,
                color: accent,
                dashStyle: 'Dash',
            },
            dateTimeLabelFormats: {
                minute: '%H:%M',
                hour: '%H:%M',
                day: '%e %b',
                week: '%e %b',
            },
            labels: {
                style: { color: '#6B7280', fontSize: '11px', fontWeight: '500' },
                formatter() {
                    const m = moment(this.value);
                    if (m.hour() === 0 && m.minute() === 0) {
                        return m.format('D MMM');
                    }
                    return m.format('HH:mm');
                },
            },
        },
        yAxis: {
            title: {
                text: `${label} (kWh)`,
                style: { color: '#6B7280', fontWeight: '600' },
            },
            gridLineColor: '#F3F4F6',
            labels: {
                style: { color: '#6B7280', fontSize: '11px' },
            },
        },
        tooltip: {
            shared: true,
            useHTML: true,
            backgroundColor: 'rgba(255,255,255,0.96)',
            borderColor: '#E5E7EB',
            borderRadius: 12,
            shadow: {
                color: 'rgba(0,0,0,0.08)',
                offsetX: 0,
                offsetY: 4,
                opacity: 1,
                width: 8,
            },
            formatter() {
                const point = this.points?.[0] ?? this;
                return `
                    <div style="padding:4px 2px;font-family:'Nebula Sans',sans-serif">
                        <div style="color:#6B7280;font-size:12px;margin-bottom:4px">
                            ${moment(point.x).format('ddd D MMM YYYY · HH:mm')}
                        </div>
                        <div style="font-size:16px;font-weight:700;color:#111827">
                            ${Highcharts.numberFormat(point.y, 2)}
                            <span style="font-size:12px;font-weight:500;color:#6B7280">kWh</span>
                        </div>
                    </div>
                `;
            },
        },
        plotOptions: {
            areaspline: {
                lineWidth: 2.5,
                marker: {
                    enabled: false,
                    radius: 4,
                    fillColor: accent,
                    lineWidth: 2,
                    lineColor: '#fff',
                    states: { hover: { enabled: true } },
                },
                fillColor: {
                    linearGradient: { x1: 0, y1: 0, x2: 0, y2: 1 },
                    stops: [
                        [0, Highcharts.color(fillAccent).setOpacity(0.35).get('rgba')],
                        [1, Highcharts.color(fillAccent).setOpacity(0.02).get('rgba')],
                    ],
                },
                states: {
                    hover: { lineWidth: 3 },
                },
            },
        },
        series: [
            {
                name: label,
                data: points.map((p) => [p.x, p.y]),
                color: accent,
            },
        ],
        legend: { enabled: false },
    };
};

const LiveSeriesPanel = ({
    title,
    subtitle,
    points,
    meta,
    loading,
    error,
    errorMessage,
    accent,
    label,
    theme,
    extraControls,
}) => {
    const chartRef = useRef(null);
    const [span, setSpan] = useState('24h');

    const windowBounds = useMemo(() => {
        if (!points.length) return null;
        return { start: points[0].x, end: points[points.length - 1].x };
    }, [points]);

    useEffect(() => {
        const chart = chartRef.current?.chart;
        const extremes = getSpanExtremes(span, windowBounds);
        if (!chart || !extremes) return;
        chart.xAxis[0].setExtremes(extremes.min, extremes.max);
    }, [span, windowBounds]);

    useEffect(() => {
        const chart = chartRef.current?.chart;
        const container = chart?.container?.parentElement;
        if (!chart || !container || loading || error) return;

        const observer = new ResizeObserver(() => {
            if (!chartRef.current?.chart || chartRef.current.chart !== chart) return;
            if (!chart.container || !chart.options) return;
            try {
                chart.reflow();
            } catch (_) {
                // Chart may be mid-destroy during route/layout changes
            }
        });
        observer.observe(container);
        return () => observer.disconnect();
    }, [loading, error, points]);

    const chartOptions = useMemo(
        () => createLiveChartOptions({ points, windowBounds, span, accent, label }),
        [points, windowBounds, span, accent, label]
    );

    return (
        <Paper style={chartBoxStyle}>
            <Stack
                direction={{ xs: 'column', md: 'row' }}
                justifyContent="space-between"
                alignItems={{ xs: 'flex-start', md: 'center' }}
                spacing={2}
                mb={2}
            >
                <Box>
                    <Typography variant="h6" sx={{ fontWeight: 700, color: '#1F2937' }}>
                        {title}
                    </Typography>
                    <Typography variant="body2" color="text.secondary" mt={0.5}>
                        {subtitle}
                    </Typography>
                </Box>

                {!loading && !error && (
                    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap alignItems="center">
                        {extraControls}
                        <ButtonGroup size="small" variant="outlined">
                            {SPAN_OPTIONS.map((option) => (
                                <Button
                                    key={option.id}
                                    onClick={() => setSpan(option.id)}
                                    variant={span === option.id ? 'contained' : 'outlined'}
                                    sx={{
                                        textTransform: 'none',
                                        fontWeight: 600,
                                        ...(span === option.id && {
                                            background: theme.palette.gradient.main,
                                            borderColor: 'transparent',
                                            color: 'white',
                                            '&:hover': {
                                                background: theme.palette.gradient.main,
                                                opacity: 0.92,
                                            },
                                        }),
                                    }}
                                >
                                    {option.label}
                                </Button>
                            ))}
                        </ButtonGroup>
                    </Stack>
                )}
            </Stack>

            {!loading && !error && meta && (
                <Box display="flex" flexWrap="wrap" gap={1} mb={2}>
                    {meta.house_id != null && (
                        <Chip size="small" label={`House ${meta.house_id}`} sx={{ fontWeight: 600 }} />
                    )}
                    {meta.signal && (
                        <Chip size="small" label={meta.signal} sx={{ fontWeight: 600 }} />
                    )}
                    <Chip
                        size="small"
                        icon={<ZoomInIcon />}
                        label={`${meta.interval_minutes}-min buckets`}
                        sx={{ fontWeight: 600 }}
                    />
                    <Chip size="small" label={meta.timezone} sx={{ fontWeight: 600 }} />
                    <Chip
                        size="small"
                        label={`${meta.window_start} → ${meta.window_end}`}
                        sx={{ fontWeight: 600 }}
                    />
                    <Chip
                        size="small"
                        label={meta.is_complete ? 'Complete window' : 'Partial window'}
                        color={meta.is_complete ? 'success' : 'warning'}
                        variant="outlined"
                        sx={{ fontWeight: 600 }}
                    />
                </Box>
            )}

            {loading ? (
                <Skeleton variant="rectangular" height={400} animation="wave" sx={{ borderRadius: 2 }} />
            ) : error ? (
                <Alert severity="warning" sx={{ textAlign: 'center', mt: 2 }}>
                    {errorMessage}
                </Alert>
            ) : (
                <HighchartsReact
                    highcharts={Highcharts}
                    options={chartOptions}
                    ref={chartRef}
                />
            )}
        </Paper>
    );
};

const RealTimeMonitoring = () => {
    const { keycloak, initialized } = useKeycloak();
    const theme = useTheme();
    const auth = initialized && keycloak.authenticated;

    const [consumptionPoints, setConsumptionPoints] = useState([]);
    const [consumptionMeta, setConsumptionMeta] = useState(null);
    const [loadingConsumption, setLoadingConsumption] = useState(true);
    const [consumptionError, setConsumptionError] = useState(false);

    const [houseId, setHouseId] = useState(DEFAULT_HOUSE_ID);
    const [productionPoints, setProductionPoints] = useState([]);
    const [productionMeta, setProductionMeta] = useState(null);
    const [loadingProduction, setLoadingProduction] = useState(true);
    const [productionError, setProductionError] = useState(false);

    useEffect(() => {
        if (!auth) return;

        const fetchConsumption = () => {
            setConsumptionError(false);

            axios
                .get('/real-time/aggregated-consumption')
                .then((res) => {
                    const series = res.data.consumption ?? [];
                    setConsumptionPoints(
                        series.map((point) => ({
                            x: parseTs(point.timestamp),
                            y: point.consumption_kwh,
                        }))
                    );
                    setConsumptionMeta({
                        timezone: res.data.timezone,
                        interval_minutes: res.data.interval_minutes,
                        window_start: res.data.window_start,
                        window_end: res.data.window_end,
                        expected_intervals: res.data.expected_intervals,
                        is_complete: res.data.is_complete,
                    });
                })
                .catch(() => {
                    console.error('Error fetching aggregated consumption data');
                    setConsumptionError(true);
                })
                .finally(() => setLoadingConsumption(false));
        };

        fetchConsumption();
        const interval = setInterval(fetchConsumption, 300000);
        return () => clearInterval(interval);
    }, [auth]);

    useEffect(() => {
        if (!auth || !houseId) return;

        let cancelled = false;
        setLoadingProduction(true);
        setProductionError(false);

        const fetchProduction = () => {
            axios
                .get(`/real-time/aggregated-production/${houseId}`)
                .then((res) => {
                    if (cancelled) return;
                    const series = res.data.production ?? [];
                    setProductionPoints(
                        series.map((point) => ({
                            x: parseTs(point.timestamp),
                            y: point.production_kwh,
                        }))
                    );
                    setProductionMeta({
                        house_id: res.data.house_id,
                        signal: res.data.signal,
                        timezone: res.data.timezone,
                        interval_minutes: res.data.interval_minutes,
                        window_start: res.data.window_start,
                        window_end: res.data.window_end,
                        expected_intervals: res.data.expected_intervals,
                        is_complete: res.data.is_complete,
                    });
                })
                .catch(() => {
                    if (cancelled) return;
                    console.error('Error fetching aggregated production data');
                    setProductionError(true);
                })
                .finally(() => {
                    if (!cancelled) setLoadingProduction(false);
                });
        };

        fetchProduction();
        const interval = setInterval(fetchProduction, 300000);
        return () => {
            cancelled = true;
            clearInterval(interval);
        };
    }, [auth, houseId]);

    if (initialized && !auth) {
        return <Unauthorized />;
    }

    return (
        <Box sx={{ padding: 3 }}>
            <Grid container spacing={3}>
                <Grid item xs={12}>
                    <LiveSeriesPanel
                        title="Live View (Consumption)"
                        subtitle="Drag to zoom · Shift+drag to pan · Use span buttons to jump"
                        points={consumptionPoints}
                        meta={consumptionMeta}
                        loading={loadingConsumption}
                        error={consumptionError}
                        errorMessage="Failed to load consumption data. Please try again later."
                        accent="#36B880"
                        label="Consumption"
                        theme={theme}
                    />
                </Grid>

                <Grid item xs={12}>
                    <LiveSeriesPanel
                        title="Live View (Production)"
                        subtitle="House PV realtime · Drag to zoom · Shift+drag to pan · Use span buttons to jump"
                        points={productionPoints}
                        meta={productionMeta}
                        loading={loadingProduction}
                        error={productionError}
                        errorMessage="Failed to load production data. Please try again later."
                        accent="#FFC60B"
                        label="Production"
                        theme={theme}
                        extraControls={(
                            <FormControl size="small" sx={{ minWidth: 120 }}>
                                <InputLabel id="house-id-label">House</InputLabel>
                                <Select
                                    labelId="house-id-label"
                                    label="House"
                                    value={houseId}
                                    onChange={(e) => setHouseId(e.target.value)}
                                    sx={{ fontWeight: 600 }}
                                >
                                    {HOUSE_IDS.map((id) => (
                                        <MenuItem key={id} value={id}>
                                            House {id}
                                        </MenuItem>
                                    ))}
                                </Select>
                            </FormControl>
                        )}
                    />
                </Grid>
            </Grid>
        </Box>
    );
};

export default RealTimeMonitoring;
