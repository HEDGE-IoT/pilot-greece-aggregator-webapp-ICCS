import React, { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
    Box, Typography, Button, Stack, Avatar,
} from '@mui/material';
import { useTheme } from '@mui/material/styles';
import { useKeycloak } from '@react-keycloak/web';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import DashboardIcon from '@mui/icons-material/Dashboard';
import SsidChartIcon from '@mui/icons-material/SsidChart';
import HistoryIcon from '@mui/icons-material/History';
import UpdateIcon from '@mui/icons-material/Update';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import { homepageItems } from '../components/Homepage/homepageItems';

/** Map each new card to the matching image from the current Homepage categories */
const HOME_IMAGES = Object.fromEntries(
    homepageItems.map((item) => [item.title, item.image])
);

const FEATURES = [
    {
        id: 'overview',
        title: 'Overview',
        description: 'High-level KPIs for demand, production and system status at a glance.',
        path: '/overview',
        icon: <DashboardIcon />,
        accent: '#36B880',
        image: HOME_IMAGES['User Management'],
    },
    {
        id: 'monitoring',
        title: 'Real-Time Monitoring',
        description: 'Live consumption and PV production with zoomable 15-minute series.',
        path: '/monitoring',
        icon: <SsidChartIcon />,
        accent: '#0A6BAC',
        image: HOME_IMAGES['Real-Time Monitoring'],
    },
    {
        id: 'historical',
        title: 'Historical Statistics',
        description: 'Hourly and daily trends for consumption and production over recent windows.',
        path: '/historical',
        icon: <HistoryIcon />,
        accent: '#FFC60B',
        image: HOME_IMAGES['Historical Statistics'],
    },
    {
        id: 'forecasts',
        title: 'Forecasts',
        description: '24-hour ahead demand and PV production forecasts with uncertainty bands.',
        path: '/forecasts',
        icon: <UpdateIcon />,
        accent: '#36B880',
        image: HOME_IMAGES['Energy Forecast'],
    },
    {
        id: 'flexibility',
        title: 'Flexibility Dashboard',
        description: 'Day-ahead optimization: market plan, dispatch and customer offers.',
        path: '/flexibility',
        icon: <AutoAwesomeIcon />,
        accent: '#161F6D',
        image: HOME_IMAGES['Energy Community Management'],
    },
];

const getInitials = (tokenParsed) => {
    if (!tokenParsed) return '?';
    const given = tokenParsed.given_name?.trim();
    const family = tokenParsed.family_name?.trim();
    if (given && family) return `${given[0]}${family[0]}`.toUpperCase();
    if (given) return given.slice(0, 2).toUpperCase();

    const name = (tokenParsed.name || tokenParsed.preferred_username || '').trim();
    if (!name) return '?';
    const parts = name.split(/[\s._-]+/).filter(Boolean);
    if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
    return name.slice(0, 2).toUpperCase();
};

const getDisplayName = (tokenParsed) => {
    if (!tokenParsed) return 'user';
    return tokenParsed.given_name
        || tokenParsed.preferred_username
        || tokenParsed.name
        || 'user';
};

