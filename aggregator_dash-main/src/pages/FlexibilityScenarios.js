import React, { useState, useEffect, useMemo } from 'react';
import {
    Box, Typography, Paper, Grid, Container, Button, CircularProgress,
    Snackbar, Alert, Chip, Divider
} from '@mui/material';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import moment from 'moment';
import HighchartsExporting from 'highcharts/modules/exporting';
import HighchartsExportData from 'highcharts/modules/export-data';
import HighchartsMore from 'highcharts/highcharts-more';
import InfoIcon from '@mui/icons-material/Info';
import { useKeycloak } from "@react-keycloak/web";
import Unauthorized from "../Layout/Unauthorized";

// Init highcharts modules
HighchartsExporting(Highcharts);
HighchartsExportData(Highcharts);
HighchartsMore(Highcharts);

const generateActualData = (baseValue) => {
    const currentTime = moment();
    const startTime = moment().subtract(1, 'hours');
    const data = [];
    const categories = [];

    while (startTime.isBefore(currentTime) || startTime.isSame(currentTime, 'minute')) {
        categories.push(startTime.format('HH:mm'));
        data.push(Math.max(0, baseValue + Math.random() * 10 - 5));
        startTime.add(5, 'minutes');
    }

    return { data, categories };
};

const generateForecastData = (lastActualValue) => {
    const forecast = [], forecastPlusError = [], forecastMinusError = [], forecastRange = [], forecastCategories = [];
    const currentTime = moment();
    const forecastEndTime = moment().add(3, 'hours');
    let errorMargin = 5;

    while (currentTime.isBefore(forecastEndTime)) {
        const baseValue = Math.max(0, lastActualValue + (Math.random() * 10 - 5));
        forecast.push(baseValue);
        forecastPlusError.push(baseValue + errorMargin);
        forecastMinusError.push(Math.max(0, baseValue - errorMargin));
        forecastRange.push([currentTime.valueOf(), Math.max(0, baseValue - errorMargin), baseValue + errorMargin]);
        forecastCategories.push(currentTime.format('HH:mm'));
        currentTime.add(5, 'minutes');
        errorMargin += 0.5;
    }

    return { forecast, forecastPlusError, forecastMinusError, forecastRange, forecastCategories };
};

const createChartOptions = (title, actual, forecast, actualCategories, currentTime) => ({
    chart: { type: 'line', height: 400, zooming: { type: 'x' } },
    time: { useUTC: false },
    title: {
        text: '',
        align: 'left',
        style: { fontSize: '16px', fontWeight: 'bold', color: '#4B5563' },
    },
    credits: { enabled: false },
    exporting: {
        enabled: true,
        buttons: {
            contextButton: {
                menuItems: [
                    'viewFullscreen', 'downloadPNG', 'downloadJPEG', 'downloadPDF',
                    'downloadSVG', 'separator', 'downloadCSV', 'downloadXLS',
                ],
            },
        },
    },
    xAxis: {
        type: 'datetime',
        plotLines: [
            {
                color: '#36B880',
                width: 2,
                value: currentTime || moment().valueOf(),
                zIndex: 2,
                dashStyle: 'Dash',
                label: {
                    text: 'Current time',
                    y: 20,
                    style: { color: '#333' },
                },
            },
            {
                color: '#FFC60B',
                width: 2,
                value: moment().add(1, 'hour').valueOf(),
                zIndex: 2,
                dashStyle: 'Dash',
                label: {
                    text: 'Flexibility Event',
                    y: 20,
                    style: { color: '#333' },
                },
            }
        ],
    },
    yAxis: {
        title: { text: '' },
        gridLineColor: '#E5E7EB',
    },
    tooltip: { valueSuffix: ' kWh' },
    plotOptions: {
        line: { marker: { enabled: false } },
        series: { states: { hover: { lineWidth: 2 } } },
    },
    series: [
        {
            name: 'Forecast Error Range',
            data: forecast.forecastRange || [],
            type: 'arearange',
            color: 'rgba(255, 198, 11, 0.45)',
            fillOpacity: 0.6,
            zIndex: 0,
            marker: { enabled: false },
            showInLegend: false,
        },
        {
            name: 'Actual',
            data: actual?.map((val, i) => [
                moment().subtract(1, 'hours').add(i * 5, 'minutes').valueOf(),
                val,
            ]) || [],
            type: 'area',
            color: '#36B880',
            fillColor: {
                linearGradient: { x1: 0, y1: 0, x2: 0, y2: 1 },
                stops: [
                    [0, 'rgba(54, 184, 128, 0.45)'],
                    [1, 'rgba(54, 184, 128, 0.05)'],
                ],
            },
            fillOpacity: 0.5,
            marker: { enabled: false },
        },
        {
            name: 'Forecast + Error',
            data: forecast.forecastPlusError?.map((v, i) => [moment().add(i * 5, 'minutes').valueOf(), v]) || [],
            type: 'line',
            color: '#E8A317',
            lineWidth: 1,
            dashStyle: 'ShortDash',
            marker: { enabled: false },
            showInLegend: false,
        },
        {
            name: 'Forecast',
            data: forecast.forecast?.map((v, i) => [moment().add(i * 5, 'minutes').valueOf(), v]) || [],
            type: 'line',
            color: '#FFC60B',
            lineWidth: 2,
            marker: { enabled: false },
        },
        {
            name: 'Forecast - Error',
            data: forecast.forecastMinusError?.map((v, i) => [moment().add(i * 5, 'minutes').valueOf(), v]) || [],
            type: 'line',
            color: '#E8A317',
            lineWidth: 1,
            dashStyle: 'ShortDash',
            marker: { enabled: false },
            showInLegend: false,
        },
    ],
    legend: { enabled: true },
});

