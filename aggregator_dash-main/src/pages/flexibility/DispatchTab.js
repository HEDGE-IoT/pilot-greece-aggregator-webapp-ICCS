import React, { useEffect, useState, useMemo } from 'react';
import {
    Box, Button, Typography, Alert, Skeleton, Stack, Table, TableBody,
    TableCell, TableHead, TableRow,
} from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import { PageHeader, Panel, StatusPill, ContributionBar } from './ui';
import { getDispatchPlan } from './api';
import { normalizeDispatch } from './normalize';
import { formatKwh, formatEuroPerKwh } from './constants';

const DispatchTab = ({ runId, dayPlan, dayPlanLoading }) => {
    const offerSlots = useMemo(() => dayPlan?.offerSlots || [], [dayPlan]);
    const [slot, setSlot] = useState(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);
    const [data, setData] = useState(null);

    useEffect(() => {
        if (!offerSlots.length) {
            setSlot(null);
            setData(null);
            return;
        }
        setSlot((prev) => {
            if (prev != null && offerSlots.some((o) => o.slot === prev)) return prev;
            return offerSlots[0].slot;
        });
    }, [offerSlots]);

    useEffect(() => {
        if (!runId || slot == null) {
            setData(null);
            return;
        }
        setLoading(true);
        setError(null);
        getDispatchPlan(runId, slot)
            .then((res) => setData(normalizeDispatch(res.data)))
            .catch((err) => {
                if (err?.response?.status === 404) {
                    setError('This run is no longer available. Execute a new optimization.');
                    return;
                }
                setError(err?.response?.data?.detail || 'Failed to load dispatch plan.');
            })
            .finally(() => setLoading(false));
    }, [runId, slot]);

    if (!runId) {
        return (
            <Box>
                <PageHeader
                    title="Customer allocation"
                    subtitle="Which customers are asked to reduce load at each peak, with what incentive and how much energy is expected to shift."
                />
                <Alert severity="info">Execute an optimization run first (Plan & market offers tab).</Alert>
            </Box>
        );
    }

    const selectedMeta = offerSlots.find((o) => o.slot === slot);
    const peakMcp = selectedMeta?.mcpPeak
        ?? dayPlan?.chart?.find((c) => c.slot === slot)?.mcp;
    const valleyMcp = selectedMeta?.transferSlot != null
        ? dayPlan?.chart?.find((c) => c.slot === selectedMeta.transferSlot)?.mcp
        : null;
    const waitingForSlots = dayPlanLoading || dayPlan == null;

    return (
        <Box>
            <PageHeader
                title="Customer allocation"
                subtitle="Which customers are asked to reduce load at each peak, with what incentive and how much energy is expected to shift."
            />

            <Box mb={2}>
                <Typography variant="caption" fontWeight={700} color="text.secondary" display="block" mb={1}>
                    Peak 15-min
                </Typography>
                {waitingForSlots ? (
                    <Skeleton width={280} height={40} />
                ) : !offerSlots.length ? (
                    <Alert severity="info">
                        This run has no bidded 15-min slots (`day-plan.bidded_slots` is empty), so there is nothing to allocate.
                        Try another date on Plan & market offers (e.g. a day that returns offers).
                    </Alert>
                ) : (
                    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                        {offerSlots.map((item) => (
                            <Button
                                key={item.slot}
                                size="small"
                                variant={slot === item.slot ? 'contained' : 'outlined'}
                                onClick={() => setSlot(item.slot)}
                                sx={{
                                    textTransform: 'none',
                                    fontWeight: 700,
                                    borderRadius: '10px',
                                    ...(slot === item.slot && {
                                        color: '#fff',
                                        background: (theme) => theme.palette.gradient.main,
                                        borderColor: 'transparent',
                                        '&:hover': {
                                            background: (theme) => theme.palette.gradient.main,
                                            opacity: 0.92,
                                        },
                                    }),
                                }}
                            >
                                <Box textAlign="left" lineHeight={1.2}>
                                    <Box>{item.peakTime}</Box>
                                    <Box sx={{ fontSize: 11, opacity: 0.75 }}>slot {item.slot}</Box>
                                </Box>
                            </Button>
                        ))}
                    </Stack>
                )}
            </Box>

            {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}

            {!waitingForSlots && offerSlots.length > 0 && (
                <>
                    {loading ? (
                        <Skeleton height={120} sx={{ mb: 2 }} />
                    ) : data && (
                        <Panel sx={{ mb: 3 }}>
                            <Stack
                                direction={{ xs: 'column', md: 'row' }}
                                spacing={2}
                                alignItems={{ xs: 'stretch', md: 'center' }}
                                flexWrap="wrap"
                                useFlexGap
                            >
                                <Box sx={{ bgcolor: 'rgba(232,163,23,0.15)', borderRadius: '12px', p: 2, minWidth: 150 }}>
                                    <Typography variant="caption" fontWeight={700} color="#9A7600">
                                        PEAK — REDUCTION
                                    </Typography>
                                    <Typography variant="h5" fontWeight={800}>
                                        {data.peakTime || selectedMeta?.peakTime}
                                    </Typography>
                                    <Typography variant="caption" color="text.secondary">
                                        MCP {formatEuroPerKwh(data.mcpPeak || peakMcp)}
                                    </Typography>
                                </Box>

                                <ArrowForwardIcon sx={{ color: '#9CA3AF', alignSelf: 'center' }} />

                                <Box sx={{ bgcolor: 'rgba(54,184,128,0.12)', borderRadius: '12px', p: 2, minWidth: 150 }}>
                                    <Typography variant="caption" fontWeight={700} color="#2a9466">
                                        LOW PRICE — TRANSFER
                                    </Typography>
                                    <Typography variant="h5" fontWeight={800}>
                                        {data.transferTo || selectedMeta?.transferTo}
                                    </Typography>
                                    <Typography variant="caption" color="text.secondary">
                                        MCP {formatEuroPerKwh(data.mcpValley || valleyMcp)}
                                    </Typography>
                                </Box>

                                <Box display="grid" gridTemplateColumns="repeat(2, auto)" gap={2} sx={{ ml: { md: 'auto' } }}>
                                    <Box>
                                        <Typography variant="caption" color="text.secondary">Customers</Typography>
                                        <Typography fontWeight={800}>{data.stats.customers}</Typography>
                                    </Box>
                                    <Box>
                                        <Typography variant="caption" color="text.secondary">With incentive</Typography>
                                        <Typography fontWeight={800}>{data.stats.withIncentive}</Typography>
                                    </Box>
                                    <Box>
                                        <Typography variant="caption" color="text.secondary">Predicted shift</Typography>
                                        <Typography fontWeight={800}>{formatKwh(data.stats.predictedShift)}</Typography>
                                    </Box>
                                    <Box>
                                        <Typography variant="caption" color="text.secondary">Avg incentive</Typography>
                                        <Typography fontWeight={800}>{formatEuroPerKwh(data.stats.avgIncentive)}</Typography>
                                    </Box>
                                </Box>
                            </Stack>
                        </Panel>
                    )}

                    <Panel>
                        <Typography variant="subtitle1" fontWeight={700} mb={2}>
                            Customers for {data?.peakTime || selectedMeta?.peakTime || '—'}
                        </Typography>
                        {loading ? (
                            <Skeleton height={240} />
                        ) : !data?.customers?.length ? (
                            <Alert severity="info">No customers returned for this slot.</Alert>
                        ) : (
                            <Box sx={{ maxHeight: 520, overflow: 'auto' }}>
                                <Table size="small" stickyHeader>
                                    <TableHead>
                                        <TableRow>
                                            <TableCell sx={{ fontWeight: 700 }}>Customer</TableCell>
                                            <TableCell sx={{ fontWeight: 700 }}>Incentive</TableCell>
                                            <TableCell sx={{ fontWeight: 700 }}>Predicted shift</TableCell>
                                            <TableCell sx={{ fontWeight: 700 }}>Contribution</TableCell>
                                            <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
                                        </TableRow>
                                    </TableHead>
                                    <TableBody>
                                        {data.customers.map((row) => (
                                            <TableRow key={row.id}>
                                                <TableCell sx={{ fontFamily: 'monospace', fontWeight: 600 }}>
                                                    {row.id}
                                                </TableCell>
                                                <TableCell>{formatEuroPerKwh(row.incentive, 2)}</TableCell>
                                                <TableCell>{formatKwh(row.shift)}</TableCell>
                                                <TableCell>
                                                    <ContributionBar ratio={row.contribution} />
                                                </TableCell>
                                                <TableCell>
                                                    <StatusPill
                                                        label={
                                                            row.status === 'offer'
                                                                ? 'Offer'
                                                                : row.status === 'incentive_no_load'
                                                                    ? 'Incentive without load'
                                                                    : 'No incentive'
                                                        }
                                                        tone={
                                                            row.status === 'offer'
                                                                ? 'ok'
                                                                : row.status === 'incentive_no_load'
                                                                    ? 'warn'
                                                                    : 'muted'
                                                        }
                                                    />
                                                </TableCell>
                                            </TableRow>
                                        ))}
                                    </TableBody>
                                </Table>
                            </Box>
                        )}
                    </Panel>
                </>
            )}
        </Box>
    );
};

export default DispatchTab;
