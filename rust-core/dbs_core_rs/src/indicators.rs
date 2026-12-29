//! Non-repainting technical indicators (ATR, EMA, RSI, ADX/DI) & UTC session helpers.

use crate::types::{
    round_py, Candle, SESS_ASIA, SESS_LONDON, SESS_NEW_YORK, SESS_OVERLAP,
};

pub fn compute_atr(candles: &[Candle], period: usize) -> f64 {
    if candles.len() < 2 || period == 0 {
        return 0.0;
    }
    let total_trs = candles.len() - 1;
    let start = total_trs.saturating_sub(period);
    let mut sum = 0.0;
    let mut count = 0usize;
    for i in (start + 1)..candles.len() {
        let c = candles[i];
        let prev_close = candles[i - 1].close;
        let tr = (c.high - c.low)
            .max((c.high - prev_close).abs())
            .max((c.low - prev_close).abs());
        sum += tr;
        count += 1;
    }
    if count > 0 {
        sum / (count as f64)
    } else {
        0.0
    }
}

pub fn compute_ema(values: &[f64], period: usize) -> Vec<f64> {
    if values.is_empty() || period == 0 {
        return Vec::new();
    }
    let k = 2.0 / (period as f64 + 1.0);
    let one_minus_k = 1.0 - k;
    let mut out = Vec::with_capacity(values.len());
    let mut prev = values[0];
    out.push(prev);
    for &v in &values[1..] {
        prev = v * k + prev * one_minus_k;
        out.push(prev);
    }
    out
}

pub fn compute_ema_last(candles: &[Candle], period: usize) -> Option<f64> {
    if candles.is_empty() || period == 0 {
        return None;
    }
    let k = 2.0 / (period as f64 + 1.0);
    let one_minus_k = 1.0 - k;
    let mut prev = candles[0].close;
    for c in &candles[1..] {
        prev = c.close * k + prev * one_minus_k;
    }
    Some(prev)
}

pub fn compute_rsi_closes(closes: &[f64], period: usize) -> Option<f64> {
    if period == 0 || closes.len() < period + 1 {
        return None;
    }
    let start = closes.len() - period;
    let mut sum_gain = 0.0;
    let mut sum_loss = 0.0;
    for i in start..closes.len() {
        let delta = closes[i] - closes[i - 1];
        if delta > 0.0 {
            sum_gain += delta;
        } else if delta < 0.0 {
            sum_loss += -delta;
        }
    }
    let p = period as f64;
    let avg_gain = sum_gain / p;
    let avg_loss = sum_loss / p;
    if avg_loss == 0.0 {
        return Some(100.0);
    }
    let rs = avg_gain / avg_loss;
    Some(round_py(100.0 - (100.0 / (1.0 + rs)), 2))
}

pub fn compute_rsi_candles(candles: &[Candle], period: usize) -> Option<f64> {
    if period == 0 || candles.len() < period + 1 {
        return None;
    }
    let start = candles.len() - period;
    let mut sum_gain = 0.0;
    let mut sum_loss = 0.0;
    for i in start..candles.len() {
        let delta = candles[i].close - candles[i - 1].close;
        if delta > 0.0 {
            sum_gain += delta;
        } else if delta < 0.0 {
            sum_loss += -delta;
        }
    }
    let p = period as f64;
    let avg_gain = sum_gain / p;
    let avg_loss = sum_loss / p;
    if avg_loss == 0.0 {
        return Some(100.0);
    }
    let rs = avg_gain / avg_loss;
    Some(round_py(100.0 - (100.0 / (1.0 + rs)), 2))
}

pub fn compute_adx(candles: &[Candle], period: usize) -> Option<(f64, f64, f64)> {
    if period == 0 || candles.len() < period + 2 {
        return None;
    }
    let start = candles.len() - period;
    let mut plus_dm_sum = 0.0;
    let mut minus_dm_sum = 0.0;
    let mut tr_sum = 0.0;
    for i in start..candles.len() {
        let up = candles[i].high - candles[i - 1].high;
        let down = candles[i - 1].low - candles[i].low;
        if up > down && up > 0.0 {
            plus_dm_sum += up;
        }
        if down > up && down > 0.0 {
            minus_dm_sum += down;
        }
        let tr = (candles[i].high - candles[i].low)
            .max((candles[i].high - candles[i - 1].close).abs())
            .max((candles[i].low - candles[i - 1].close).abs());
        tr_sum += tr;
    }
    if tr_sum <= 0.0 {
        return Some((0.0, 0.0, 0.0));
    }
    let plus_di = 100.0 * (plus_dm_sum / tr_sum);
    let minus_di = 100.0 * (minus_dm_sum / tr_sum);
    let dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).max(1e-9);
    Some((round_py(dx, 2), round_py(plus_di, 2), round_py(minus_di, 2)))
}

#[inline]
pub fn active_sessions_mask(ts_sec: i64) -> u32 {
    let sec_in_day = ts_sec.rem_euclid(86_400);
    let hour = (sec_in_day / 3600) as u32;
    let mut mask = 0u32;
    if hour < 8 {
        mask |= SESS_ASIA;
    }
    if (7..16).contains(&hour) {
        mask |= SESS_LONDON;
    }
    if (12..21).contains(&hour) {
        mask |= SESS_NEW_YORK;
    }
    if (12..16).contains(&hour) {
        mask |= SESS_OVERLAP;
    }
    mask
}

#[inline]
pub fn is_in_allowed_session(ts_sec: i64, allowed_mask: u32) -> bool {
    if allowed_mask == 0 {
        return true;
    }
    (active_sessions_mask(ts_sec) & allowed_mask) != 0
}
