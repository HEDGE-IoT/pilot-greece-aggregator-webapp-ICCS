import React, { useEffect, useMemo, useState } from 'react';
import {
    Box, Typography, Alert, Skeleton, Table, TableBody, TableCell, TableHead, TableRow, Stack,
} from '@mui/material';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import { PageHeader, Panel, InsightCard, StatusPill, Sparkline } from './ui';
import { getForecastData } from './api';
import { normalizeForecastData } from './normalize';
import { formatKwh, formatEuroPerKwh, formatTemp } from './constants';

const ForecastDataTab = ({ runId }) => {
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);
    const [data, setData] = useState(null);

    useEffect(() => {
        if (!runId) {
            setData(null);
            return;
        }
        setLoading(true);
        setError(null);
        getForecastData(runId)
            .then((res) => setData(normalizeForecastData(res.data)))
            .catch((err) => {
                if (err?.response?.status === 404) {
                    setError('This run is no longer available. Execute a new optimization.');
                    return;
                }
                setError(err?.response?.data?.detail || 'Failed to load forecast data.');
            })
            .finally(() => setLoading(false));
    }, [runId]);

    const loadChart = useMemo(() => {
        if (!data?.intervals?.length) return null;
        return {
            chart: { type: 'column', height: 220, backgroundColor: 'transparent', marginBottom: 20 },
            title: { text: null },
            credits: { enabled: false },
            legend: { enabled: false },
            xAxis: {
                categories: data.intervals.map((i) => i.time),
                tickInterval: 12,
                labels: { style: { color: '#6B7280', fontSize: '10px' } },
                lineColor: '#E5E7EB',
            },
            yAxis: {
                title: { text: null },
                gridLineColor: '#F3F4F6',
            },
            tooltip: {
                pointFormat: '<b>{point.y:.3f} kWh</b>',
            },
            plotOptions: {
                column: { borderWidth: 0, pointPadding: 0.05, groupPadding: 0.05, color: '#2DD4BF' },
            },
            series: [{ name: 'Load', data: data.intervals.map((i) => i.load) }],
        };
    }, [data]);

    const mcpChart = useMemo(() => {
        if (!data?.intervals?.length) return null;
        return {
            chart: { type: 'column', height: 200, backgroundColor: 'transparent' },
            title: { text: null },
            credits: { enabled: false },
            legend: { enabled: false },
            xAxis: {
                categories: data.intervals.map((i) => i.time),
                tickInterval: 12,
                labels: { style: { color: '#6B7280', fontSize: '10px' } },
                lineColor: '#E5E7EB',
            },
            yAxis: {
                title: { text: null },
                gridLineColor: '#F3F4F6',
            },
            tooltip: {
                pointFormat: '<b>{point.y:.3f} €/kWh</b>',
            },
            plotOptions: {
                column: { borderWidth: 0, pointPadding: 0.05, groupPadding: 0.05, color: '#E8A317' },
            },
            series: [{ name: 'MCP', data: data.intervals.map((i) => i.mcp) }],
        };
    }, [data]);

    const quality = useMemo(() => {
        if (!data?.intervals?.length) {
            return { mcpFlat: false, tempFlat: false };
        }
        return {
            mcpFlat: data.intervals.every((i) => Math.abs(i.mcp - 0.12) < 0.0005),
            tempFlat: data.intervals.every((i) => Math.abs(i.temperature - 20) < 0.05),
        };
    }, [data]);

    if (!runId) {
        return (
            <Box>
                <PageHeader
                    title="Forecast data"
                    subtitle="Inputs used by the run: predicted load per device, MCP price and temperature across 96 fifteen-minute intervals."
                />
                <Alert severity="info">Execute an optimization run first (Plan & market offers tab).</Alert>
            </Box>
        );
    }

    return (
        <Box>
            <PageHeader
                title="Forecast data"
                subtitle="Inputs used by the run: predicted load per device, MCP price and temperature across 96 fifteen-minute intervals."
            />

            {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}

            {loading ? (
                <Skeleton height={160} sx={{ mb: 2 }} />
            ) : data && (
                <Box display="grid" gridTemplateColumns={{ xs: '1fr', md: '1fr 1fr 1fr' }} gap={2} mb={3}>
                    <InsightCard
                        tone={data.summary.devicesZero > 0 ? 'warn' : 'ok'}
                        title="Device loads"
                        body={`${data.summary.devicesWithForecast} of ${data.summary.deviceCount} with forecast${data.summary.devicesZero ? ` · ${data.summary.devicesZero} with zero values` : ''}`}
                        hint="Zero load usually means the device forecast failed. Without load, energy cannot be shifted."
                    />
                    <InsightCard
                        tone={quality.mcpFlat ? 'warn' : 'ok'}
                        title="MCP prices"
                        body={quality.mcpFlat
                            ? 'Prices look missing (flat 0.12 €/kWh all day)'
                            : `96 values from ${data.summary.mcpSource} · ${formatEuroPerKwh(data.summary.mcpMin)} – ${formatEuroPerKwh(data.summary.mcpMax)}`}
                        hint="A flat 0.12 €/kWh all day would mean prices were not found."
                    />
                    <InsightCard
                        tone={quality.tempFlat ? 'warn' : 'ok'}
                        title="Temperature"
                        body={quality.tempFlat
                            ? 'Weather forecast looks missing (flat 20 °C)'
                            : `${data.summary.weatherSource} · ${formatTemp(data.summary.tempMin)} – ${formatTemp(data.summary.tempMax)}`}
                        hint="A flat 20 °C would mean the weather forecast failed."
                    />
                </Box>
            )}

            <Panel sx={{ mb: 3 }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" mb={1}>
                    <Typography variant="subtitle1" fontWeight={700}>
                        Total predicted load
                    </Typography>
                    <Typography variant="body2" fontWeight={700} color="text.secondary">
                        Day total {formatKwh(data?.summary?.dayTotal, 1)}
                    </Typography>
                </Stack>
                {loading ? <Skeleton height={220} /> : loadChart && (
                    <HighchartsReact highcharts={Highcharts} options={loadChart} />
                )}

                <Typography variant="subtitle1" fontWeight={700} mt={2} mb={1}>
                    MCP price (€/kWh)
                </Typography>
                {loading ? <Skeleton height={200} /> : mcpChart && (
                    <HighchartsReact highcharts={Highcharts} options={mcpChart} />
                )}
            </Panel>

            <Panel>
                <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" mb={2} gap={1}>
                    <Typography variant="subtitle1" fontWeight={700}>
                        Load per device
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                        The 30% limit is computed in the UI from each device&apos;s peak 15-min load.
                    </Typography>
                </Stack>

                {loading ? (
                    <Skeleton height={240} />
                ) : !data?.devices?.length ? (
                    <Alert severity="info">No per-device forecast series in this response.</Alert>
                ) : (
                    <Box sx={{ overflowX: 'auto' }}>
                        <Table size="small">
                            <TableHead>
                                <TableRow>
                                    <TableCell sx={{ fontWeight: 700 }}>Device</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Day total</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Max 15&apos;</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Peak time</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>24h profile</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>30% at peak</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {data.devices.map((device) => (
                                    <TableRow key={device.id}>
                                        <TableCell sx={{ fontFamily: 'monospace', fontWeight: 600 }}>
                                            {device.id}
                                        </TableCell>
                                        <TableCell>{formatKwh(device.dailyTotal, 2)}</TableCell>
                                        <TableCell>{formatKwh(device.peak)}</TableCell>
                                        <TableCell>{device.peakTime || '—'}</TableCell>
                                        <TableCell>
                                            <Sparkline values={device.loads} zero={device.status === 'zero'} />
                                        </TableCell>
                                        <TableCell>{formatKwh(device.limit30)}</TableCell>
                                        <TableCell>
                                            <StatusPill
                                                label={device.status === 'zero' ? 'Zero forecast' : 'OK'}
                                                tone={device.status === 'zero' ? 'warn' : 'ok'}
                                            />
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Box>
                )}
            </Panel>
        </Box>
    );
};

export default ForecastDataTab;
