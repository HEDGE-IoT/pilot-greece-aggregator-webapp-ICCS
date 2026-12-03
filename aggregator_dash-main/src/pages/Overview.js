import React, { useState, useEffect } from 'react';
import {
    Grid, Paper, Typography, Box, Alert, Skeleton, Chip, Divider
} from '@mui/material';
import BoltIcon from '@mui/icons-material/Bolt';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import SpeedIcon from '@mui/icons-material/Speed';
import AccessTimeIcon from '@mui/icons-material/AccessTime';
import CalendarTodayIcon from '@mui/icons-material/CalendarToday';
import InsightsIcon from '@mui/icons-material/Insights';
import WbSunnyIcon from '@mui/icons-material/WbSunny';
import NightsStayIcon from '@mui/icons-material/NightsStay';
import EuroIcon from '@mui/icons-material/Euro';
import axios from 'axios';
import { useKeycloak } from "@react-keycloak/web";
import { useTheme } from '@mui/material/styles';
import Unauthorized from "../Layout/Unauthorized";

const cardStyle = {
    padding: '24px',
    backgroundColor: '#fff',
    borderRadius: '16px',
    boxShadow: '0 1px 3px rgba(0, 0, 0, 0.1)',
    height: '100%',
};

const formatNumber = (value, digits = 2) => {
    if (value == null || Number.isNaN(Number(value))) return '—';
    return Number(value).toLocaleString(undefined, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    });
};

const Metric = ({ icon, title, value, unit, theme }) => (
    <Box
        display="flex"
        alignItems="center"
        gap={1.5}
        sx={{
            height: '100%',
            width: '100%',
            p: { xs: 1.5, sm: 2 },
            borderRadius: '12px',
            bgcolor: '#F8FAF9',
        }}
    >
        <Box
            sx={{
                width: { xs: 40, sm: 48 },
                height: { xs: 40, sm: 48 },
                borderRadius: '12px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
                background: theme.palette.gradient.main,
                color: 'white',
            }}
        >
            {icon}
        </Box>
        <Box minWidth={0}>
            <Typography variant="body2" color="text.secondary" sx={{ lineHeight: 1.3 }}>
                {title}
            </Typography>
            <Typography
                variant="h6"
                fontWeight={700}
                sx={{
                    lineHeight: 1.3,
                    mt: 0.25,
                    fontSize: { xs: '1.05rem', sm: '1.25rem' },
                    wordBreak: 'break-word',
                }}
            >
                {value}{' '}
                <Typography component="span" variant="body2" color="text.secondary" fontWeight={500}>
                    {unit}
                </Typography>
            </Typography>
        </Box>
    </Box>
);

