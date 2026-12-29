//! Non-repainting SMC Structure, ICT Liquidity Sweep/OB/Dealing Range, FVG & CISD detectors.

use crate::types::{
    round_py, Candle, SwingPoint, DIR_BUY, DIR_NONE, DIR_SELL, TREND_BEARISH, TREND_BULLISH,
    TREND_NEUTRAL, ZONE_DISCOUNT, ZONE_EQUILIBRIUM, ZONE_PREMIUM,
};

#[derive(Clone, Debug)]
pub struct StructureState {
    pub trend: i32,
    pub last_swing_high: Option<SwingPoint>,
    pub last_swing_low: Option<SwingPoint>,
    pub bos_direction: i32,
    pub choch_direction: i32,
    pub mss_direction: i32,
    pub swings: Vec<SwingPoint>,
}

#[derive(Clone, Copy, Debug)]
pub struct LiquiditySweep {
    pub direction: i32,
    pub swept_level: f64,
    pub sweep_candle_index: usize,
    pub equal_pool: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct OrderBlock {
    pub direction: i32,
    pub index: usize,
    pub zone_low: f64,
    pub zone_high: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct DealingRange {
    pub range_low: f64,
    pub range_high: f64,
    pub equilibrium: f64,
    pub current_zone: i32,
}

#[derive(Clone, Copy, Debug)]
pub struct FairValueGap {
    pub direction: i32,
    pub index: usize,
    pub gap_low: f64,
    pub gap_high: f64,
    pub midpoint: f64,
    pub displacement_ratio: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct CisdSignal {
    pub direction: i32,
    pub trigger_index: usize,
    pub delivery_level: f64,
}

pub fn detect_confirmed_swings(candles: &[Candle], left: usize, right: usize) -> Vec<SwingPoint> {
    let n = candles.len();
    let mut swings = Vec::new();
    if n < left + right + 1 {
        return swings;
    }
    for i in left..(n - right) {
        let c_high = candles[i].high;
        let c_low = candles[i].low;

        let mut is_sh = true;
        for j in (i - left)..i {
            if !(c_high > candles[j].high) {
                is_sh = false;
                break;
            }
        }
        if is_sh {
            for j in (i + 1)..=(i + right) {
                if !(c_high >= candles[j].high) {
                    is_sh = false;
                    break;
                }
            }
        }

        let mut is_sl = true;
        for j in (i - left)..i {
            if !(c_low < candles[j].low) {
                is_sl = false;
                break;
            }
        }
        if is_sl {
            for j in (i + 1)..=(i + right) {
                if !(c_low <= candles[j].low) {
                    is_sl = false;
                    break;
                }
            }
        }

        if is_sh {
            swings.push(SwingPoint {
                index: i,
                price: c_high,
                is_high: true,
                confirmed_at: i + right,
            });
        }
        if is_sl {
            swings.push(SwingPoint {
                index: i,
                price: c_low,
                is_high: false,
                confirmed_at: i + right,
            });
        }
    }
    swings
}

pub fn analyze_market_structure(candles: &[Candle], left: usize, right: usize) -> StructureState {
    let swings = detect_confirmed_swings(candles, left, right);
    let mut prev_sh: Option<SwingPoint> = None;
    let mut last_sh: Option<SwingPoint> = None;
    let mut prev_sl: Option<SwingPoint> = None;
    let mut last_sl: Option<SwingPoint> = None;

    for &s in &swings {
        if s.is_high {
            prev_sh = last_sh;
            last_sh = Some(s);
        } else {
            prev_sl = last_sl;
            last_sl = Some(s);
        }
    }

    let mut trend = TREND_NEUTRAL;
    if let (Some(h2), Some(h1), Some(l2), Some(l1)) = (last_sh, prev_sh, last_sl, prev_sl) {
        let hh = h2.price > h1.price;
        let hl = l2.price > l1.price;
        let lh = h2.price < h1.price;
        let ll = l2.price < l1.price;
        if hh && hl {
            trend = TREND_BULLISH;
        } else if lh && ll {
            trend = TREND_BEARISH;
        } else if hh {
            trend = TREND_BULLISH;
        } else if ll {
            trend = TREND_BEARISH;
        }
    }

    let mut bos_dir = DIR_NONE;
    let mut choch_dir = DIR_NONE;
    let mut mss_dir = DIR_NONE;

    if let Some(last) = candles.last() {
        let last_close = last.close;
        if let Some(sh) = last_sh {
            if last_close > sh.price {
                if trend == TREND_BEARISH {
                    choch_dir = DIR_BUY;
                    mss_dir = DIR_BUY;
                } else {
                    bos_dir = DIR_BUY;
                }
            } else if let Some(sl) = last_sl {
                if last_close < sl.price {
                    if trend == TREND_BULLISH {
                        choch_dir = DIR_SELL;
                        mss_dir = DIR_SELL;
                    } else {
                        bos_dir = DIR_SELL;
                    }
                }
            }
        } else if let Some(sl) = last_sl {
            if last_close < sl.price {
                if trend == TREND_BULLISH {
                    choch_dir = DIR_SELL;
                    mss_dir = DIR_SELL;
                } else {
                    bos_dir = DIR_SELL;
                }
            }
        }
    }

    StructureState {
        trend,
        last_swing_high: last_sh,
        last_swing_low: last_sl,
        bos_direction: bos_dir,
        choch_direction: choch_dir,
        mss_direction: mss_dir,
        swings,
    }
}

pub fn detect_liquidity_sweep(
    candles: &[Candle],
    swings: &[SwingPoint],
    tolerance_atr_ratio: f64,
    atr: f64,
    lookback_bars: usize,
) -> Option<LiquiditySweep> {
    if candles.len() < 5 || swings.is_empty() {
        return None;
    }
    let tol = (atr * tolerance_atr_ratio).max(1e-6);
    let recent_start = candles.len().saturating_sub(lookback_bars);

    for idx in (recent_start..candles.len()).rev() {
        let c = candles[idx];

        // SSL sweep (confirmed swing lows prior to idx)
        let mut ref_low: Option<(usize, f64)> = None;
        for (si, s) in swings.iter().enumerate() {
            if !s.is_high && s.confirmed_at < idx {
                ref_low = Some((si, s.price));
            }
        }
        if let Some((ref_si, ref_price)) = ref_low {
            if c.low < ref_price && c.close > ref_price {
                let mut eq_low = false;
                for s in &swings[..ref_si] {
                    if !s.is_high && s.confirmed_at < idx && (s.price - ref_price).abs() <= tol {
                        eq_low = true;
                        break;
                    }
                }
                return Some(LiquiditySweep {
                    direction: DIR_BUY,
                    swept_level: ref_price,
                    sweep_candle_index: idx,
                    equal_pool: eq_low,
                });
            }
        }

        // BSL sweep (confirmed swing highs prior to idx)
        let mut ref_high: Option<(usize, f64)> = None;
        for (si, s) in swings.iter().enumerate() {
            if s.is_high && s.confirmed_at < idx {
                ref_high = Some((si, s.price));
            }
        }
        if let Some((ref_si, ref_price)) = ref_high {
            if c.high > ref_price && c.close < ref_price {
                let mut eq_high = false;
                for s in &swings[..ref_si] {
                    if s.is_high && s.confirmed_at < idx && (s.price - ref_price).abs() <= tol {
                        eq_high = true;
                        break;
                    }
                }
                return Some(LiquiditySweep {
                    direction: DIR_SELL,
                    swept_level: ref_price,
                    sweep_candle_index: idx,
                    equal_pool: eq_high,
                });
            }
        }
    }
    None
}

pub fn detect_order_block(
    candles: &[Candle],
    is_buy: bool,
    atr: f64,
    displacement_mult: f64,
    lookback: usize,
) -> Option<OrderBlock> {
    if candles.len() < 4 || atr <= 0.0 {
        return None;
    }
    let start = candles.len().saturating_sub(lookback).max(1);
    let min_body = atr * displacement_mult;
    for i in ((start + 1)..candles.len()).rev() {
        let c = candles[i];
        let body = (c.close - c.open).abs();
        if is_buy && c.close > c.open && body >= min_body {
            let low_j = i.saturating_sub(5);
            for j in (low_j..i).rev() {
                let prev = candles[j];
                if prev.close < prev.open {
                    return Some(OrderBlock {
                        direction: DIR_BUY,
                        index: j,
                        zone_low: prev.low,
                        zone_high: prev.open,
                    });
                }
            }
        } else if !is_buy && c.close < c.open && body >= min_body {
            let low_j = i.saturating_sub(5);
            for j in (low_j..i).rev() {
                let prev = candles[j];
                if prev.close > prev.open {
                    return Some(OrderBlock {
                        direction: DIR_SELL,
                        index: j,
                        zone_low: prev.open,
                        zone_high: prev.high,
                    });
                }
            }
        }
    }
    None
}

pub fn compute_dealing_range(candles: &[Candle], lookback: usize) -> Option<DealingRange> {
    if candles.len() < 5 {
        return None;
    }
    let start = candles.len().saturating_sub(lookback);
    let window = &candles[start..];
    let mut r_high = f64::NEG_INFINITY;
    let mut r_low = f64::INFINITY;
    for c in window {
        if c.high > r_high {
            r_high = c.high;
        }
        if c.low < r_low {
            r_low = c.low;
        }
    }
    if r_high <= r_low {
        return None;
    }
    let eq = (r_high + r_low) / 2.0;
    let last_close = candles[candles.len() - 1].close;
    let zone = if last_close < eq {
        ZONE_DISCOUNT
    } else if last_close > eq {
        ZONE_PREMIUM
    } else {
        ZONE_EQUILIBRIUM
    };
    Some(DealingRange {
        range_low: r_low,
        range_high: r_high,
        equilibrium: eq,
        current_zone: zone,
    })
}

pub fn detect_latest_fvg(
    candles: &[Candle],
    atr: f64,
    min_displacement_ratio: f64,
    lookback: usize,
) -> Option<FairValueGap> {
    if candles.len() < 3 || atr <= 0.0 {
        return None;
    }
    let start = candles.len().saturating_sub(lookback).max(2);
    for i in (start..candles.len()).rev() {
        let c0 = candles[i - 2];
        let c1 = candles[i - 1];
        let c2 = candles[i];
        let body1 = (c1.close - c1.open).abs();
        let disp_ratio = body1 / atr;

        if c2.low > c0.high && c1.close > c1.open && disp_ratio >= min_displacement_ratio {
            let gap_low = c0.high;
            let gap_high = c2.low;
            let mitigated = candles[(i + 1)..].iter().any(|c| c.low <= gap_low);
            if !mitigated {
                return Some(FairValueGap {
                    direction: DIR_BUY,
                    index: i - 1,
                    gap_low,
                    gap_high,
                    midpoint: (gap_low + gap_high) / 2.0,
                    displacement_ratio: round_py(disp_ratio, 2),
                });
            }
        }

        if c2.high < c0.low && c1.close < c1.open && disp_ratio >= min_displacement_ratio {
            let gap_low = c2.high;
            let gap_high = c0.low;
            let mitigated = candles[(i + 1)..].iter().any(|c| c.high >= gap_high);
            if !mitigated {
                return Some(FairValueGap {
                    direction: DIR_SELL,
                    index: i - 1,
                    gap_low,
                    gap_high,
                    midpoint: (gap_low + gap_high) / 2.0,
                    displacement_ratio: round_py(disp_ratio, 2),
                });
            }
        }
    }
    None
}

pub fn detect_cisd(candles: &[Candle], lookback: usize) -> Option<CisdSignal> {
    if candles.len() < 4 {
        return None;
    }
    let last_idx = candles.len() - 1;
    let last = candles[last_idx];

    if last.close > last.open {
        let mut j = last_idx as isize - 1;
        let mut found_bear = false;
        let mut first_bear_open: Option<f64> = None;
        let mut steps = 0usize;
        while j >= 0 && steps < lookback {
            let c = candles[j as usize];
            if c.close < c.open {
                found_bear = true;
                first_bear_open = Some(c.open);
                j -= 1;
                steps += 1;
            } else {
                if found_bear {
                    break;
                }
                j -= 1;
                steps += 1;
            }
        }
        if let Some(level) = first_bear_open {
            if found_bear && last.close > level {
                return Some(CisdSignal {
                    direction: DIR_BUY,
                    trigger_index: last_idx,
                    delivery_level: level,
                });
            }
        }
    }

    if last.close < last.open {
        let mut j = last_idx as isize - 1;
        let mut found_bull = false;
        let mut first_bull_open: Option<f64> = None;
        let mut steps = 0usize;
        while j >= 0 && steps < lookback {
            let c = candles[j as usize];
            if c.close > c.open {
                found_bull = true;
                first_bull_open = Some(c.open);
                j -= 1;
                steps += 1;
            } else {
                if found_bull {
                    break;
                }
                j -= 1;
                steps += 1;
            }
        }
        if let Some(level) = first_bull_open {
            if found_bull && last.close < level {
                return Some(CisdSignal {
                    direction: DIR_SELL,
                    trigger_index: last_idx,
                    delivery_level: level,
                });
            }
        }
    }

    None
}
