import React, { useEffect, useMemo, useState } from 'react';
import {
    Box, Button, Alert, Skeleton, Stack, Table, TableBody,
    TableCell, TableHead, TableRow,
} from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';
import { PageHeader, Panel, MetricCard, StatusPill } from './ui';
import { getCustomerOffers } from './api';
import { normalizeCustomerOffers } from './normalize';
import { formatKwh, formatEuroPerKwh, formatEuro } from './constants';

const CustomerOffersTab = ({ runId }) => {
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);
    const [data, setData] = useState(null);
    const [filter, setFilter] = useState('all');

    useEffect(() => {
        if (!runId) {
            setData(null);
            return;
        }
        setLoading(true);
        setError(null);
        getCustomerOffers(runId)
            .then((res) => setData(normalizeCustomerOffers(res.data)))
            .catch((err) => {
                if (err?.response?.status === 404) {
                    setError('This run is no longer available. Execute a new optimization.');
                    return;
                }
                setError(err?.response?.data?.detail || 'Failed to load customer offers.');
            })
            .finally(() => setLoading(false));
    }, [runId]);

    const filtered = useMemo(() => {
        if (!data?.offers) return [];
        if (filter === 'all') return data.offers;
        return data.offers.filter((o) => o.peakTime === filter);
    }, [data, filter]);

    const exportCsv = () => {
        if (!filtered.length) return;
        const header = ['customer', 'peak', 'transfer_to', 'incentive', 'expected_shift', 'incentive_cost'];
        const lines = [
            header.join(','),
            ...filtered.map((o) =>
                [o.customer, o.peakTime, o.transferTo, o.incentive, o.shift, o.cost].join(',')
            ),
        ];
        const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `customer-offers-${runId || 'export'}.csv`;
        a.click();
        URL.revokeObjectURL(url);
    };

    if (!runId) {
        return (
            <Box>
                <PageHeader
                    title="Customer offers"
                    subtitle="Flexibility offers to send to the customer app: when, with what incentive, and how much expected shift."
                />
                <Alert severity="info">Execute an optimization run first (Plan & market offers tab).</Alert>
            </Box>
        );
    }

    return (
        <Box>
            <PageHeader
                title="Customer offers"
                subtitle="Flexibility offers to send to the customer app: when, with what incentive, and how much expected shift."
            />

            {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}

            <Box
                display="grid"
                gridTemplateColumns={{ xs: '1fr 1fr', md: 'repeat(4, 1fr)' }}
                gap={2}
                mb={3}
            >
                <MetricCard label="Offers" value={loading ? '…' : (data?.summary.offerCount ?? '—')} />
                <MetricCard label="Customers" value={loading ? '…' : (data?.summary.customerCount ?? '—')} />
                <MetricCard
                    label="Expected shift"
                    value={loading ? '…' : formatKwh(data?.summary.expectedShift, 2)}
                />
                <MetricCard
                    label="Est. incentive cost"
                    value={loading ? '…' : formatEuro(data?.summary.incentiveCost, 2)}
                />
            </Box>

            <Stack
                direction={{ xs: 'column', md: 'row' }}
                justifyContent="space-between"
                alignItems={{ xs: 'stretch', md: 'center' }}
                spacing={2}
                mb={2}
            >
                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                    <Button
                        size="small"
                        variant={filter === 'all' ? 'contained' : 'outlined'}
                        onClick={() => setFilter('all')}
                        sx={{
                            textTransform: 'none',
                            fontWeight: 700,
                            borderRadius: '999px',
                            ...(filter === 'all' && {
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
                        All 15-min
                    </Button>
                    {(data?.peakTimes || []).map((time) => (
                        <Button
                            key={time}
                            size="small"
                            variant={filter === time ? 'contained' : 'outlined'}
                            onClick={() => setFilter(time)}
                            sx={{
                                textTransform: 'none',
                                fontWeight: 700,
                                borderRadius: '999px',
                                ...(filter === time && {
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
                            {time}
                        </Button>
                    ))}
                </Stack>
                <Button
                    size="small"
                    variant="outlined"
                    startIcon={<DownloadIcon />}
                    onClick={exportCsv}
                    disabled={!filtered.length}
                    sx={{ textTransform: 'none', fontWeight: 700 }}
                >
                    Export CSV
                </Button>
            </Stack>

            <Panel>
                {loading ? (
                    <Skeleton height={280} />
                ) : !filtered.length ? (
                    <Alert severity="info">No customer offers for this filter.</Alert>
                ) : (
                    <Box sx={{ maxHeight: 520, overflow: 'auto' }}>
                        <Table size="small" stickyHeader>
                            <TableHead>
                                <TableRow>
                                    <TableCell sx={{ fontWeight: 700 }}>Customer</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Peak (reduction)</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Transfer to</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Incentive</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Expected shift</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }}>Incentive cost</TableCell>
                                    <TableCell sx={{ fontWeight: 700 }} />
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {filtered.map((row, idx) => (
                                    <TableRow key={`${row.customer}-${row.peakTime}-${idx}`}>
                                        <TableCell sx={{ fontFamily: 'monospace', fontWeight: 600 }}>
                                            {row.customer}
                                        </TableCell>
                                        <TableCell sx={{ fontWeight: 700 }}>{row.peakTime}</TableCell>
                                        <TableCell>{row.transferTo}</TableCell>
                                        <TableCell>{formatEuroPerKwh(row.incentive, 2)}</TableCell>
                                        <TableCell>{formatKwh(row.shift)}</TableCell>
                                        <TableCell>{formatEuro(row.cost, 4)}</TableCell>
                                        <TableCell>
                                            {row.noLoad && (
                                                <StatusPill label="No load" tone="warn" />
                                            )}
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

export default CustomerOffersTab;
