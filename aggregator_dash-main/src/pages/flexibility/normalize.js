import { slotToTime, timeToSlot } from './constants';

const num = (v, fallback = 0) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
};

const pick = (obj, keys, fallback = undefined) => {
    if (!obj) return fallback;
    for (const key of keys) {
        if (obj[key] != null) return obj[key];
    }
    return fallback;
};

const META_FORECAST_KEYS = new Set(['datetime', 'temp_c', 'mcp_price', 'temperature', 'mcp', 'price']);

/** Parse day-plan bids_steps: "0.129@0.213;0.129@0.225;…" → [{ quantity, price }, …] */
export const parseBidsSteps = (bidsSteps) => {
    if (!bidsSteps) return [];
    if (Array.isArray(bidsSteps)) {
        return bidsSteps.map((step, i) => ({
            index: i + 1,
            quantity: num(pick(step, ['quantity_kwh', 'quantity', 'q', 'volume'])),
            price: num(pick(step, ['price_eur_kwh', 'price', 'price_eur_per_kwh', 'incentive', 'p'])),
        }));
    }
    return String(bidsSteps)
        .split(';')
        .map((part) => part.trim())
        .filter(Boolean)
        .map((part, i) => {
            const [q, p] = part.split('@');
            return { index: i + 1, quantity: num(q), price: num(p) };
        });
};

export const buildBidsFromOffer = (offer) => {
    if (!offer) return null;
    const steps = offer.bidsSteps?.length
        ? offer.bidsSteps
        : parseBidsSteps(offer.raw?.bids_steps);
    return {
        slot: offer.slot,
        peakTime: offer.peakTime,
        transferTo: offer.transferTo,
        targetPct: offer.targetPct,
        steps,
        total: steps.reduce((s, st) => s + st.quantity, 0) || offer.quantity,
    };
};

export const normalizeRunSummary = (data) => {
    if (!data) return null;
    const summary = data.summary || data;
    return {
        runId: pick(data, ['run_id', 'id', 'runId']),
        date: pick(data, ['date', 'target_date', 'day']),
        modelId: pick(data, ['model_id', 'modelId', 'model']),
        createdAt: pick(data, ['created_at', 'createdAt', 'timestamp']),
        status: pick(data, ['status']),
        intervalsTotal: num(pick(summary, ['total_slots', 'intervals_total', 'mtu_count', 'n_intervals'], 96)),
        intervalsWithOffer: num(pick(summary, [
            'bidded_slots', 'intervals_with_offer', 'mtus_with_offer', 'n_offers', 'offer_count', 'with_offer',
        ])),
        totalQuantity: num(pick(summary, [
            'total_bid_q', 'total_quantity_kwh', 'total_quantity', 'quantity_kwh', 'total_shift_kwh',
        ])),
        avgIncentive: num(pick(summary, [
            'avg_incentive', 'average_incentive', 'mean_incentive', 'avg_incentive_eur_per_kwh',
        ])),
        deviceCount: num(pick(summary, [
            'devices', 'device_count', 'n_devices', 'customers', 'n_customers',
        ])),
        raw: data,
    };
};

export const normalizeForecastData = (data) => {
    if (!data) return null;

    // Actual API: { run_id, date, data: [ { datetime, temp_c, mcp_price, <deviceId>: kwh, ... }, ... ] }
    const rows = pick(data, ['data', 'intervals', 'timesteps', 'series'], []) || [];
    if (!Array.isArray(rows) || !rows.length) {
        return {
            intervals: [],
            devices: [],
            summary: {
                devicesWithForecast: 0,
                devicesZero: 0,
                deviceCount: 0,
                mcpMin: null,
                mcpMax: null,
                mcpSource: 'ENEX',
                tempMin: null,
                tempMax: null,
                weatherSource: 'Open-Meteo',
                dayTotal: 0,
            },
            raw: data,
        };
    }

    const deviceIds = Object.keys(rows[0]).filter((k) => !META_FORECAST_KEYS.has(k));

    const intervals = rows.map((row, i) => {
        const load = deviceIds.reduce((sum, id) => sum + num(row[id]), 0);
        const timeFromDt = row.datetime
            ? String(row.datetime).slice(11, 16)
            : slotToTime(i);
        return {
            slot: i,
            time: timeFromDt,
            datetime: row.datetime,
            load,
            mcp: num(pick(row, ['mcp_price', 'mcp', 'price'])),
            temperature: num(pick(row, ['temp_c', 'temperature', 'temp'], 20)),
        };
    });

    const devices = deviceIds.map((id) => {
        const loads = rows.map((row) => num(row[id]));
        const dailyTotal = loads.reduce((a, b) => a + b, 0);
        let peakIdx = 0;
        let peak = 0;
        loads.forEach((v, i) => {
            if (v > peak) {
                peak = v;
                peakIdx = i;
            }
        });
        const isZero = dailyTotal <= 0.00001;
        return {
            id,
            loads,
            dailyTotal,
            peak,
            peakTime: isZero ? null : (intervals[peakIdx]?.time || slotToTime(peakIdx)),
            peakSlot: peakIdx,
            limit30: peak * 0.3,
            status: isZero ? 'zero' : 'ok',
        };
    });

    const mcpVals = intervals.map((i) => i.mcp);
    const tempVals = intervals.map((i) => i.temperature);
    const zeroCount = devices.filter((d) => d.status === 'zero').length;

    return {
        intervals,
        devices,
        summary: {
            devicesWithForecast: devices.length - zeroCount,
            devicesZero: zeroCount,
            deviceCount: devices.length,
            mcpMin: mcpVals.length ? Math.min(...mcpVals) : null,
            mcpMax: mcpVals.length ? Math.max(...mcpVals) : null,
            mcpSource: pick(data, ['mcp_source', 'price_source'], 'ENEX'),
            tempMin: tempVals.length ? Math.min(...tempVals) : null,
            tempMax: tempVals.length ? Math.max(...tempVals) : null,
            weatherSource: pick(data, ['weather_source', 'temperature_source'], 'Open-Meteo'),
            dayTotal: intervals.reduce((a, b) => a + b.load, 0),
        },
        raw: data,
    };
};

