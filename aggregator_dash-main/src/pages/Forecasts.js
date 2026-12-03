import React, { useState, useEffect, useMemo, useRef } from 'react';
import {
    Box, Typography, Paper, Grid, Skeleton, Alert, Chip, Stack,
    FormControl, InputLabel, Select, MenuItem,
} from '@mui/material';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import moment from 'moment';
import HighchartsExporting from 'highcharts/modules/exporting';
import HighchartsExportData from 'highcharts/modules/export-data';
import HighchartsMore from 'highcharts/highcharts-more';
import InfoIcon from '@mui/icons-material/Info';
import MemoryIcon from '@mui/icons-material/Memory';
import GroupsIcon from '@mui/icons-material/Groups';
import WbSunnyIcon from '@mui/icons-material/WbSunny';
import axios from 'axios';
import { useKeycloak } from "@react-keycloak/web";
import Unauthorized from "../Layout/Unauthorized";

HighchartsExporting(Highcharts);
HighchartsExportData(Highcharts);
HighchartsMore(Highcharts);

const chartDetails = {
    consumption: {
        title: "Electricity Consumption Forecast",
        subtitle: "24-hour ahead household consumption forecast.",
    },
    production: {
        title: "Electricity Production Forecast",
        subtitle: "Fixed 24-hour ahead PV production forecast, in 15-minute steps.",
    },
};

/** Dédie PV house IDs supported by the production forecast API */
const PV_HOUSE_IDS = Array.from({ length: 14 }, (_, i) => String(i + 1));
const DEFAULT_HOUSE_ID = '1';

const parseTs = (value) => {
    const iso = moment(value, moment.ISO_8601, true);
    if (iso.isValid()) return iso.valueOf();
    return moment(value, 'YYYY-MM-DD HH:mm:ss').valueOf();
};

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

/** Contrasting fill so the error band stays readable against the forecast line */
const MARGIN_PAIR = {
    '#36B880': '#FFC60B',
    '#FFC60B': '#36B880',
};

const buildForecastChartOptions = ({
    points,
    yAxisTitle,
    accent,
    unit = 'kWh',
}) => {
    if (!points.length) return null;

    const rangeData = points.map((p) => [p.x, p.low, p.high]);
    const lineData = points.map((p) => [p.x, p.y]);
    const marginAccent = MARGIN_PAIR[accent] ?? '#161F6D';

    return {
        chart: {
            type: 'spline',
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
                    states: { hover: { fill: '#FFF8E1', style: { color: accent } } },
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
                text: yAxisTitle,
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
                const ts = this.x;
                const forecastPoint = this.points?.find((p) => p.series.name === 'Forecast');
                const rangePoint = this.points?.find((p) => p.series.name === 'Error Margin');
                const y = forecastPoint?.y ?? this.y;
                const low = rangePoint?.point?.low;
                const high = rangePoint?.point?.high;

                return `
                    <div style="padding:4px 2px;font-family:'Nebula Sans',sans-serif">
                        <div style="color:#6B7280;font-size:12px;margin-bottom:4px">
                            ${moment(ts).format('ddd D MMM YYYY · HH:mm')}
                        </div>
                        <div style="font-size:16px;font-weight:700;color:#111827">
                            ${Highcharts.numberFormat(y, 4)}
                            <span style="font-size:12px;font-weight:500;color:#6B7280">${unit}</span>
                        </div>
                        ${low != null && high != null ? `
                            <div style="margin-top:4px;font-size:12px;color:#6B7280">
                                Range: ${Highcharts.numberFormat(low, 4)} – ${Highcharts.numberFormat(high, 4)} ${unit}
                            </div>
                        ` : ''}
                    </div>
                `;
            },
        },
        plotOptions: {
            spline: {
                lineWidth: 2.5,
                marker: {
                    enabled: false,
                    radius: 4,
                    fillColor: accent,
                    lineWidth: 2,
                    lineColor: '#fff',
                    states: { hover: { enabled: true } },
                },
                states: {
                    hover: { lineWidth: 3 },
                },
            },
            arearange: {
                marker: { enabled: false },
                lineWidth: 0,
                fillOpacity: 0.4,
                zIndex: 0,
                states: { hover: { enabled: false } },
            },
        },
        series: [
            {
                name: 'Forecast',
                type: 'spline',
                data: lineData,
                zIndex: 1,
                color: accent,
            },
            {
                name: 'Error Margin',
                type: 'arearange',
                data: rangeData,
                color: Highcharts.color(marginAccent).setOpacity(0.55).get('rgba'),
                fillColor: Highcharts.color(marginAccent).setOpacity(0.32).get('rgba'),
                enableMouseTracking: true,
                showInLegend: true,
                zIndex: 0,
            },
        ],
        legend: {
            enabled: true,
            align: 'right',
            verticalAlign: 'top',
            x: -48,
            symbolWidth: 16,
            itemStyle: { color: '#6B7280', fontWeight: '600', fontSize: '12px' },
        },
    };
};

