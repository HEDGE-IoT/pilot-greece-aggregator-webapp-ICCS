import React, { useState, useEffect, useMemo } from 'react';
import {
    Box, Paper, Button, Typography, Skeleton, Alert, ButtonGroup, Stack,
    FormControl, InputLabel, Select, MenuItem,
} from '@mui/material';
import { useTheme } from '@mui/material/styles';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import HighchartsExporting from 'highcharts/modules/exporting';
import BarChartIcon from '@mui/icons-material/BarChart';
import ShowChartIcon from '@mui/icons-material/ShowChart';
import moment from 'moment';
import axios from 'axios';
import { useKeycloak } from "@react-keycloak/web";
import Unauthorized from "../Layout/Unauthorized";

HighchartsExporting(Highcharts);

const parseTs = (value) => moment(value, 'YYYY-MM-DD HH:mm:ss').valueOf();

/** Dédie PV house IDs supported by the historical production APIs */
const PV_HOUSE_IDS = Array.from({ length: 14 }, (_, i) => String(i + 1));
const DEFAULT_HOUSE_ID = '1';

const FILL_PAIR = {
    '#36B880': '#FFC60B',
    '#FFC60B': '#36B880',
};

const createSeriesChartOptions = (points, label, { seriesName, yAxisTitle, accent }) => {
    if (!points.length) return null;

    const fillAccent = FILL_PAIR[accent] ?? accent;

    return {
        chart: {
            type: 'areaspline',
            height: 300,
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
                    if (label === 'Last 7 Days' || (m.hour() === 0 && m.minute() === 0)) {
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
                name: seriesName,
                data: points.map((p) => [p.x, p.y]),
                color: accent,
            },
        ],
        legend: { enabled: false },
    };
};

const boxStyle = {
    display: 'flex',
    flexDirection: 'column',
    justifyContent: 'space-between',
    padding: '20px',
    backgroundColor: '#fff',
    borderRadius: '16px',
    boxShadow: '0 1px 3px rgba(0, 0, 0, 0.1)',
    border: '1px solid #E8F0EC',
};

const StatCard = ({ icon, title, value, theme, inverted = false }) => (
    <Box
        display="flex"
        flexDirection="column"
        alignItems="center"
        justifyContent="center"
        textAlign="center"
        gap={1.25}
        sx={{
            width: '100%',
            py: 2.5,
            px: 1.5,
            borderRadius: '12px',
            bgcolor: '#F8FAF9',
            border: '1px solid #E8F0EC',
            flex: 1,
        }}
    >
        <Box
            sx={{
                width: 64,
                height: 64,
                borderRadius: '16px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
                background: inverted
                    ? theme.palette.fancyInverted.main
                    : theme.palette.gradient.main,
                color: 'white',
                '& .MuiSvgIcon-root': { fontSize: 32 },
            }}
        >
            {icon}
        </Box>
        <Box minWidth={0} width="100%">
            <Typography
                variant="body2"
                color="text.secondary"
                sx={{ lineHeight: 1.3, fontWeight: 500 }}
            >
                {title}
            </Typography>
            <Typography
                variant="h5"
                fontWeight={700}
                sx={{ lineHeight: 1.25, mt: 0.5, color: '#1F2937' }}
            >
                {value}
            </Typography>
            <Typography variant="body2" color="text.secondary" fontWeight={500}>
                kWh
            </Typography>
        </Box>
    </Box>
);

const StatsSidePanel = ({ loading, error, stats, theme, invertedIcons = false }) => (
    <Paper
        style={boxStyle}
        sx={{
            width: { xs: '100%', md: '20%' },
            flexShrink: 0,
            minHeight: { md: 300 },
            justifyContent: 'center',
            gap: 2,
        }}
    >
        {stats.map((stat) =>
            loading ? (
                <Skeleton key={stat.title} variant="rectangular" height={100} sx={{ borderRadius: 2 }} />
            ) : error ? null : (
                <StatCard
                    key={stat.title}
                    theme={theme}
                    icon={stat.icon}
                    title={stat.title}
                    value={stat.value.toFixed(2)}
                    inverted={invertedIcons}
                />
            )
        )}
    </Paper>
);

const PERIOD_META = {
    'Last 24 Hours': {
        button: 'Last 24 Hours',
        subtitle: '24 rolling hourly buckets ending at the latest available monitored hour',
    },
    'Last 7 Days': {
        button: 'Last 7 Days',
        subtitle: '168 rolling hourly buckets ending at the latest available monitored hour',
    },
};

