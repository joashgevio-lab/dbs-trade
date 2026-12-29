//! Modular SMC/ICT/CISD/FVG Strategy Evaluator (exact parity with Python `strategies/builder/engine.py`).

use crate::indicators::{
    active_sessions_mask, compute_adx, compute_atr, compute_ema_last, compute_rsi_candles,
    is_in_allowed_session,
};
use crate::smc::{
    analyze_market_structure, compute_dealing_range, detect_cisd, detect_latest_fvg,
    detect_liquidity_sweep, detect_order_block,
};
use crate::types::{
    round_py, Candle, DIR_BUY, DIR_NONE, DIR_SELL, MOD_CISD, MOD_DISPLACEMENT, MOD_FVG,
    MOD_LIQUIDITY_SWEEP, MOD_MARKET_STRUCTURE, MOD_MTF_ALIGNMENT, MOD_ORDER_BLOCK,
    MOD_PREMIUM_DISCOUNT, REJ_CONFLUENCE_BELOW_THRESHOLD, REJ_INSUFFICIENT_CANDLES,
    REJ_NO_DIRECTIONAL_CONFLUENCE, REJ_OPTIONAL_ADX_TOO_WEAK, REJ_OPTIONAL_EMA_FAILED,
    REJ_OPTIONAL_RSI_OVERBOUGHT, REJ_OPTIONAL_RSI_OVERSOLD, REJ_OUTSIDE_ALLOWED_SESSION,
    REJ_RR_BELOW_MINIMUM, REJ_SCORE_BELOW_THRESHOLD, REJ_SPREAD_EXCEEDS_LIMIT,
    REJ_ZERO_VOLATILITY_ATR, TREND_BEARISH, TREND_BULLISH, TREND_NEUTRAL, ZONE_DISCOUNT,
    ZONE_NONE, ZONE_PREMIUM,
};

#[derive(Clone, Copy, Debug)]
#[repr(C)]
pub struct CModeParams {
    pub active_modules_mask: u32,
    pub allowed_sessions_mask: u32,
    pub score_threshold: f64,
    pub confluence_threshold: u32,
    pub min_risk_reward: f64,
    pub atr_period: u32,
    pub atr_multiplier: f64,
    pub max_spread_points: f64,
    pub max_holding_minutes: i64,
    pub pending_order_expiry_minutes: i64,
    pub use_ema_filter: u8,
    pub use_rsi_filter: u8,
    pub use_adx_filter: u8,
    pub _pad: u8,
    pub ema_period: u32,
    pub rsi_period: u32,
    pub adx_period: u32,
    pub min_adx: f64,
    // Module weights indexed by module bit 0..7
    pub w_market_structure: f64,
    pub w_liquidity_sweep: f64,
    pub w_cisd: f64,
    pub w_fvg: f64,
    pub w_order_block: f64,
    pub w_premium_discount: f64,
    pub w_mtf_alignment: f64,
    pub w_displacement: f64,
}

#[derive(Clone, Copy, Debug)]
#[repr(C)]
pub struct CStrategyEval {
    pub valid: u8,
    pub direction: i32,
    pub htf_bias: i32,
    pub entry_trend: i32,
    pub bos_dir: i32,
    pub choch_dir: i32,
    pub mss_dir: i32,
    pub sweep_dir: i32,
    pub cisd_dir: i32,
    pub fvg_dir: i32,
    pub dealing_zone: i32,
    pub modules_triggered_mask: u32,
    pub rejection_mask: u32,
    pub active_sessions_mask: u32,
    pub triggered_count: u32,
    pub entry_price: f64,
    pub stop_loss_price: f64,
    pub take_profit_price: f64,
    pub risk_reward: f64,
    pub confluence_score: f64,
    pub atr: f64,
    pub spread_points: f64,
    pub has_prices: u8,
}

#[inline]
fn sum_module_weights(mask: u32, p: &CModeParams) -> f64 {
    let mut s = 0.0;
    if (mask & MOD_MARKET_STRUCTURE) != 0 {
        s += p.w_market_structure;
    }
    if (mask & MOD_LIQUIDITY_SWEEP) != 0 {
        s += p.w_liquidity_sweep;
    }
    if (mask & MOD_CISD) != 0 {
        s += p.w_cisd;
    }
    if (mask & MOD_FVG) != 0 {
        s += p.w_fvg;
    }
    if (mask & MOD_ORDER_BLOCK) != 0 {
        s += p.w_order_block;
    }
    if (mask & MOD_PREMIUM_DISCOUNT) != 0 {
        s += p.w_premium_discount;
    }
    if (mask & MOD_MTF_ALIGNMENT) != 0 {
        s += p.w_mtf_alignment;
    }
    if (mask & MOD_DISPLACEMENT) != 0 {
        s += p.w_displacement;
    }
    s
}