export const normalizeDayPlan = (data) => {
    if (!data) return null;

    const summary = data.summary || {};
    const rowsRaw = pick(data, [
        'bidded_slots', 'slots', 'offers', 'intervals_with_offer', 'plan', 'items', 'mtus',
    ], []) || [];

    const offerSlots = (Array.isArray(rowsRaw) ? rowsRaw : []).map((row) => {
        const slot = num(pick(row, ['slot', 'mtu_index', 'index', 'slot_index']));
        const peakTime = pick(row, ['peak_time', 'peak', 'mtu', 'time', 'from_time', 'slot_time'])
            || (row.datetime ? String(row.datetime).slice(11, 16) : null)
            || slotToTime(slot);
        const transferSlot = pick(row, ['t_low', 'transfer_slot', 'valley_slot', 'paired_slot', 'from_slot']);
        const transfer = pick(row, [
            'transfer_to', 'to_time', 'valley_time', 'shift_to', 'low_price_time', 'paired_slot_time',
        ]) || (transferSlot != null ? slotToTime(transferSlot) : '—');
        return {
            slot,
            peakTime,
            transferTo: transfer,
            transferSlot: transferSlot != null ? num(transferSlot) : null,
            mcpPeak: num(pick(row, ['mcp_price', 'mcp_peak', 'mcp', 'price', 'peak_mcp'])),
            quantity: num(pick(row, [
                'bid_Q_total', 'quantity_kwh', 'quantity', 'shift_kwh', 'volume_kwh', 'bid_q', 'q',
            ])),
            avgIncentive: num(pick(row, [
                'incentive_avg_pred', 'avg_incentive', 'mean_incentive', 'incentive',
            ])),
            offersCount: num(pick(row, [
                'offers_sent', 'offers_count', 'n_offers', 'offers', 'n_customers_offered',
            ])),
            offersTotal: num(pick(row, ['offers_total', 'n_customers', 'customers', 'devices'], 0)),
            targetPct: Math.round(num(pick(row, [
                'target_clear', 'target_pct', 'target', 'clearing_target_pct', 'target_percent',
            ])) * (pick(row, ['target_clear']) != null && pick(row, ['target_clear']) <= 1 ? 100 : 1)),
            bidsSteps: parseBidsSteps(pick(row, ['bids_steps', 'bid_steps', 'steps'])),
            raw: row,
        };
    });

    const mcpAll = pick(data, ['mcp', 'mcp_series', 'prices', 'price_series', 'all_mcp'], []);

    const chart = Array.from({ length: 96 }, (_, i) => {
        const offer = offerSlots.find((o) => o.slot === i);
        const isValley = offerSlots.some((o) => o.transferSlot === i || timeToSlot(o.transferTo) === i);
        let kind = 'none';
        if (offer) kind = 'peak';
        else if (isValley) kind = 'valley';

        let mcp = 0;
        if (Array.isArray(mcpAll) && mcpAll.length) {
            mcp = num(typeof mcpAll[i] === 'object' ? pick(mcpAll[i], ['mcp', 'price', 'mcp_price']) : mcpAll[i]);
        } else if (offer) {
            mcp = offer.mcpPeak;
        }

        return {
            slot: i,
            time: slotToTime(i),
            mcp,
            kind,
            offer,
        };
    });

    return {
        offerSlots,
        chart,
        summary: {
            intervalsTotal: num(pick(summary, ['total_slots'], 96)),
            withOffer: num(pick(summary, ['bidded_slots'], offerSlots.length)),
            totalQuantity: num(pick(summary, ['total_bid_q'], offerSlots.reduce((s, o) => s + o.quantity, 0))),
            avgIncentive: num(pick(summary, ['avg_incentive'], offerSlots.length
                ? offerSlots.reduce((s, o) => s + o.avgIncentive, 0) / offerSlots.length
                : 0)),
            deviceCount: num(pick(summary, ['devices'], offerSlots[0]?.offersTotal || 0)),
        },
        raw: data,
    };
};