const FeatureCard = ({ feature, onOpen, canNavigate }) => (
    <Box
        component="button"
        type="button"
        onClick={() => canNavigate && onOpen(feature.path)}
        sx={{
            all: 'unset',
            boxSizing: 'border-box',
            cursor: canNavigate ? 'pointer' : 'default',
            display: 'block',
            width: '100%',
            position: 'relative',
            overflow: 'hidden',
            minHeight: { xs: 220, md: 250 },
            borderRadius: '18px',
            bgcolor: '#fff',
            border: '1px solid #E5E7EB',
            boxShadow: '0 1px 2px rgba(0,0,0,0.04)',
            transition: 'transform 200ms ease, box-shadow 200ms ease, border-color 200ms ease',
            '&:hover': canNavigate ? {
                transform: 'translateY(-4px)',
                boxShadow: '0 14px 28px rgba(22, 31, 109, 0.1)',
                borderColor: 'rgba(54, 184, 128, 0.45)',
                '& .cardBgImage': {
                    transform: 'scale(1.08)',
                    filter: 'saturate(1.1)',
                },
            } : {},
            '&:focus-visible': {
                outline: '2px solid #36B880',
                outlineOffset: 2,
            },
        }}
    >
        {/* Category image from current Homepage */}
        <Box
            className="cardBgImage"
            component="img"
            src={feature.image}
            alt=""
            sx={{
                position: 'absolute',
                top: 0,
                right: 0,
                width: { xs: '55%', md: '48%' },
                height: '100%',
                objectFit: 'cover',
                objectPosition: 'center',
                transition: 'transform 280ms ease, filter 280ms ease',
                pointerEvents: 'none',
            }}
        />
        {/* Soft fade so text stays readable */}
        <Box
            sx={{
                position: 'absolute',
                inset: 0,
                background: {
                    xs: 'linear-gradient(90deg, #fff 42%, rgba(255,255,255,0.88) 58%, rgba(255,255,255,0.35) 78%, rgba(255,255,255,0.12) 100%)',
                    md: 'linear-gradient(90deg, #fff 48%, rgba(255,255,255,0.92) 62%, rgba(255,255,255,0.25) 82%, rgba(255,255,255,0.05) 100%)',
                },
                pointerEvents: 'none',
            }}
        />

        <Box
            sx={{
                position: 'relative',
                zIndex: 1,
                display: 'flex',
                flexDirection: 'column',
                height: '100%',
                maxWidth: { xs: '62%', md: '58%' },
                p: 2.75,
            }}
        >
            <Box
                sx={{
                    width: 48,
                    height: 48,
                    borderRadius: '14px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    mb: 2,
                    background: `linear-gradient(135deg, ${feature.accent}22, ${feature.accent}55)`,
                    color: feature.accent,
                    '& .MuiSvgIcon-root': { fontSize: 26 },
                }}
            >
                {feature.icon}
            </Box>
            <Typography
                variant="h5"
                sx={{
                    fontWeight: 700,
                    color: '#111827',
                    mb: 1.25,
                    lineHeight: 1.3,
                    fontSize: { xs: '1.25rem', md: '1.4rem' },
                }}
            >
                {feature.title}
            </Typography>
            <Typography
                color="text.secondary"
                sx={{
                    flex: 1,
                    lineHeight: 1.6,
                    mb: 2,
                    fontSize: { xs: '0.98rem', md: '1.05rem' },
                }}
            >
                {feature.description}
            </Typography>
            {canNavigate && (
                <Stack direction="row" alignItems="center" spacing={0.5} sx={{ color: '#36B880', fontWeight: 700 }}>
                    <Typography sx={{ fontWeight: 700, fontSize: '1rem' }}>
                        Open
                    </Typography>
                    <ArrowForwardIcon sx={{ fontSize: 20 }} />
                </Stack>
            )}
        </Box>
    </Box>
);