pub fn evaluate_strategy_setup_core(
    entry_candles: &[Candle],
    conf_candles: &[Candle],
    htf_candles: &[Candle],
    spread_override: Option<f64>,
    params: &CModeParams,
) -> CStrategyEval {
    if entry_candles.len() < 15 {
        return CStrategyEval {
            valid: 0,
            direction: DIR_NONE,
            htf_bias: TREND_NEUTRAL,
            entry_trend: TREND_NEUTRAL,
            bos_dir: DIR_NONE,
            choch_dir: DIR_NONE,
            mss_dir: DIR_NONE,
            sweep_dir: DIR_NONE,
            cisd_dir: DIR_NONE,
            fvg_dir: DIR_NONE,
            dealing_zone: ZONE_NONE,
            modules_triggered_mask: 0,
            rejection_mask: REJ_INSUFFICIENT_CANDLES,
            active_sessions_mask: 0,
            triggered_count: 0,
            entry_price: f64::NAN,
            stop_loss_price: f64::NAN,
            take_profit_price: f64::NAN,
            risk_reward: f64::NAN,
            confluence_score: 0.0,
            atr: 0.0,
            spread_points: spread_override.unwrap_or(0.0),
            has_prices: 0,
        };
    }

    let last_bar = entry_candles[entry_candles.len() - 1];
    let spread = spread_override.unwrap_or(last_bar.spread);
    let sess_mask = active_sessions_mask(last_bar.ts_sec);
    let mut rej_mask = 0u32;

    if spread > params.max_spread_points {
        rej_mask |= REJ_SPREAD_EXCEEDS_LIMIT;
    }
    if !is_in_allowed_session(last_bar.ts_sec, params.allowed_sessions_mask) {
        rej_mask |= REJ_OUTSIDE_ALLOWED_SESSION;
    }

    let atr = compute_atr(entry_candles, params.atr_period as usize);
    if atr <= 0.0 {
        rej_mask |= REJ_ZERO_VOLATILITY_ATR;
    }

    let entry_struct = analyze_market_structure(entry_candles, 2, 2);
    let conf_struct = if conf_candles.len() >= 10 {
        Some(analyze_market_structure(conf_candles, 2, 2))
    } else {
        None
    };
    let htf_struct = if htf_candles.len() >= 10 {
        Some(analyze_market_structure(htf_candles, 2, 2))
    } else {
        None
    };

    let htf_bias = if let Some(ref hs) = htf_struct {
        hs.trend
    } else if let Some(ref cs) = conf_struct {
        cs.trend
    } else {
        entry_struct.trend
    };

    let sweep = detect_liquidity_sweep(entry_candles, &entry_struct.swings, 0.15, atr, 5);
    let cisd = detect_cisd(entry_candles, 8);
    let fvg = detect_latest_fvg(entry_candles, atr, 0.8, 12);
    let dr = compute_dealing_range(entry_candles, 30);

    let active = params.active_modules_mask;
    let mut buy_mask = 0u32;
    let mut sell_mask = 0u32;

    if (active & MOD_MARKET_STRUCTURE) != 0 {
        if entry_struct.bos_direction == DIR_BUY
            || entry_struct.choch_direction == DIR_BUY
            || entry_struct.mss_direction == DIR_BUY
        {
            buy_mask |= MOD_MARKET_STRUCTURE;
        }
        if entry_struct.bos_direction == DIR_SELL
            || entry_struct.choch_direction == DIR_SELL
            || entry_struct.mss_direction == DIR_SELL
        {
            sell_mask |= MOD_MARKET_STRUCTURE;
        }
    }

    if (active & MOD_LIQUIDITY_SWEEP) != 0 {
        if let Some(sw) = sweep {
            if sw.direction == DIR_BUY {
                buy_mask |= MOD_LIQUIDITY_SWEEP;
            } else if sw.direction == DIR_SELL {
                sell_mask |= MOD_LIQUIDITY_SWEEP;
            }
        }
    }

    if (active & MOD_CISD) != 0 {
        if let Some(ci) = cisd {
            if ci.direction == DIR_BUY {
                buy_mask |= MOD_CISD;
            } else if ci.direction == DIR_SELL {
                sell_mask |= MOD_CISD;
            }
        }
    }

    if (active & MOD_FVG) != 0 {
        if let Some(fg) = fvg {
            if fg.direction == DIR_BUY {
                buy_mask |= MOD_FVG;
                if (active & MOD_DISPLACEMENT) != 0 && fg.displacement_ratio >= 1.0 {
                    buy_mask |= MOD_DISPLACEMENT;
                }
            } else if fg.direction == DIR_SELL {
                sell_mask |= MOD_FVG;
                if (active & MOD_DISPLACEMENT) != 0 && fg.displacement_ratio >= 1.0 {
                    sell_mask |= MOD_DISPLACEMENT;
                }
            }
        }
    }

    let ob_buy = if (active & MOD_ORDER_BLOCK) != 0 {
        detect_order_block(entry_candles, true, atr, 1.1, 12)
    } else {
        None
    };
    let ob_sell = if (active & MOD_ORDER_BLOCK) != 0 {
        detect_order_block(entry_candles, false, atr, 1.1, 12)
    } else {
        None
    };
    if ob_buy.is_some() {
        buy_mask |= MOD_ORDER_BLOCK;
    }
    if ob_sell.is_some() {
        sell_mask |= MOD_ORDER_BLOCK;
    }

    if (active & MOD_PREMIUM_DISCOUNT) != 0 {
        if let Some(d) = dr {
            if d.current_zone == ZONE_DISCOUNT {
                buy_mask |= MOD_PREMIUM_DISCOUNT;
            } else if d.current_zone == ZONE_PREMIUM {
                sell_mask |= MOD_PREMIUM_DISCOUNT;
            }
        }
    }

    if (active & MOD_MTF_ALIGNMENT) != 0 {
        let conf_ok_bull = conf_struct
            .as_ref()
            .map_or(true, |c| c.trend == TREND_BULLISH || c.trend == TREND_NEUTRAL);
        let conf_ok_bear = conf_struct
            .as_ref()
            .map_or(true, |c| c.trend == TREND_BEARISH || c.trend == TREND_NEUTRAL);
        if htf_bias == TREND_BULLISH && conf_ok_bull {
            buy_mask |= MOD_MTF_ALIGNMENT;
        } else if htf_bias == TREND_BEARISH && conf_ok_bear {
            sell_mask |= MOD_MTF_ALIGNMENT;
        }
    }

    let buy_score = sum_module_weights(buy_mask, params);
    let sell_score = sum_module_weights(sell_mask, params);

    let (direction, triggered_mask, score) = if buy_score == 0.0 && sell_score == 0.0 {
        rej_mask |= REJ_NO_DIRECTIONAL_CONFLUENCE;
        (DIR_NONE, 0u32, 0.0)
    } else if buy_score >= sell_score {
        (DIR_BUY, buy_mask, buy_score)
    } else {
        (DIR_SELL, sell_mask, sell_score)
    };

    if direction != DIR_NONE {
        if params.use_ema_filter != 0 {
            if let Some(ema_last) = compute_ema_last(entry_candles, params.ema_period as usize) {
                if (direction == DIR_BUY && last_bar.close < ema_last)
                    || (direction == DIR_SELL && last_bar.close > ema_last)
                {
                    rej_mask |= REJ_OPTIONAL_EMA_FAILED;
                }
            }
        }
        if params.use_rsi_filter != 0 {
            if let Some(rsi) = compute_rsi_candles(entry_candles, params.rsi_period as usize) {
                if direction == DIR_BUY && rsi > 72.0 {
                    rej_mask |= REJ_OPTIONAL_RSI_OVERBOUGHT;
                } else if direction == DIR_SELL && rsi < 28.0 {
                    rej_mask |= REJ_OPTIONAL_RSI_OVERSOLD;
                }
            }
        }
        if params.use_adx_filter != 0 {
            if let Some((adx, _, _)) = compute_adx(entry_candles, params.adx_period as usize) {
                if adx < params.min_adx {
                    rej_mask |= REJ_OPTIONAL_ADX_TOO_WEAK;
                }
            }
        }
    }

    let trig_count = triggered_mask.count_ones();
    if trig_count < params.confluence_threshold {
        rej_mask |= REJ_CONFLUENCE_BELOW_THRESHOLD;
    }
    if score < params.score_threshold {
        rej_mask |= REJ_SCORE_BELOW_THRESHOLD;
    }

    let mut entry_price = f64::NAN;
    let mut sl_price = f64::NAN;
    let mut tp_price = f64::NAN;
    let mut rr = f64::NAN;
    let mut has_prices = 0u8;

    if direction == DIR_BUY && atr > 0.0 {
        let mut raw_entry = last_bar.close - (0.35 * atr);
        if let Some(fg) = fvg {
            if fg.direction == DIR_BUY && fg.midpoint < last_bar.close {
                raw_entry = fg.midpoint;
            } else if let Some(ob) = ob_buy {
                if ob.zone_high < last_bar.close {
                    raw_entry = ob.zone_high;
                }
            }
        } else if let Some(ob) = ob_buy {
            if ob.zone_high < last_bar.close {
                raw_entry = ob.zone_high;
            }
        }
        let ep = round_py(raw_entry.min(last_bar.close - (atr * 0.15).max(0.05)), 5);
        let swing_floor = entry_struct
            .last_swing_low
            .map_or(ep - atr, |s| s.price);
        let candidate_sl = swing_floor.min(ep - atr * 0.5) - (atr * params.atr_multiplier * 0.4);
        let sl = round_py(candidate_sl.min(ep - (atr * 0.4).max(0.1)), 5);
        let risk_dist = ep - sl;
        let tp = round_py(ep + risk_dist * params.min_risk_reward.max(2.0), 5);
        entry_price = ep;
        sl_price = sl;
        tp_price = tp;
        has_prices = 1;
        if risk_dist > 0.0 {
            rr = round_py((tp - ep) / risk_dist, 3);
        }
    } else if direction == DIR_SELL && atr > 0.0 {
        let mut raw_entry = last_bar.close + (0.35 * atr);
        if let Some(fg) = fvg {
            if fg.direction == DIR_SELL && fg.midpoint > last_bar.close {
                raw_entry = fg.midpoint;
            } else if let Some(ob) = ob_sell {
                if ob.zone_low > last_bar.close {
                    raw_entry = ob.zone_low;
                }
            }
        } else if let Some(ob) = ob_sell {
            if ob.zone_low > last_bar.close {
                raw_entry = ob.zone_low;
            }
        }
        let ep = round_py(raw_entry.max(last_bar.close + (atr * 0.15).max(0.05)), 5);
        let swing_ceil = entry_struct
            .last_swing_high
            .map_or(ep + atr, |s| s.price);
        let candidate_sl = swing_ceil.max(ep + atr * 0.5) + (atr * params.atr_multiplier * 0.4);
        let sl = round_py(candidate_sl.max(ep + (atr * 0.4).max(0.1)), 5);
        let risk_dist = sl - ep;
        let tp = round_py(ep - risk_dist * params.min_risk_reward.max(2.0), 5);
        entry_price = ep;
        sl_price = sl;
        tp_price = tp;
        has_prices = 1;
        if risk_dist > 0.0 {
            rr = round_py((ep - tp) / risk_dist, 3);
        }
    }

    if rr.is_nan() || rr < params.min_risk_reward {
        rej_mask |= REJ_RR_BELOW_MINIMUM;
    }

    let valid = if rej_mask == 0 && (direction == DIR_BUY || direction == DIR_SELL) {
        1u8
    } else {
        0u8
    };

    CStrategyEval {
        valid,
        direction,
        htf_bias,
        entry_trend: entry_struct.trend,
        bos_dir: entry_struct.bos_direction,
        choch_dir: entry_struct.choch_direction,
        mss_dir: entry_struct.mss_direction,
        sweep_dir: sweep.map_or(DIR_NONE, |s| s.direction),
        cisd_dir: cisd.map_or(DIR_NONE, |c| c.direction),
        fvg_dir: fvg.map_or(DIR_NONE, |f| f.direction),
        dealing_zone: dr.map_or(ZONE_NONE, |d| d.current_zone),
        modules_triggered_mask: triggered_mask,
        rejection_mask: rej_mask,
        active_sessions_mask: sess_mask,
        triggered_count: trig_count,
        entry_price,
        stop_loss_price: sl_price,
        take_profit_price: tp_price,
        risk_reward: rr,
        confluence_score: round_py(score, 2),
        atr: round_py(atr, 5),
        spread_points: spread,
        has_prices,
    }
}