const ChartHeader = ({ title, periodValue, onPeriodChange, tabButtonSx, extras }) => (
    <Stack
        direction={{ xs: 'column', sm: 'row' }}
        justifyContent="space-between"
        alignItems={{ xs: 'flex-start', sm: 'flex-start' }}
        spacing={2}
        mb={2}
    >
        <Box minWidth={0}>
            <Typography variant="h6" sx={{ fontWeight: 700, color: '#1F2937', lineHeight: 1.3 }}>
                {title}
            </Typography>
            <Typography
                variant="body2"
                color="text.secondary"
                sx={{ mt: 0.5, lineHeight: 1.4, maxWidth: 480 }}
            >
                {PERIOD_META[periodValue].subtitle}
            </Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
            {extras}
            <ButtonGroup size="small" variant="outlined">
                {Object.keys(PERIOD_META).map((label) => (
                    <Button
                        key={label}
                        onClick={() => onPeriodChange(label)}
                        variant={periodValue === label ? 'contained' : 'outlined'}
                        sx={tabButtonSx(periodValue === label, label)}
                    >
                        {PERIOD_META[label].button}
                    </Button>
                ))}
            </ButtonGroup>
        </Stack>
    </Stack>
);

const ChartPanel = ({ children, header }) => (
    <Paper
        style={boxStyle}
        sx={{ width: { xs: '100%', md: '80%' }, minWidth: 0, flex: { md: '1 1 80%' } }}
    >
        {header}
        {children}
    </Paper>
);

const mapConsumptionSeries = (res) =>
    (res.data.consumption ?? []).map((point) => ({
        x: parseTs(point.timestamp),
        y: point.consumption_kwh,
    }));

const mapProductionSeries = (res) =>
    (res.data.production ?? []).map((point) => ({
        x: parseTs(point.timestamp),
        y: point.production_kwh,
    }));