const Forecasts = () => {
    const { keycloak, initialized } = useKeycloak();
    const auth = initialized && keycloak.authenticated;
    const chartRef = useRef(null);
    const productionChartRef = useRef(null);

    const [deviceIds, setDeviceIds] = useState([]);
    const [selectedDeviceId, setSelectedDeviceId] = useState('');
    const [modelInfo, setModelInfo] = useState(null);
    const [forecastPoints, setForecastPoints] = useState([]);
    const [loadingDevices, setLoadingDevices] = useState(true);
    const [loadingForecast, setLoadingForecast] = useState(false);
    const [error, setError] = useState(false);

    const [houseId, setHouseId] = useState(DEFAULT_HOUSE_ID);
    const [productionPoints, setProductionPoints] = useState([]);
    const [productionMeta, setProductionMeta] = useState(null);
    const [loadingProduction, setLoadingProduction] = useState(false);
    const [productionError, setProductionError] = useState(false);

    useEffect(() => {
        if (!auth) return;

        setLoadingDevices(true);
        setError(false);

        axios
            .get('/forecast/household-global/device-ids')
            .then((res) => {
                const ids = res.data.device_ids ?? [];
                setDeviceIds(ids);
                if (ids.length) {
                    setSelectedDeviceId(ids[0]);
                }
            })
            .catch(() => {
                console.error('Error fetching household device IDs');
                setError(true);
            })
            .finally(() => setLoadingDevices(false));
    }, [auth]);

    useEffect(() => {
        if (!auth || !selectedDeviceId) return;

        setLoadingForecast(true);
        setError(false);

        axios
            .get(`/forecast/household-global/${selectedDeviceId}/24h-recursive-weather`)
            .then((res) => {
                const forecast = res.data.forecast ?? [];
                setModelInfo(res.data.model_info ?? null);
                setForecastPoints(
                    forecast.map((point) => ({
                        x: parseTs(point.timestamp),
                        y: point.forecasted_energy_usage,
                        low: point.lower_bound,
                        high: point.upper_bound,
                    }))
                );
            })
            .catch(() => {
                console.error('Error fetching 24h recursive forecast');
                setError(true);
                setForecastPoints([]);
                setModelInfo(null);
            })
            .finally(() => setLoadingForecast(false));
    }, [auth, selectedDeviceId]);

    useEffect(() => {
        if (!auth || !houseId) return;

        setLoadingProduction(true);
        setProductionError(false);

        axios
            .get('/pv/forecast', {
                params: {
                    dedie: true,
                    house_id: houseId,
                },
            })
            .then((res) => {
                const forecast = res.data.forecast ?? [];
                setProductionMeta({
                    house_id: res.data.house_id,
                    capacity_kw: res.data.capacity_kw,
                    signal: res.data.signal,
                    trained_houses: res.data.trained_houses,
                });
                setProductionPoints(
                    forecast.map((point) => ({
                        x: parseTs(point.timestamp),
                        y: point.forecasted_production_kwh,
                        low: point.lower_bound,
                        high: point.upper_bound,
                    }))
                );
            })
            .catch(() => {
                console.error('Error fetching PV production forecast');
                setProductionError(true);
                setProductionPoints([]);
                setProductionMeta(null);
            })
            .finally(() => setLoadingProduction(false));
    }, [auth, houseId]);

    const chartOptions = useMemo(
        () => buildForecastChartOptions({
            points: forecastPoints,
            yAxisTitle: 'Consumption (kWh)',
            accent: '#36B880',
        }),
        [forecastPoints]
    );

    const productionOptions = useMemo(
        () => buildForecastChartOptions({
            points: productionPoints,
            yAxisTitle: 'Production (kWh)',
            accent: '#FFC60B',
        }),
        [productionPoints]
    );

    useEffect(() => {
        const chartEntries = [
            { ref: chartRef, chart: chartRef.current?.chart },
            { ref: productionChartRef, chart: productionChartRef.current?.chart },
        ].filter((entry) => entry.chart?.container?.parentElement);

        if (!chartEntries.length) return;

        const observers = chartEntries.map(({ ref, chart }) => {
            const container = chart.container.parentElement;
            const observer = new ResizeObserver(() => {
                if (!ref.current?.chart || ref.current.chart !== chart) return;
                if (!chart.container || !chart.options) return;
                try {
                    chart.reflow();
                } catch (_) {
                    // Chart may be mid-destroy during route/layout changes
                }
            });
            observer.observe(container);
            return observer;
        });

        return () => observers.forEach((observer) => observer.disconnect());
    }, [forecastPoints, productionPoints, loadingDevices, loadingForecast, loadingProduction, error, productionError]);

    if (initialized && !auth) return <Unauthorized />;

    const isLoading = loadingDevices || loadingForecast;

    return (
        <Box sx={{ padding: 3 }}>
            <Grid container spacing={3}>
                <Grid item xs={12}>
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
                                    {chartDetails.consumption.title}
                                </Typography>
                                    <Typography
                                        variant="body2"
                                        color="text.secondary"
                                        mt={0.5}
                                        sx={{ display: 'flex', alignItems: 'center' }}
                                    >
                                        <InfoIcon sx={{ fontSize: 16, mr: 1, color: '#36B880' }} />
                                        {chartDetails.consumption.subtitle}
                                    </Typography>
                                </Box>

                                {!loadingDevices && deviceIds.length > 0 && (
                                    <FormControl size="small" sx={{ minWidth: 280 }}>
                                        <InputLabel id="device-id-label">Household device</InputLabel>
                                        <Select
                                            labelId="device-id-label"
                                            value={selectedDeviceId}
                                            label="Household device"
                                            onChange={(e) => setSelectedDeviceId(e.target.value)}
                                        >
                                            {deviceIds.map((id) => (
                                                <MenuItem key={id} value={id}>
                                                    {id}
                                                </MenuItem>
                                            ))}
                                        </Select>
                                    </FormControl>
                                )}
                            </Stack>

                            {!isLoading && !error && modelInfo && (
                                <Box display="flex" flexWrap="wrap" gap={1} mb={2}>
                                    <Chip
                                        size="small"
                                        icon={<MemoryIcon />}
                                        label={`Model version: ${modelInfo.version}`}
                                        sx={{
                                            fontWeight: 600,
                                            backgroundColor: 'rgba(54, 184, 128, 0.12)',
                                            color: '#2a9466',
                                            border: '1px solid rgba(54, 184, 128, 0.35)',
                                            '& .MuiChip-icon': { color: '#36B880' },
                                        }}
                                    />
                                    <Chip
                                        size="small"
                                        icon={<GroupsIcon />}
                                        label={`Households trained: ${modelInfo.num_households_trained}`}
                                        sx={{
                                            fontWeight: 600,
                                            backgroundColor: 'rgba(255, 198, 11, 0.15)',
                                            color: '#9A7600',
                                            border: '1px solid rgba(255, 198, 11, 0.45)',
                                            '& .MuiChip-icon': { color: '#FFC60B' },
                                        }}
                                    />
                                    {modelInfo.weather_source && (
                                        <Chip
                                            size="small"
                                            icon={<WbSunnyIcon />}
                                            label={`Weather: ${modelInfo.weather_source}`}
                                            sx={{
                                                fontWeight: 600,
                                                backgroundColor: 'rgba(54, 184, 128, 0.08)',
                                                color: '#36B880',
                                                border: '1px solid rgba(54, 184, 128, 0.28)',
                                                '& .MuiChip-icon': { color: '#36B880' },
                                            }}
                                        />
                                    )}
                                </Box>
                            )}

                            {isLoading ? (
                                <Skeleton variant="rectangular" height={400} animation="wave" sx={{ borderRadius: 2 }} />
                            ) : error ? (
                                <Alert severity="warning" sx={{ textAlign: 'center', mt: 2 }}>
                                    Failed to load forecast data. Please try again later.
                                </Alert>
                            ) : (
                                <HighchartsReact highcharts={Highcharts} options={chartOptions} ref={chartRef} />
                            )}
                        </Paper>
                    </Grid>

                    <Grid item xs={12}>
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
                                        {chartDetails.production.title}
                                    </Typography>
                                    <Typography
                                        variant="body2"
                                        color="text.secondary"
                                        mt={0.5}
                                        sx={{ display: 'flex', alignItems: 'center' }}
                                    >
                                        <InfoIcon sx={{ fontSize: 16, mr: 1, color: '#FFC60B' }} />
                                        {chartDetails.production.subtitle}
                                    </Typography>
                                </Box>

                                <FormControl size="small" sx={{ minWidth: 110 }}>
                                    <InputLabel id="pv-house-label">House</InputLabel>
                                    <Select
                                        labelId="pv-house-label"
                                        value={houseId}
                                        label="House"
                                        onChange={(e) => setHouseId(e.target.value)}
                                    >
                                        {PV_HOUSE_IDS.map((id) => (
                                            <MenuItem key={id} value={id}>
                                                House {id}
                                            </MenuItem>
                                        ))}
                                    </Select>
                                </FormControl>
                            </Stack>

                            {!loadingProduction && !productionError && productionMeta && (
                                <Box display="flex" flexWrap="wrap" gap={1} mb={2}>
                                    <Chip
                                        size="small"
                                        label={`House ${productionMeta.house_id ?? houseId}`}
                                        sx={{
                                            fontWeight: 600,
                                            backgroundColor: 'rgba(255, 198, 11, 0.15)',
                                            color: '#9A7600',
                                            border: '1px solid rgba(255, 198, 11, 0.45)',
                                        }}
                                    />
                                    {productionMeta.capacity_kw != null && (
                                        <Chip
                                            size="small"
                                            icon={<WbSunnyIcon />}
                                            label={`Capacity: ${Number(productionMeta.capacity_kw).toFixed(2)} kW`}
                                            sx={{
                                                fontWeight: 600,
                                                backgroundColor: 'rgba(255, 198, 11, 0.08)',
                                                color: '#9A7600',
                                                border: '1px solid rgba(255, 198, 11, 0.35)',
                                                '& .MuiChip-icon': { color: '#FFC60B' },
                                            }}
                                        />
                                    )}
                                    {productionMeta.signal && (
                                        <Chip
                                            size="small"
                                            label={`Signal: ${productionMeta.signal}`}
                                            sx={{
                                                fontWeight: 600,
                                                backgroundColor: 'rgba(22, 31, 109, 0.08)',
                                                color: '#161F6D',
                                                border: '1px solid rgba(22, 31, 109, 0.2)',
                                            }}
                                        />
                                    )}
                                </Box>
                            )}

                            {loadingProduction ? (
                                <Skeleton variant="rectangular" height={400} animation="wave" sx={{ borderRadius: 2 }} />
                            ) : productionError ? (
                                <Alert severity="warning" sx={{ textAlign: 'center', mt: 2 }}>
                                    Failed to load production forecast. Please try again later.
                                </Alert>
                            ) : (
                                <HighchartsReact
                                    highcharts={Highcharts}
                                    options={productionOptions}
                                    ref={productionChartRef}
                                />
                            )}
                        </Paper>
                </Grid>
            </Grid>
        </Box>
    );
};

export default Forecasts;