const FlexibilityScenarios = () => {
    const { keycloak, initialized } = useKeycloak();
    const auth = initialized && keycloak.authenticated;

    // Chart data state
    const [consumptionData, setConsumptionData] = useState([]);
    const [categories, setCategories] = useState([]);
    const [consumptionForecast, setConsumptionForecast] = useState({});
    const [currentTime, setCurrentTime] = useState(moment().valueOf());

    // Flexibility scenario state
    const [isRunningScenario, setIsRunningScenario] = useState(false);
    const [users, setUsers] = useState([]);
    const [scenarioCompleted, setScenarioCompleted] = useState(false);
    const [notifyingUser, setNotifyingUser] = useState(null);
    const [snackbarOpen, setSnackbarOpen] = useState(false);
    const [snackbarMessage, setSnackbarMessage] = useState('');

    // Time navigation state
    const [currentTimeSpan, setCurrentTimeSpan] = useState(0); // 0 = current 15-min span

    // Initialize chart data - only once when component mounts
    useEffect(() => {
        if (!auth) return;

        // Generate stable chart data that won't change
        const consumptionActual = generateActualData(50);
        setConsumptionData(consumptionActual.data);
        setCategories(consumptionActual.categories);
        setConsumptionForecast(generateForecastData(consumptionActual.data.at(-1)));
        setCurrentTime(moment().valueOf());
    }, [auth]); // Only depend on auth, not on other state changes

    // Generate users for flexibility scenario
    const generateUsers = () => {
        const userList = [];
        for (let i = 1; i <= 55; i++) {
            const userNumber = i.toString().padStart(2, '0');
            const username = `hedge-iot-${userNumber}`;

            // Randomly determine if user should be notified (about 30% chance)
            const shouldNotify = Math.random() < 0.3;

            // Only generate flexibility data for users that should be notified
            const flexibilityData = shouldNotify ? {
                estimatedFlexibility: Math.round((Math.random() * 50 + 10) * 100) / 100, // 10-60 kWh
                incentive: Math.round((Math.random() * (0.18 - 0.06) + 0.06) * 100) / 100 // Random between 0.06 and 0.18
            } : null;

            userList.push({
                id: i,
                username,
                flexibilityData,
                shouldNotify,
                notified: false
            });
        }
        return userList;
    };

    // Time navigation functions
    const getCurrentTimeSpanLabel = () => {
        const now = moment();
        const flexibilityEventTime = moment().add(1, 'hour');

        // Round flexibility event time to the next solid 15-minute interval
        const minutes = flexibilityEventTime.minutes();
        const roundedMinutes = Math.ceil(minutes / 15) * 15;
        const solidFlexibilityTime = flexibilityEventTime.clone().startOf('hour').add(roundedMinutes, 'minutes');

        // Calculate the start time for the current span
        const startTime = solidFlexibilityTime.clone().add(currentTimeSpan * 15, 'minutes');
        const endTime = startTime.clone().add(15, 'minutes');

        return `${startTime.format('HH:mm')}-${endTime.format('HH:mm')}`;
    };

    const handleTimeSpanChange = (direction) => {
        const newSpan = currentTimeSpan + direction;
        if (newSpan >= 0 && newSpan <= 2) { // Only allow current (0) and 2 future spans
            setCurrentTimeSpan(newSpan);
            // Regenerate users for new time span
            if (scenarioCompleted) {
                const newUsers = generateUsers();
                setUsers(newUsers);
            }
        }
    };

    // Run flexibility scenario
    const handleRunScenario = async () => {
        setIsRunningScenario(true);

        // Simulate API call delay
        await new Promise(resolve => setTimeout(resolve, Math.random() * 5000 + 5000)); // 5-10 seconds

        const generatedUsers = generateUsers();
        setUsers(generatedUsers);
        setScenarioCompleted(true);
        setIsRunningScenario(false);
    };

    // Notify individual user
    const handleNotifyUser = async (userId) => {
        setNotifyingUser(userId);

        // Simulate API call delay
        await new Promise(resolve => setTimeout(resolve, 1000));

        setUsers(prevUsers =>
            prevUsers.map(user =>
                user.id === userId ? { ...user, notified: true } : user
            )
        );

        setSnackbarMessage('User notified successfully');
        setSnackbarOpen(true);
        setNotifyingUser(null);
    };

    // Notify all users
    const handleNotifyAll = async () => {
        setIsRunningScenario(true);

        // Simulate API call delay
        await new Promise(resolve => setTimeout(resolve, 2000));

        // Only notify users that should be notified
        setUsers(prevUsers =>
            prevUsers.map(user =>
                user.shouldNotify ? { ...user, notified: true } : user
            )
        );

        setSnackbarMessage('All users notified successfully');
        setSnackbarOpen(true);
        setIsRunningScenario(false);
    };

    // Memoize chart options to prevent unnecessary re-renders
    const consumptionOptions = useMemo(() => createChartOptions(
        "Electricity Consumption Forecast",
        consumptionData,
        consumptionForecast,
        categories,
        currentTime
    ), [consumptionData, consumptionForecast, categories, currentTime]);

    // Calculate summary statistics
    const calculateSummaryStats = () => {
        const notifiedUsers = users.filter(user => user.shouldNotify);
        const totalFlexibility = notifiedUsers.reduce((sum, user) =>
            sum + (user.flexibilityData?.estimatedFlexibility || 0), 0
        );
        const totalGain = notifiedUsers.reduce((sum, user) => {
            if (!user.flexibilityData) return sum;
            return sum + (user.flexibilityData.estimatedFlexibility * user.flexibilityData.incentive);
        }, 0);

        return {
            totalFlexibility: Math.round(totalFlexibility * 100) / 100,
            totalGain: Math.round(totalGain * 100) / 100
        };
    };

    const summaryStats = calculateSummaryStats();

    if (initialized && !auth) return <Unauthorized />;

    const boxStyle = {
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        padding: '20px',
        backgroundColor: '#fff',
        borderRadius: '16px',
        width: '100%',
        boxShadow: '0 1px 3px rgba(0, 0, 0, 0.1)',
    };

    return (
        <Box sx={{ padding: 3 }}>
            <Container maxWidth="xl" sx={{ padding: 3 }}>
                {/* Electricity Consumption Forecast Chart */}
                <Grid container spacing={3}>
                    <Grid item xs={12}>
                        <Paper style={boxStyle}>
                            <Typography variant="h6" sx={{ fontWeight: 'bold', textAlign: 'center' }}>
                                Potential Aggregated Flexibility
                            </Typography>
                            <Typography
                                variant="body2"
                                sx={{
                                    textAlign: 'center',
                                    mb: 1,
                                    color: '#6B7280',
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'center',
                                }}
                            >
                                <InfoIcon sx={{ fontSize: 16, mr: 1, color: '#36B880' }} />
                                This chart depicts the predicted potential flexibility by the Aggregator members
                            </Typography>
                            <HighchartsReact highcharts={Highcharts} options={consumptionOptions} />
                        </Paper>
                    </Grid>
                </Grid>

                {/* Flexibility Scenario Section */}
                <Grid container spacing={3} sx={{ mt: 2 }}>
                    <Grid item xs={12}>
                        <Paper style={boxStyle}>
                            {/* Run Scenario Button */}
                            <Box sx={{ display: 'flex', justifyContent: 'center', mb: 3 }}>
                                <Button
                                    variant="contained"
                                    size="large"
                                    onClick={handleRunScenario}
                                    disabled={isRunningScenario}
                                    sx={{
                                        background: (theme) => theme.palette.gradient.main,
                                        border: 'none',
                                        color: 'white',
                                        '&:hover': {
                                            background: (theme) => theme.palette.gradient.main,
                                            opacity: 0.92,
                                        },
                                        minWidth: 200,
                                        height: 50,
                                        fontSize: '16px',
                                        fontWeight: 700,
                                        textTransform: 'none',
                                    }}
                                >
                                    {isRunningScenario ? (
                                        <>
                                            <CircularProgress size={20} sx={{ mr: 1, color: 'white' }} />
                                            Running Scenario...
                                        </>
                                    ) : (
                                        'Run Flexibility Scenario'
                                    )}
                                </Button>
                            </Box>

                            {/* Time Navigation - Only show when scenario runs */}
                            {scenarioCompleted && (
                                <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 3 }}>
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                                        <Button
                                            variant="outlined"
                                            size="small"
                                            onClick={() => handleTimeSpanChange(-1)}
                                            disabled={currentTimeSpan <= 0}
                                            sx={{ minWidth: 40 }}
                                        >
                                            ←
                                        </Button>
                                        <Typography variant="body2" sx={{ minWidth: 80, textAlign: 'center' }}>
                                            {getCurrentTimeSpanLabel()}
                                        </Typography>
                                        <Button
                                            variant="outlined"
                                            size="small"
                                            onClick={() => handleTimeSpanChange(1)}
                                            disabled={currentTimeSpan >= 2}
                                            sx={{ minWidth: 40 }}
                                        >
                                            →
                                        </Button>
                                    </Box>
                                </Box>
                            )}

                            {/* Summary Statistics */}
                            {(isRunningScenario || scenarioCompleted) && (
                                <Grid container spacing={3} sx={{ mb: 4 }}>
                                    <Grid item xs={12} sm={6}>
                                        {/* Total Estimated Flexibility Box */}
                                        <Box
                                            sx={{
                                                backgroundColor: '#36B880',
                                                borderRadius: '16px',
                                                padding: '32px 24px',
                                                textAlign: 'center',
                                                boxShadow: '0 6px 20px rgba(54, 184, 128, 0.25)',
                                                height: '160px',
                                                display: 'flex',
                                                flexDirection: 'column',
                                                alignItems: 'center',
                                                justifyContent: 'center',
                                                transition: 'transform 0.2s ease-in-out',
                                                '&:hover': {
                                                    transform: 'translateY(-2px)',
                                                    boxShadow: '0 8px 25px rgba(54, 184, 128, 0.35)'
                                                }
                                            }}
                                        >
                                            {isRunningScenario ? (
                                                <>
                                                    <CircularProgress size={40} sx={{ color: 'white', mb: 2 }} />
                                                    <Typography
                                                        variant="h6"
                                                        sx={{
                                                            color: 'rgba(255, 255, 255, 0.9)',
                                                            fontSize: '1.1rem',
                                                            fontWeight: '500'
                                                        }}
                                                    >
                                                        Loading Flexibility Data...
                                                    </Typography>
                                                </>
                                            ) : (
                                                <>
                                                    <Typography
                                                        variant="h2"
                                                        sx={{
                                                            color: 'white',
                                                            fontWeight: 'bold',
                                                            fontSize: '3rem',
                                                            lineHeight: 1,
                                                            mb: 2
                                                        }}
                                                    >
                                                        {summaryStats.totalFlexibility} kWh
                                                    </Typography>
                                                    <Typography
                                                        variant="h6"
                                                        sx={{
                                                            color: 'rgba(255, 255, 255, 0.9)',
                                                            fontSize: '1.1rem',
                                                            fontWeight: '500'
                                                        }}
                                                    >
                                                        Total Estimated Flexibility
                                                    </Typography>
                                                </>
                                            )}
                                        </Box>
                                    </Grid>
                                    <Grid item xs={12} sm={6}>
                                        {/* Total Estimated Gain Box */}
                                        <Box
                                            sx={{
                                                backgroundColor: '#FFC60B',
                                                borderRadius: '16px',
                                                padding: '32px 24px',
                                                textAlign: 'center',
                                                boxShadow: '0 6px 20px rgba(255, 198, 11, 0.3)',
                                                height: '160px',
                                                display: 'flex',
                                                flexDirection: 'column',
                                                alignItems: 'center',
                                                justifyContent: 'center',
                                                transition: 'transform 0.2s ease-in-out',
                                                '&:hover': {
                                                    transform: 'translateY(-2px)',
                                                    boxShadow: '0 8px 25px rgba(255, 198, 11, 0.4)'
                                                }
                                            }}
                                        >
                                            {isRunningScenario ? (
                                                <>
                                                    <CircularProgress size={40} sx={{ color: '#9A7600', mb: 2 }} />
                                                    <Typography
                                                        variant="h6"
                                                        sx={{
                                                            color: '#9A7600',
                                                            fontSize: '1.1rem',
                                                            fontWeight: '500'
                                                        }}
                                                    >
                                                        Loading Gain Data...
                                                    </Typography>
                                                </>
                                            ) : (
                                                <>
                                                    <Typography
                                                        variant="h2"
                                                        sx={{
                                                            color: '#1F2937',
                                                            fontWeight: 'bold',
                                                            fontSize: '3rem',
                                                            lineHeight: 1,
                                                            mb: 2
                                                        }}
                                                    >
                                                        {summaryStats.totalGain} €
                                                    </Typography>
                                                    <Typography
                                                        variant="h6"
                                                        sx={{
                                                            color: '#6B7280',
                                                            fontSize: '1.1rem',
                                                            fontWeight: '500'
                                                        }}
                                                    >
                                                        Total Estimated Gain
                                                    </Typography>
                                                </>
                                            )}
                                        </Box>
                                    </Grid>
                                </Grid>
                            )}

                            {/* Users Grid */}
                            {scenarioCompleted && (
                                <>
                                    <Box sx={{ display: 'flex', justifyContent: 'center', mb: 3 }}>
                                        <Button
                                            variant="outlined"
                                            size="large"
                                            onClick={handleNotifyAll}
                                            disabled={isRunningScenario}
                                            sx={{
                                                borderColor: '#36B880',
                                                color: '#36B880',
                                                '&:hover': {
                                                    borderColor: '#2a9466',
                                                    backgroundColor: 'rgba(54, 184, 128, 0.08)'
                                                },
                                                minWidth: 150,
                                                height: 40
                                            }}
                                        >
                                            {isRunningScenario ? (
                                                <>
                                                    <CircularProgress size={16} sx={{ mr: 1 }} />
                                                    Notifying...
                                                </>
                                            ) : (
                                                'NOTIFY ALL'
                                            )}
                                        </Button>
                                    </Box>

                                    <Grid container spacing={2}>
                                        {users.map((user) => (
                                            <Grid item xs={12} sm={6} md={4} lg={3} xl={2} key={user.id}>
                                                <Button
                                                    variant={user.shouldNotify ? "contained" : "outlined"}
                                                    onClick={() => user.shouldNotify && handleNotifyUser(user.id)}
                                                    disabled={notifyingUser === user.id || user.notified || !user.shouldNotify}
                                                    sx={{
                                                        width: '100%',
                                                        height: 'auto',
                                                        minHeight: 80,
                                                        flexDirection: 'column',
                                                        alignItems: 'flex-start',
                                                        textAlign: 'left',
                                                        p: 2,
                                                        backgroundColor: user.shouldNotify
                                                            ? '#FFC60B'
                                                            : user.notified
                                                                ? 'rgba(54, 184, 128, 0.12)'
                                                                : !user.shouldNotify
                                                                    ? '#F5F5F5'
                                                                    : 'transparent',
                                                        borderColor: user.shouldNotify
                                                            ? '#FFC60B'
                                                            : user.notified
                                                                ? '#36B880'
                                                                : !user.shouldNotify
                                                                    ? '#E0E0E0'
                                                                    : '#36B880',
                                                        color: user.shouldNotify
                                                            ? '#1F2937'
                                                            : user.notified
                                                                ? '#2a9466'
                                                                : !user.shouldNotify
                                                                    ? '#9E9E9E'
                                                                    : '#36B880',
                                                        cursor: user.shouldNotify ? 'pointer' : 'not-allowed',
                                                        '&:hover': {
                                                            backgroundColor: user.shouldNotify
                                                                ? '#E0A800'
                                                                : user.notified
                                                                    ? 'rgba(54, 184, 128, 0.12)'
                                                                    : !user.shouldNotify
                                                                        ? '#F5F5F5'
                                                                        : 'rgba(54, 184, 128, 0.08)',
                                                        },
                                                        position: 'relative'
                                                    }}
                                                >
                                                    {notifyingUser === user.id && (
                                                        <CircularProgress
                                                            size={16}
                                                            sx={{
                                                                position: 'absolute',
                                                                top: 8,
                                                                right: 8,
                                                                color: user.shouldNotify ? '#1F2937' : '#36B880'
                                                            }}
                                                        />
                                                    )}

                                                    <Typography variant="subtitle2" sx={{ fontWeight: 'bold', mb: 1 }}>
                                                        {user.username}
                                                    </Typography>

                                                    <Divider sx={{ width: '100%', my: 1 }} />

                                                    {user.flexibilityData && (
                                                        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                                                            <Typography variant="caption" sx={{ fontSize: '11px' }}>
                                                                Estimated Flexibility: {user.flexibilityData.estimatedFlexibility} kWh
                                                            </Typography>
                                                            <Typography variant="caption" sx={{ fontSize: '11px' }}>
                                                                Incentive: {user.flexibilityData.incentive} €/kWh
                                                            </Typography>
                                                        </Box>
                                                    )}

                                                    {user.shouldNotify && (
                                                        <Chip
                                                            label="NOTIFY"
                                                            size="small"
                                                            sx={{
                                                                position: 'absolute',
                                                                top: 4,
                                                                right: 4,
                                                                backgroundColor: 'rgba(255, 255, 255, 0.95)',
                                                                color: '#9A7600',
                                                                fontSize: '10px',
                                                                height: 20
                                                            }}
                                                        />
                                                    )}

                                                    {user.notified && (
                                                        <Chip
                                                            label="NOTIFIED"
                                                            size="small"
                                                            sx={{
                                                                position: 'absolute',
                                                                top: 4,
                                                                right: 4,
                                                                backgroundColor: '#36B880',
                                                                color: 'white',
                                                                fontSize: '10px',
                                                                height: 20
                                                            }}
                                                        />
                                                    )}

                                                    {/* {!user.shouldNotify && !user.notified && (
                                                        <Chip
                                                            label="NOT AVAILABLE"
                                                            size="small"
                                                            sx={{
                                                                position: 'absolute',
                                                                top: 4,
                                                                right: 4,
                                                                backgroundColor: '#9E9E9E',
                                                                color: 'white',
                                                                fontSize: '10px',
                                                                height: 20
                                                            }}
                                                        />
                                                    )} */}
                                                </Button>
                                            </Grid>
                                        ))}
                                    </Grid>
                                </>
                            )}
                        </Paper>
                    </Grid>
                </Grid>
            </Container>

            {/* Snackbar for notifications */}
            <Snackbar
                open={snackbarOpen}
                autoHideDuration={4000}
                onClose={() => setSnackbarOpen(false)}
                anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
            >
                <Alert
                    onClose={() => setSnackbarOpen(false)}
                    severity="success"
                    sx={{ width: '100%' }}
                >
                    {snackbarMessage}
                </Alert>
            </Snackbar>
        </Box>
    );
};

export default FlexibilityScenarios;