const HomepageModern = () => {
    const theme = useTheme();
    const navigate = useNavigate();
    const { keycloak, initialized } = useKeycloak();
    const auth = initialized && keycloak?.authenticated;

    const displayName = useMemo(() => getDisplayName(keycloak?.tokenParsed), [keycloak?.tokenParsed]);
    const initials = useMemo(() => getInitials(keycloak?.tokenParsed), [keycloak?.tokenParsed]);

    return (
        <Box
            data-testid="homepageModern"
            sx={{
                minHeight: 'calc(100vh - 120px)',
                bgcolor: '#F6F7F9',
                px: { xs: 2, md: 3 },
                py: { xs: 2, md: 3 },
            }}
        >
            {/* Hero */}
            <Box
                sx={{
                    position: 'relative',
                    overflow: 'hidden',
                    borderRadius: '24px',
                    background: theme.palette.gradient.main,
                    color: '#fff',
                    px: { xs: 3, md: 5 },
                    py: { xs: 4, md: 6 },
                    mb: 4,
                    boxShadow: '0 12px 32px rgba(54, 184, 128, 0.18)',
                }}
            >
                <Box
                    sx={{
                        position: 'absolute',
                        inset: 0,
                        background:
                            'radial-gradient(circle at 85% 20%, rgba(255,255,255,0.28), transparent 42%), radial-gradient(circle at 10% 80%, rgba(22,31,109,0.18), transparent 40%)',
                        pointerEvents: 'none',
                    }}
                />
                <Stack
                    direction={{ xs: 'column', md: 'row' }}
                    alignItems={{ xs: 'flex-start', md: 'center' }}
                    justifyContent="space-between"
                    spacing={{ xs: 3, md: 4 }}
                    sx={{ position: 'relative' }}
                >
                    <Stack spacing={2} sx={{ maxWidth: 720, flex: 1 }}>
                        <Typography
                            variant="h3"
                            sx={{
                                fontWeight: 800,
                                fontSize: { xs: '1.85rem', md: '2.6rem' },
                                lineHeight: 1.15,
                                letterSpacing: '-0.02em',
                            }}
                        >
                            Energy Aggregator Dashboard
                        </Typography>
                        <Typography
                            variant="body1"
                            sx={{
                                maxWidth: 560,
                                opacity: 0.95,
                                fontSize: { xs: '0.98rem', md: '1.1rem' },
                                lineHeight: 1.6,
                            }}
                        >
                            Monitor, forecast and optimize flexibility across the Hedge-IoT energy network -
                            from live demand to day-ahead market offers.
                        </Typography>

                        {auth && (
                            <>
                                <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} pt={0.5}>
                                    <Button
                                        variant="contained"
                                        endIcon={<ArrowForwardIcon />}
                                        onClick={() => navigate('/overview')}
                                        sx={{
                                            textTransform: 'none',
                                            fontWeight: 700,
                                            color: '#161F6D',
                                            bgcolor: '#fff',
                                            px: 2.5,
                                            borderRadius: '12px',
                                            boxShadow: 'none',
                                            '&:hover': { bgcolor: '#F8FAF9', boxShadow: 'none' },
                                        }}
                                    >
                                        Go to Overview
                                    </Button>
                                    <Button
                                        variant="outlined"
                                        onClick={() => navigate('/flexibility')}
                                        sx={{
                                            textTransform: 'none',
                                            fontWeight: 700,
                                            color: '#fff',
                                            borderColor: 'rgba(255,255,255,0.55)',
                                            px: 2.5,
                                            borderRadius: '12px',
                                            '&:hover': {
                                                borderColor: '#fff',
                                                bgcolor: 'rgba(255,255,255,0.1)',
                                            },
                                        }}
                                    >
                                        Open Flexibility Dashboard
                                    </Button>
                                </Stack>

                                <Box
                                    sx={{
                                        mt: 1,
                                        alignSelf: 'flex-start',
                                        display: 'flex',
                                        alignItems: 'center',
                                        gap: 1.5,
                                        px: 1.75,
                                        py: 1.25,
                                        borderRadius: '14px',
                                        bgcolor: 'rgba(255,255,255,0.18)',
                                        border: '1px solid rgba(255,255,255,0.35)',
                                        backdropFilter: 'blur(8px)',
                                        maxWidth: 420,
                                    }}
                                >
                                    <Avatar
                                        sx={{
                                            width: 42,
                                            height: 42,
                                            bgcolor: '#161F6D',
                                            color: '#fff',
                                            fontWeight: 700,
                                            fontSize: 14,
                                        }}
                                    >
                                        {initials}
                                    </Avatar>
                                    <Box minWidth={0}>
                                        <Typography sx={{ fontWeight: 700, fontSize: '0.95rem', lineHeight: 1.3 }}>
                                            Welcome back, {displayName}
                                        </Typography>
                                        <Typography sx={{ fontSize: '0.78rem', opacity: 0.9, lineHeight: 1.35, mt: 0.25 }}>
                                            Use the menu on the left to navigate your available tools
                                        </Typography>
                                    </Box>
                                </Box>
                            </>
                        )}
                    </Stack>

                    <Box
                        component="img"
                        src="/images/hedgeiot_logo.svg"
                        alt="HedgeIoT"
                        sx={{
                            width: { xs: 220, sm: 280, md: 340 },
                            height: 'auto',
                            flexShrink: 0,
                            alignSelf: { xs: 'center', md: 'center' },
                            filter: 'brightness(0) invert(1)',
                            opacity: 0.95,
                        }}
                    />
                </Stack>
            </Box>

            {/* Features */}
            <Box sx={{ mt: { xs: 4, md: 6 }, mb: { xs: 3.5, md: 4.5 } }}>
                <Typography
                    component="h2"
                    sx={{
                        display: 'inline-block',
                        fontWeight: 800,
                        fontSize: { xs: '1.75rem', md: '2.15rem' },
                        lineHeight: 1.2,
                        letterSpacing: '-0.02em',
                        backgroundImage: 'linear-gradient(to right, #36B880, #FFC60B)',
                        backgroundClip: 'text',
                        WebkitBackgroundClip: 'text',
                        color: 'transparent',
                        WebkitTextFillColor: 'transparent',
                    }}
                >
                    Explore the platform
                </Typography>
            </Box>

            <Box
                sx={{
                    display: 'grid',
                    gridTemplateColumns: {
                        xs: '1fr',
                        sm: 'repeat(12, 1fr)',
                    },
                    gap: { xs: 2.5, md: 3.5 },
                    rowGap: { xs: 3, md: 4 },
                }}
            >
                {FEATURES.map((feature, index) => {
                    const isLastRow = index >= FEATURES.length - 2;
                    return (
                        <Box
                            key={feature.id}
                            sx={{
                                gridColumn: {
                                    xs: 'span 1',
                                    sm: isLastRow ? 'span 6' : 'span 6',
                                    lg: isLastRow ? 'span 6' : 'span 4',
                                },
                            }}
                        >
                            <FeatureCard
                                feature={feature}
                                onOpen={navigate}
                                canNavigate={Boolean(auth)}
                            />
                        </Box>
                    );
                })}
            </Box>
        </Box>
    );
};

export default HomepageModern;