export const normalizeDispatch = (data) => {
    if (!data) return null;
    const customersRaw = pick(data, ['customers', 'devices', 'dispatch', 'items', 'offers'], []) || [];
    const customers = (Array.isArray(customersRaw) ? customersRaw : []).map((row) => {
        const incentive = num(pick(row, ['incentive', 'incentive_eur_per_kwh', 'incentive_eur_kwh', 'price']));
        const shift = num(pick(row, [
            'pred_shift_kwh', 'expected_shift_kwh', 'shift_kwh', 'quantity_kwh', 'predicted_shift', 'shift', 'q',
        ]));
        let status = 'offer';
        if (incentive <= 0) status = 'no_incentive';
        else if (shift <= 0) status = 'incentive_no_load';
        return {
            id: pick(row, ['customer', 'customer_id', 'device_id', 'id', 'name'], '—'),
            incentive,
            shift,
            status,
            raw: row,
        };
    });

    const maxShift = Math.max(...customers.map((c) => c.shift), 0.0001);
    customers.forEach((c) => {
        c.contribution = c.shift / maxShift;
    });

    const slot = num(pick(data, ['slot', 'mtu_index', 'to_slot']));
    const fromSlot = num(pick(data, ['from_slot', 't_low']));
    const toSlot = num(pick(data, ['to_slot'], slot));
    const summary = data.summary || {};

    return {
        slot,
        peakTime: slotToTime(toSlot || slot),
        transferTo: slotToTime(fromSlot),
        mcpPeak: num(pick(data, ['mcp_peak', 'peak_mcp', 'mcp', 'mcp_price'])),
        mcpValley: num(pick(data, ['mcp_valley', 'valley_mcp', 'transfer_mcp'])),
        customers,
        stats: {
            customers: num(pick(summary, ['customers_selected'], customers.length)),
            withIncentive: customers.filter((c) => c.incentive > 0).length,
            predictedShift: num(pick(summary, ['total_pred_shift_kwh'], customers.reduce((s, c) => s + c.shift, 0))),
            avgIncentive: num(pick(summary, ['avg_incentive'], (() => {
                const withInc = customers.filter((c) => c.incentive > 0);
                return withInc.length
                    ? withInc.reduce((s, c) => s + c.incentive, 0) / withInc.length
                    : 0;
            })())),
        },
        raw: data,
    };
};

export const normalizeCustomerOffers = (data) => {
    if (!data) return null;
    const rowsRaw = Array.isArray(data)
        ? data
        : pick(data, ['offers', 'customer_offers', 'items'], []) || [];

    const offers = (Array.isArray(rowsRaw) ? rowsRaw : []).map((row) => {
        const slot = num(pick(row, ['slot', 'to_slot', 'mtu_index']));
        const fromSlot = num(pick(row, ['from_slot', 't_low']));
        const peakTime = pick(row, ['peak_time', 'peak', 'mtu', 'from_time', 'reduction_time'])
            || slotToTime(slot);
        const shift = num(pick(row, [
            'expected_shift_kwh', 'pred_shift_kwh', 'shift_kwh', 'quantity_kwh', 'predicted_shift', 'q',
        ]));
        const incentive = num(pick(row, [
            'incentive_eur_kwh', 'incentive', 'incentive_eur_per_kwh', 'price',
        ]));
        return {
            customer: pick(row, ['customer_id', 'customer', 'device_id', 'id', 'name'], '—'),
            peakTime,
            slot,
            transferTo: fromSlot != null ? slotToTime(fromSlot) : pick(row, ['transfer_to', 'to_time', 'shift_to'], '—'),
            incentive,
            shift,
            cost: num(pick(row, ['incentive_cost', 'cost', 'estimated_cost'], incentive * shift)),
            noLoad: shift <= 0,
            raw: row,
        };
    });

    const customers = new Set(offers.map((o) => o.customer));
    return {
        offers,
        summary: {
            offerCount: offers.length,
            customerCount: customers.size,
            expectedShift: offers.reduce((s, o) => s + o.shift, 0),
            incentiveCost: offers.reduce((s, o) => s + o.cost, 0),
        },
        peakTimes: [...new Set(offers.map((o) => o.peakTime))].sort(),
        raw: data,
    };
};