const HistoricalStatistics = () => {
    const { keycloak, initialized } = useKeycloak();
    const theme = useTheme();
    const auth = initialized && keycloak.authenticated;

    const [consumptionData, setConsumptionData] = useState({ lastDay: [], lastWeek: [] });
    const [productionData, setProductionData] = useState({ lastDay: [], lastWeek: [] });
    const [loadingConsumption, setLoadingConsumption] = useState(true);
    const [loadingProduction, setLoadingProduction] = useState(true);
    const [consumptionError, setConsumptionError] = useState(false);
    const [productionError, setProductionError] = useState(false);

    const [consumptionTab, setConsumptionTab] = useState('Last 24 Hours');
    const [productionTab, setProductionTab] = useState('Last 24 Hours');
    const [houseId, setHouseId] = useState(DEFAULT_HOUSE_ID);

    useEffect(() => {
        if (!auth) return;

        setLoadingConsumption(true);
        setConsumptionError(false);

        Promise.all([
            axios.get('/historical-statistics/hourly-consumption/last-24-hours'),
            axios.get('/historical-statistics/hourly-consumption/last-7-days'),
        ])
            .then(([lastDayRes, lastWeekRes]) => {
                setConsumptionData({
                    lastDay: mapConsumptionSeries(lastDayRes),
                    lastWeek: mapConsumptionSeries(lastWeekRes),
                });
            })
            .catch((err) => {
                console.error('Error fetching consumption data:', err);
                setConsumptionError(true);
            })
            .finally(() => setLoadingConsumption(false));
    }, [auth]);

    useEffect(() => {
        if (!auth || !houseId) return;

        setLoadingProduction(true);
        setProductionError(false);

        Promise.all([
            axios.get(`/historical-statistics/hourly-production/last-24-hours/${houseId}`),
            axios.get(`/historical-statistics/hourly-production/last-7-days/${houseId}`),
        ])
            .then(([lastDayRes, lastWeekRes]) => {
                setProductionData({
                    lastDay: mapProductionSeries(lastDayRes),
                    lastWeek: mapProductionSeries(lastWeekRes),
                });
            })
            .catch((err) => {
                console.error('Error fetching production data:', err);
                setProductionError(true);
                setProductionData({ lastDay: [], lastWeek: [] });
            })
            .finally(() => setLoadingProduction(false));
    }, [auth, houseId]);

    const consumptionPoints = consumptionTab === 'Last 24 Hours'
        ? consumptionData.lastDay
        : consumptionData.lastWeek;

    const productionPoints = productionTab === 'Last 24 Hours'
        ? productionData.lastDay
        : productionData.lastWeek;

    const avgConsumption = consumptionPoints.length
        ? consumptionPoints.reduce((a, b) => a + b.y, 0) / consumptionPoints.length
        : 0;
    const maxConsumption = consumptionPoints.length
        ? Math.max(...consumptionPoints.map((p) => p.y))
        : 0;

    const avgProduction = productionPoints.length
        ? productionPoints.reduce((a, b) => a + b.y, 0) / productionPoints.length
        : 0;
    const maxProduction = productionPoints.length
        ? Math.max(...productionPoints.map((p) => p.y))
        : 0;

    const consumptionChartOptions = useMemo(
        () => createSeriesChartOptions(consumptionPoints, consumptionTab, {
            seriesName: 'Consumption',
            yAxisTitle: 'Consumption (kWh)',
            accent: '#36B880',
        }),
        [consumptionPoints, consumptionTab]
    );

    const productionChartOptions = useMemo(
        () => createSeriesChartOptions(productionPoints, productionTab, {
            seriesName: 'Production',
            yAxisTitle: 'Production (kWh)',
            accent: '#FFC60B',
        }),
        [productionPoints, productionTab]
    );

    const tabButtonSx = (active, label) => {
        const gradient = label === 'Last 7 Days'
            ? theme.palette.fancyInverted.main
            : theme.palette.gradient.main;

        return {
            textTransform: 'none',
            fontWeight: 600,
            ...(active && {
                background: gradient,
                borderColor: 'transparent',
                color: 'white',
                '&:hover': {
                    background: gradient,
                    opacity: 0.92,
                },
            }),
        };
    };

    if (initialized && !auth) return <Unauthorized />;

    const consumptionStats = [
        { title: 'Avg Consumption', value: avgConsumption, icon: <ShowChartIcon /> },
        { title: 'Max Consumption', value: maxConsumption, icon: <BarChartIcon /> },
    ];

    const productionStats = [
        { title: 'Avg Production', value: avgProduction, icon: <ShowChartIcon /> },
        { title: 'Max Production', value: maxProduction, icon: <BarChartIcon /> },
    ];

    return (
        <Box sx={{ padding: 3 }}>
            <Stack spacing={3}>
                {/* Consumption — chart 80% left, stats 20% right */}
                <Stack
                    direction={{ xs: 'column', md: 'row' }}
                    spacing={3}
                    alignItems="stretch"
                >
                    <ChartPanel
                        header={(
                            <ChartHeader
                                title="Hourly Consumption"
                                periodValue={consumptionTab}
                                onPeriodChange={setConsumptionTab}
                                tabButtonSx={tabButtonSx}
                            />
                        )}
                    >
                        {loadingConsumption ? (
                            <Skeleton variant="rectangular" height={300} animation="wave" sx={{ borderRadius: 2 }} />
                        ) : consumptionError ? (
                            <Alert severity="warning" sx={{ textAlign: 'center', mt: 2 }}>
                                Failed to load consumption data. Please try again later.
                            </Alert>
                        ) : (
                            <HighchartsReact highcharts={Highcharts} options={consumptionChartOptions} />
                        )}
                    </ChartPanel>
                    <StatsSidePanel
                        loading={loadingConsumption}
                        error={consumptionError}
                        stats={consumptionStats}
                        theme={theme}
                    />
                </Stack>

                {/* Production — stats 20% left, chart 80% right */}
                <Stack
                    direction={{ xs: 'column', md: 'row' }}
                    spacing={3}
                    alignItems="stretch"
                >
                    <StatsSidePanel
                        loading={loadingProduction}
                        error={productionError}
                        stats={productionStats}
                        theme={theme}
                        invertedIcons
                    />
                    <ChartPanel
                        header={(
                            <ChartHeader
                                title="Hourly PV Production"
                                periodValue={productionTab}
                                onPeriodChange={setProductionTab}
                                tabButtonSx={tabButtonSx}
                                extras={(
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
                                )}
                            />
                        )}
                    >
                        {loadingProduction ? (
                            <Skeleton variant="rectangular" height={300} animation="wave" sx={{ borderRadius: 2 }} />
                        ) : productionError ? (
                            <Alert severity="warning" sx={{ textAlign: 'center', mt: 2 }}>
                                Failed to load production data. Please try again later.
                            </Alert>
                        ) : (
                            <HighchartsReact highcharts={Highcharts} options={productionChartOptions} />
                        )}
                    </ChartPanel>
                </Stack>
            </Stack>
        </Box>
    );
};

export default HistoricalStatistics;