const Overview = () => {
    const { keycloak, initialized } = useKeycloak();
    const theme = useTheme();
    const auth = initialized && keycloak.authenticated;

    const [today, setToday] = useState(null);
    const [overview, setOverview] = useState(null);
    const [error, setError] = useState(false);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        if (!auth) return;

        setLoading(true);
        Promise.all([
            axios.get('/analytics/consumption/today'),
            axios.get('/analytics/aggregator/portfolio-overview'),
        ])
            .then(([todayRes, portfolioRes]) => {
                setToday(todayRes.data);
                setOverview(portfolioRes.data);
                setError(false);
            })
            .catch((err) => {
                console.error('Error fetching overview data:', err);
                setError(true);
            })
            .finally(() => setLoading(false));
    }, [auth]);

    if (initialized && !auth) {
        return <Unauthorized />;
    }

    const summary = overview?.portfolio_summary;
    const tou = overview?.time_of_use_distribution;
    const cost = overview?.cost_estimation;
    const peak = summary?.peak_occurrence;

    return (
        <Box sx={{ px: { xs: 1.5, sm: 2, md: 3 }, py: { xs: 2, md: 3 }, width: '100%', boxSizing: 'border-box' }}>
            {error && (
                <Alert severity="warning" sx={{ mb: 3 }}>
                    Could not load overview analytics. Please try again later.
                </Alert>
            )}

            <Grid container spacing={{ xs: 2, md: 3 }}>
                {/* Live today */}
                <Grid item xs={12} md={5}>
                    <Paper
                        elevation={0}
                        sx={{
                            ...cardStyle,
                            background: theme.palette.gradient.main,
                            color: 'white',
                            display: 'flex',
                            flexDirection: 'column',
                            justifyContent: 'space-between',
                            minHeight: { xs: 280, md: 360 },
                        }}
                    >
                        {loading ? (
                            <Skeleton variant="rectangular" height={220} sx={{ borderRadius: 2 }} />
                        ) : (
                            <>
                                <Box>
                                    <Typography variant="overline" sx={{ opacity: 0.9, letterSpacing: 1.2 }}>
                                        Live · Today
                                    </Typography>
                                    <Typography variant="h5" fontWeight={700} mb={2} sx={{ fontSize: { xs: '1.25rem', sm: '1.5rem' } }}>
                                        Consumption so far
                                    </Typography>
                                    <Typography
                                        variant="h2"
                                        fontWeight={700}
                                        sx={{ lineHeight: 1.1, fontSize: { xs: '2.25rem', sm: '3rem', md: '3.5rem' } }}
                                    >
                                        {formatNumber(today?.total_consumption_kwh)}
                                        <Typography
                                            component="span"
                                            variant="h5"
                                            sx={{ ml: 1, fontWeight: 500, opacity: 0.9, fontSize: { xs: '1.1rem', sm: '1.5rem' } }}
                                        >
                                            kWh
                                        </Typography>
                                    </Typography>
                                </Box>

                                <Box display="flex" flexDirection="column" gap={1} mt={3}>
                                    <Chip
                                        icon={<CalendarTodayIcon sx={{ color: 'white !important' }} />}
                                        label={today?.date ?? '—'}
                                        sx={{ bgcolor: 'rgba(255,255,255,0.2)', color: 'white', fontWeight: 600, width: 'fit-content' }}
                                    />
                                    <Typography variant="body2" sx={{ opacity: 0.95 }}>
                                        Through {today?.through ?? '—'}
                                    </Typography>
                                    <Typography variant="body2" sx={{ opacity: 0.85 }}>
                                        {today?.timezone ?? '—'}
                                    </Typography>
                                </Box>
                            </>
                        )}
                    </Paper>
                </Grid>

                {/* Portfolio summary */}
                <Grid item xs={12} md={7}>
                    <Paper
                        elevation={0}
                        sx={{
                            ...cardStyle,
                            display: 'flex',
                            flexDirection: 'column',
                            minHeight: { xs: 280, md: 360 },
                        }}
                    >
                        {loading ? (
                            <Skeleton variant="rectangular" height={220} sx={{ borderRadius: 2 }} />
                        ) : (
                            <>
                                <Typography variant="h5" fontWeight={700} sx={{ letterSpacing: '-0.01em', fontSize: { xs: '1.25rem', sm: '1.5rem' } }}>
                                    Portfolio summary
                                </Typography>
                                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                                    Key demand metrics across the aggregator portfolio
                                </Typography>

                                <Box
                                    sx={{
                                        flex: 1,
                                        display: 'grid',
                                        gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' },
                                        gap: { xs: 1.5, sm: 2 },
                                        mt: { xs: 2, md: 2.5 },
                                        minHeight: 0,
                                    }}
                                >
                                    <Metric
                                        theme={theme}
                                        icon={<BoltIcon fontSize="small" />}
                                        title="Total consumption"
                                        value={formatNumber(summary?.total_consumption_kwh, 1)}
                                        unit="kWh"
                                    />
                                    <Metric
                                        theme={theme}
                                        icon={<TrendingUpIcon fontSize="small" />}
                                        title="Peak demand"
                                        value={formatNumber(summary?.peak_demand_kw)}
                                        unit="kW"
                                    />
                                    <Metric
                                        theme={theme}
                                        icon={<SpeedIcon fontSize="small" />}
                                        title="Average demand"
                                        value={formatNumber(summary?.average_demand_kw)}
                                        unit="kW"
                                    />
                                    <Metric
                                        theme={theme}
                                        icon={<InsightsIcon fontSize="small" />}
                                        title="Load factor"
                                        value={formatNumber(summary?.load_factor_percent)}
                                        unit="%"
                                    />
                                </Box>
                            </>
                        )}
                    </Paper>
                </Grid>

                {/* Peak occurrence */}
                <Grid item xs={12}>
                    <Paper elevation={0} style={cardStyle}>
                        {loading ? (
                            <Skeleton variant="rectangular" height={72} sx={{ borderRadius: 2 }} />
                        ) : (
                            <Box
                                display="flex"
                                flexWrap="wrap"
                                alignItems="center"
                                justifyContent="space-between"
                                gap={2}
                            >
                                <Box display="flex" alignItems="center" gap={2}>
                                    <Box
                                        sx={{
                                            width: 48,
                                            height: 48,
                                            borderRadius: '14px',
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'center',
                                            background: theme.palette.fancyInverted.main,
                                            color: 'white',
                                        }}
                                    >
                                        <AccessTimeIcon />
                                    </Box>
                                    <Box>
                                        <Typography variant="h6" fontWeight={700}>
                                            Peak occurrence
                                        </Typography>
                                        <Typography variant="body2" color="text.secondary">
                                            Highest recorded portfolio demand
                                        </Typography>
                                    </Box>
                                </Box>

                                <Box display="flex" flexWrap="wrap" gap={1.5}>
                                    <Chip label={peak?.timestamp ?? '—'} sx={{ fontWeight: 600, bgcolor: '#F3F4F6' }} />
                                    <Chip
                                        label={peak?.day_of_week ?? '—'}
                                        color="primary"
                                        variant="outlined"
                                        sx={{ fontWeight: 600 }}
                                    />
                                    <Chip
                                        label={peak?.hour != null ? `${String(peak.hour).padStart(2, '0')}:00` : '—'}
                                        sx={{
                                            fontWeight: 600,
                                            background: theme.palette.gradient.main,
                                            color: 'white',
                                        }}
                                    />
                                </Box>
                            </Box>
                        )}
                    </Paper>
                </Grid>

                {/* Time of use */}
                <Grid item xs={12} md={6}>
                    <Paper elevation={0} style={cardStyle}>
                        {loading ? (
                            <Skeleton variant="rectangular" height={200} sx={{ borderRadius: 2 }} />
                        ) : (
                            <>
                                <Typography variant="overline" color="text.secondary" letterSpacing={1.2}>
                                    Time of use
                                </Typography>
                                <Typography variant="h5" fontWeight={700} mb={3}>
                                    Distribution
                                </Typography>

                                <Box display="flex" alignItems="center" gap={2} mb={2.5}>
                                    <Box
                                        sx={{
                                            width: 40,
                                            height: 40,
                                            borderRadius: '12px',
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'center',
                                            bgcolor: '#FFF4D6',
                                            color: '#C79100',
                                        }}
                                    >
                                        <WbSunnyIcon />
                                    </Box>
                                    <Box flex={1}>
                                        <Typography variant="body2" color="text.secondary">
                                            Peak hours
                                        </Typography>
                                        <Typography variant="h6" fontWeight={700}>
                                            {formatNumber(tou?.peak_hours_kwh, 1)} kWh
                                        </Typography>
                                    </Box>
                                    <Chip
                                        label={`${formatNumber(tou?.peak_hours_percent)}%`}
                                        sx={{
                                            fontWeight: 700,
                                            background: theme.palette.gradient.main,
                                            color: 'white',
                                        }}
                                    />
                                </Box>

                                <Divider sx={{ my: 2 }} />

                                <Box display="flex" alignItems="center" gap={2}>
                                    <Box
                                        sx={{
                                            width: 40,
                                            height: 40,
                                            borderRadius: '12px',
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'center',
                                            bgcolor: '#E8F7F0',
                                            color: theme.palette.primary.main,
                                        }}
                                    >
                                        <NightsStayIcon />
                                    </Box>
                                    <Box flex={1}>
                                        <Typography variant="body2" color="text.secondary">
                                            Off-peak
                                        </Typography>
                                        <Typography variant="h6" fontWeight={700}>
                                            {formatNumber(tou?.off_peak_kwh, 1)} kWh
                                        </Typography>
                                    </Box>
                                </Box>
                            </>
                        )}
                    </Paper>
                </Grid>

                {/* Cost estimation */}
                <Grid item xs={12} md={6}>
                    <Paper elevation={0} style={cardStyle}>
                        {loading ? (
                            <Skeleton variant="rectangular" height={200} sx={{ borderRadius: 2 }} />
                        ) : (
                            <>
                                <Box display="flex" alignItems="center" gap={1} mb={0.5}>
                                    <EuroIcon sx={{ color: theme.palette.primary.main }} />
                                    <Typography variant="overline" color="text.secondary" letterSpacing={1.2}>
                                        Cost estimation
                                    </Typography>
                                </Box>
                                <Typography variant="h5" fontWeight={700} mb={3}>
                                    Monthly charges
                                </Typography>

                                <Box
                                    sx={{
                                        p: 2,
                                        borderRadius: 2,
                                        background: 'linear-gradient(135deg, #F6F7F9 0%, #EEF8F3 100%)',
                                        mb: 2.5,
                                    }}
                                >
                                    <Typography variant="body2" color="text.secondary">
                                        Total monthly cost
                                    </Typography>
                                    <Typography variant="h4" fontWeight={700} color="primary.main">
                                        €{formatNumber(cost?.total_monthly_cost_eur)}
                                    </Typography>
                                </Box>

                                <Grid container spacing={2}>
                                    <Grid item xs={6}>
                                        <Typography variant="body2" color="text.secondary">
                                            Demand charge
                                        </Typography>
                                        <Typography variant="subtitle1" fontWeight={700}>
                                            €{formatNumber(cost?.demand_charge_eur)}
                                        </Typography>
                                    </Grid>
                                    <Grid item xs={6}>
                                        <Typography variant="body2" color="text.secondary">
                                            Energy charge
                                        </Typography>
                                        <Typography variant="subtitle1" fontWeight={700}>
                                            €{formatNumber(cost?.energy_charge_eur)}
                                        </Typography>
                                    </Grid>
                                    <Grid item xs={12}>
                                        <Typography variant="body2" color="text.secondary">
                                            Average rate
                                        </Typography>
                                        <Typography variant="subtitle1" fontWeight={700}>
                                            €{formatNumber(cost?.average_rate_per_kwh_eur, 4)} / kWh
                                        </Typography>
                                    </Grid>
                                </Grid>
                            </>
                        )}
                    </Paper>
                </Grid>
            </Grid>
        </Box>
    );
};

export default Overview;
