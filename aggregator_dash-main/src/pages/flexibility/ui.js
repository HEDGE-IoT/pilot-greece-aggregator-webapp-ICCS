import React from 'react';
import { Box, Typography, Chip } from '@mui/material';

export const PageHeader = ({ title, subtitle }) => (
    <Box mb={3}>
        <Typography variant="h5" sx={{ fontWeight: 700, color: '#111827', mb: 0.75 }}>
            {title}
        </Typography>
        {subtitle && (
            <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 720, lineHeight: 1.5 }}>
                {subtitle}
            </Typography>
        )}
    </Box>
);

export const MetricCard = ({ label, value, hint }) => (
    <Box
        sx={{
            bgcolor: '#fff',
            borderRadius: '14px',
            border: '1px solid #E5E7EB',
            p: 2,
            height: '100%',
            boxShadow: '0 1px 2px rgba(0,0,0,0.04)',
        }}
    >
        <Typography variant="caption" sx={{ color: '#6B7280', fontWeight: 600, letterSpacing: 0.2 }}>
            {label}
        </Typography>
        <Typography variant="h5" sx={{ fontWeight: 700, color: '#111827', mt: 0.5, lineHeight: 1.2 }}>
            {value}
        </Typography>
        {hint && (
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                {hint}
            </Typography>
        )}
    </Box>
);

export const InsightCard = ({ title, body, hint, tone = 'ok' }) => {
    const tones = {
        ok: { border: '#36B880', bg: 'rgba(54,184,128,0.08)', iconBg: '#36B880' },
        warn: { border: '#FFC60B', bg: 'rgba(255,198,11,0.12)', iconBg: '#D97706' },
        info: { border: '#0A6BAC', bg: 'rgba(10,107,172,0.08)', iconBg: '#0A6BAC' },
    };
    const t = tones[tone] || tones.ok;

    return (
        <Box
            sx={{
                bgcolor: t.bg,
                border: `1px solid ${t.border}`,
                borderRadius: '14px',
                p: 2,
                height: '100%',
            }}
        >
            <Typography variant="subtitle2" sx={{ fontWeight: 700, color: '#111827', mb: 0.75 }}>
                {title}
            </Typography>
            <Typography variant="body2" sx={{ fontWeight: 600, color: '#1F2937', mb: 0.75 }}>
                {body}
            </Typography>
            {hint && (
                <Typography variant="caption" sx={{ color: '#6B7280', display: 'block', lineHeight: 1.4 }}>
                    {hint}
                </Typography>
            )}
        </Box>
    );
};

export const StatusPill = ({ label, tone = 'ok' }) => {
    const map = {
        ok: { bg: 'rgba(54,184,128,0.12)', color: '#2a9466' },
        warn: { bg: 'rgba(255,198,11,0.18)', color: '#9A7600' },
        muted: { bg: '#F3F4F6', color: '#6B7280' },
        info: { bg: 'rgba(10,107,172,0.12)', color: '#0A6BAC' },
    };
    const s = map[tone] || map.ok;
    return (
        <Chip
            size="small"
            label={label}
            sx={{
                fontWeight: 700,
                bgcolor: s.bg,
                color: s.color,
                borderRadius: '999px',
            }}
        />
    );
};

export const Panel = ({ children, sx = {} }) => (
    <Box
        sx={{
            bgcolor: '#fff',
            borderRadius: '16px',
            border: '1px solid #E5E7EB',
            p: { xs: 2, md: 2.5 },
            boxShadow: '0 1px 2px rgba(0,0,0,0.04)',
            ...sx,
        }}
    >
        {children}
    </Box>
);

/** Tiny SVG sparkline for 96 load values */
export const Sparkline = ({ values = [], height = 28, color = '#36B880', zero = false }) => {
    if (!values.length || zero) {
        return (
            <Box sx={{ width: 120, height, display: 'flex', alignItems: 'center' }}>
                <Box sx={{ width: '100%', borderTop: '2px dotted #D1D5DB' }} />
            </Box>
        );
    }
    const max = Math.max(...values, 0.0001);
    const w = 120;
    const step = w / Math.max(values.length - 1, 1);
    const points = values
        .map((v, i) => `${i * step},${height - (v / max) * (height - 2)}`)
        .join(' ');

    return (
        <svg width={w} height={height} style={{ display: 'block' }}>
            <polyline
                fill="none"
                stroke={color}
                strokeWidth="1.5"
                points={points}
            />
        </svg>
    );
};

export const ContributionBar = ({ ratio = 0 }) => (
    <Box sx={{ width: '100%', maxWidth: 140 }}>
        <Box sx={{ height: 8, bgcolor: '#E5E7EB', borderRadius: 999, overflow: 'hidden' }}>
            <Box
                sx={{
                    height: '100%',
                    width: `${Math.max(0, Math.min(100, ratio * 100))}%`,
                    bgcolor: '#36B880',
                    borderRadius: 999,
                }}
            />
        </Box>
    </Box>
);
