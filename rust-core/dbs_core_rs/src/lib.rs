//! C ABI FFI Exports for DBS TRADE v2.2.0 Native Rust Core (`libdbs_core_rs.so`).
//!
//! Every `extern "C"` entrypoint wraps execution in `std::panic::catch_unwind`
//! so a panic can never unwind across FFI into the Python/FastAPI process.

pub mod backtest;
pub mod indicators;
pub mod smc;
pub mod strategy;
pub mod types;

use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice;

use backtest::{
    run_backtest_core, BacktestOutput, CBacktestSummary, CBacktestTrade, CBrokerSpec, CEquityPoint,
};
use indicators::{compute_adx, compute_atr, compute_ema, compute_rsi_closes};
use smc::analyze_market_structure;
use strategy::{evaluate_strategy_setup_core, CModeParams, CStrategyEval};
use types::Candle;

pub const DBS_CORE_ABI_VERSION: u32 = 1;
pub const MAX_CANDLES: usize = 200_000;

#[derive(Clone, Copy)]
#[repr(C)]
pub struct CSwingPoint {
    pub index: u32,
    pub price: f64,
    pub is_high: u8,
    pub confirmed_at: u32,
}

#[repr(C)]
pub struct CStructureOut {
    pub trend: i32,
    pub bos_direction: i32,
    pub choch_direction: i32,
    pub mss_direction: i32,
    pub has_last_sh: u8,
    pub last_sh: CSwingPoint,
    pub has_last_sl: u8,
    pub last_sl: CSwingPoint,
    pub swings_count: u32,
}

pub struct CBacktestHandle {
    output: BacktestOutput,
}

unsafe fn build_candles_from_ptrs(
    n: usize,
    ts: *const i64,
    open: *const f64,
    high: *const f64,
    low: *const f64,
    close: *const f64,
    spread: *const f64,
) -> Option<Vec<Candle>> {
    if n == 0 {
        return Some(Vec::new());
    }
    if n > MAX_CANDLES || open.is_null() || high.is_null() || low.is_null() || close.is_null() {
        return None;
    }
    let o_s = slice::from_raw_parts(open, n);
    let h_s = slice::from_raw_parts(high, n);
    let l_s = slice::from_raw_parts(low, n);
    let c_s = slice::from_raw_parts(close, n);
    let ts_s = if ts.is_null() {
        None
    } else {
        Some(slice::from_raw_parts(ts, n))
    };
    let sp_s = if spread.is_null() {
        None
    } else {
        Some(slice::from_raw_parts(spread, n))
    };

    let mut out = Vec::new();
    if out.try_reserve_exact(n).is_err() {
        return None;
    }
    for i in 0..n {
        let o = o_s[i];
        let h = h_s[i];
        let l = l_s[i];
        let c = c_s[i];
        let sp = sp_s.map_or(0.0, |s| s[i]);
        if !(o.is_finite() && h.is_finite() && l.is_finite() && c.is_finite() && sp.is_finite()) {
            return None;
        }
        out.push(Candle {
            ts_sec: ts_s.map_or(0, |s| s[i]),
            open: o,
            high: h,
            low: l,
            close: c,
            spread: sp,
        });
    }
    Some(out)
}

#[no_mangle]
pub extern "C" fn dbs_core_abi_version() -> u32 {
    DBS_CORE_ABI_VERSION
}

#[no_mangle]
pub unsafe extern "C" fn dbs_compute_atr(
    n: usize,
    high: *const f64,
    low: *const f64,
    close: *const f64,
    period: u32,
) -> f64 {
    catch_unwind(AssertUnwindSafe(|| {
        if n < 2 || period == 0 || high.is_null() || low.is_null() || close.is_null() {
            return 0.0;
        }
        let Some(candles) = build_candles_from_ptrs(n, std::ptr::null(), close, high, low, close, std::ptr::null()) else {
            return 0.0;
        };
        compute_atr(&candles, period as usize)
    }))
    .unwrap_or(0.0)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_compute_ema(
    n: usize,
    values: *const f64,
    period: u32,
    out_buf: *mut f64,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if n == 0 || n > MAX_CANDLES || values.is_null() || out_buf.is_null() || period == 0 {
            return -1;
        }
        let vals = slice::from_raw_parts(values, n);
        if vals.iter().any(|v| !v.is_finite()) {
            return -1;
        }
        let ema = compute_ema(vals, period as usize);
        let dst = slice::from_raw_parts_mut(out_buf, n);
        dst.copy_from_slice(&ema);
        0
    }))
    .unwrap_or(-1)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_compute_rsi(n: usize, closes: *const f64, period: u32) -> f64 {
    catch_unwind(AssertUnwindSafe(|| {
        if n == 0 || n > MAX_CANDLES || closes.is_null() || period == 0 {
            return f64::NAN;
        }
        let vals = slice::from_raw_parts(closes, n);
        if vals.iter().any(|v| !v.is_finite()) {
            return f64::NAN;
        }
        compute_rsi_closes(vals, period as usize).unwrap_or(f64::NAN)
    }))
    .unwrap_or(f64::NAN)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_compute_adx(
    n: usize,
    high: *const f64,
    low: *const f64,
    close: *const f64,
    period: u32,
    out_adx: *mut f64,
    out_plus_di: *mut f64,
    out_minus_di: *mut f64,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if n == 0
            || period == 0
            || high.is_null()
            || low.is_null()
            || close.is_null()
            || out_adx.is_null()
            || out_plus_di.is_null()
            || out_minus_di.is_null()
        {
            return 0;
        }
        let Some(candles) = build_candles_from_ptrs(n, std::ptr::null(), close, high, low, close, std::ptr::null()) else {
            return 0;
        };
        if let Some((adx, pdi, mdi)) = compute_adx(&candles, period as usize) {
            *out_adx = adx;
            *out_plus_di = pdi;
            *out_minus_di = mdi;
            1
        } else {
            0
        }
    }))
    .unwrap_or(0)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_analyze_structure(
    n: usize,
    high: *const f64,
    low: *const f64,
    close: *const f64,
    left: u32,
    right: u32,
    out_struct: *mut CStructureOut,
    swings_buf: *mut CSwingPoint,
    swings_cap: usize,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if out_struct.is_null() {
            return -1;
        }
        let candles = if n > 0 {
            let Some(c) = build_candles_from_ptrs(n, std::ptr::null(), close, high, low, close, std::ptr::null()) else {
                return -1;
            };
            c
        } else {
            Vec::new()
        };
        let st = analyze_market_structure(&candles, left as usize, right as usize);
        let copy_n = if swings_buf.is_null() {
            0
        } else {
            st.swings.len().min(swings_cap)
        };
        if copy_n > 0 {
            let dst = slice::from_raw_parts_mut(swings_buf, copy_n);
            for (idx, sp) in st.swings.iter().take(copy_n).enumerate() {
                dst[idx] = CSwingPoint {
                    index: sp.index as u32,
                    price: sp.price,
                    is_high: u8::from(sp.is_high),
                    confirmed_at: sp.confirmed_at as u32,
                };
            }
        }
        let empty_sp = CSwingPoint {
            index: 0,
            price: 0.0,
            is_high: 0,
            confirmed_at: 0,
        };
        *out_struct = CStructureOut {
            trend: st.trend,
            bos_direction: st.bos_direction,
            choch_direction: st.choch_direction,
            mss_direction: st.mss_direction,
            has_last_sh: u8::from(st.last_swing_high.is_some()),
            last_sh: st.last_swing_high.map_or(empty_sp, |s| CSwingPoint {
                index: s.index as u32,
                price: s.price,
                is_high: 1,
                confirmed_at: s.confirmed_at as u32,
            }),
            has_last_sl: u8::from(st.last_swing_low.is_some()),
            last_sl: st.last_swing_low.map_or(
                CSwingPoint {
                    index: 0,
                    price: 0.0,
                    is_high: 0,
                    confirmed_at: 0,
                },
                |s| CSwingPoint {
                    index: s.index as u32,
                    price: s.price,
                    is_high: 0,
                    confirmed_at: s.confirmed_at as u32,
                },
            ),
            // RST-003: Always report exact copied count (<= swings_cap) to prevent FFI buffer over-read
            swings_count: copy_n as u32,
        };
        0
    }))
    .unwrap_or(-1)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_evaluate_strategy(
    n_entry: usize,
    e_ts: *const i64,
    e_o: *const f64,
    e_h: *const f64,
    e_l: *const f64,
    e_c: *const f64,
    e_sp: *const f64,
    n_conf: usize,
    c_h: *const f64,
    c_l: *const f64,
    c_c: *const f64,
    n_htf: usize,
    h_h: *const f64,
    h_l: *const f64,
    h_c: *const f64,
    has_spread_override: u8,
    spread_override: f64,
    params: *const CModeParams,
    out_eval: *mut CStrategyEval,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if params.is_null() || out_eval.is_null() {
            return -1;
        }
        if has_spread_override != 0 && !spread_override.is_finite() {
            return -1;
        }
        let Some(entry) = build_candles_from_ptrs(n_entry, e_ts, e_o, e_h, e_l, e_c, e_sp) else {
            return -1;
        };
        let conf = if n_conf > 0 {
            let Some(c) = build_candles_from_ptrs(n_conf, std::ptr::null(), c_c, c_h, c_l, c_c, std::ptr::null()) else {
                return -1;
            };
            c
        } else {
            Vec::new()
        };
        let htf = if n_htf > 0 {
            let Some(c) = build_candles_from_ptrs(n_htf, std::ptr::null(), h_c, h_h, h_l, h_c, std::ptr::null()) else {
                return -1;
            };
            c
        } else {
            Vec::new()
        };
        let sp_ov = if has_spread_override != 0 {
            Some(spread_override)
        } else {
            None
        };
        *out_eval = evaluate_strategy_setup_core(&entry, &conf, &htf, sp_ov, &*params);
        0
    }))
    .unwrap_or(-1)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_run_backtest(
    n: usize,
    ts: *const i64,
    open: *const f64,
    high: *const f64,
    low: *const f64,
    close: *const f64,
    spread: *const f64,
    params: *const CModeParams,
    spec: *const CBrokerSpec,
    initial_balance: f64,
    lot_size: f64,
) -> *mut CBacktestHandle {
    catch_unwind(AssertUnwindSafe(|| {
        if params.is_null() || spec.is_null() {
            return std::ptr::null_mut();
        }
        let Some(candles) = build_candles_from_ptrs(n, ts, open, high, low, close, spread) else {
            return std::ptr::null_mut();
        };
        let output = run_backtest_core(&candles, &*params, &*spec, initial_balance, lot_size);
        Box::into_raw(Box::new(CBacktestHandle { output }))
    }))
    .unwrap_or(std::ptr::null_mut())
}

#[no_mangle]
pub unsafe extern "C" fn dbs_backtest_get_summary(
    handle: *const CBacktestHandle,
    out_summary: *mut CBacktestSummary,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() || out_summary.is_null() {
            return -1;
        }
        *out_summary = (*handle).output.summary;
        0
    }))
    .unwrap_or(-1)
}

#[no_mangle]
pub unsafe extern "C" fn dbs_backtest_trades_ptr(
    handle: *const CBacktestHandle,
    out_len: *mut usize,
) -> *const CBacktestTrade {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() || out_len.is_null() {
            return std::ptr::null();
        }
        let trades = &(*handle).output.trades;
        *out_len = trades.len();
        if trades.is_empty() {
            std::ptr::null()
        } else {
            trades.as_ptr()
        }
    }))
    .unwrap_or(std::ptr::null())
}

#[no_mangle]
pub unsafe extern "C" fn dbs_backtest_equity_ptr(
    handle: *const CBacktestHandle,
    out_len: *mut usize,
) -> *const CEquityPoint {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() || out_len.is_null() {
            return std::ptr::null();
        }
        let eq = &(*handle).output.equity_curve;
        *out_len = eq.len();
        if eq.is_empty() {
            std::ptr::null()
        } else {
            eq.as_ptr()
        }
    }))
    .unwrap_or(std::ptr::null())
}

#[no_mangle]
pub unsafe extern "C" fn dbs_free_backtest(handle: *mut CBacktestHandle) {
    let _ = catch_unwind(AssertUnwindSafe(|| {
        if !handle.is_null() {
            let _ = Box::from_raw(handle);
        }
    }));
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::types::{
        MOD_CISD, MOD_DISPLACEMENT, MOD_FVG, MOD_LIQUIDITY_SWEEP, MOD_MARKET_STRUCTURE,
        MOD_MTF_ALIGNMENT, MOD_ORDER_BLOCK, MOD_PREMIUM_DISCOUNT, SESS_LONDON, SESS_NEW_YORK,
        SESS_OVERLAP,
    };

    fn synth_candles(count: usize) -> Vec<Candle> {
        let mut out = Vec::with_capacity(count);
        let mut price: f64 = 3600.0;
        let base_ts = 1_766_916_000_i64; // 10:00 UTC (London)
        for i in 0..count {
            let phase = i % 16;
            let delta = match phase {
                0..=5 => 1.8,
                6..=9 => -2.2,
                10 => -3.5,
                11 => 5.5,
                12..=15 => 2.1,
                _ => 0.5,
            };
            let o = price;
            let c = price + delta;
            let h = o.max(c) + 1.2;
            let l = o.min(c) - 1.1;
            out.push(Candle {
                ts_sec: base_ts + (i as i64) * 900,
                open: o,
                high: h,
                low: l,
                close: c,
                spread: 15.0,
            });
            price = c;
        }
        out
    }

    #[test]
    fn test_indicators_and_backtest_core() {
        let candles = synth_candles(250);
        let atr = compute_atr(&candles, 14);
        assert!(atr > 0.0);

        let closes: Vec<f64> = candles.iter().map(|c| c.close).collect();
        let ema = compute_ema(&closes, 20);
        assert_eq!(ema.len(), candles.len());
        assert!(compute_rsi_closes(&closes, 14).is_some());
        assert!(compute_adx(&candles, 14).is_some());

        let params = CModeParams {
            active_modules_mask: MOD_MARKET_STRUCTURE
                | MOD_LIQUIDITY_SWEEP
                | MOD_CISD
                | MOD_FVG
                | MOD_ORDER_BLOCK
                | MOD_PREMIUM_DISCOUNT
                | MOD_MTF_ALIGNMENT
                | MOD_DISPLACEMENT,
            allowed_sessions_mask: SESS_LONDON | SESS_NEW_YORK | SESS_OVERLAP,
            score_threshold: 45.0,
            confluence_threshold: 2,
            min_risk_reward: 2.0,
            atr_period: 14,
            atr_multiplier: 1.0,
            max_spread_points: 30.0,
            max_holding_minutes: 360,
            pending_order_expiry_minutes: 90,
            use_ema_filter: 0,
            use_rsi_filter: 0,
            use_adx_filter: 0,
            _pad: 0,
            ema_period: 50,
            rsi_period: 14,
            adx_period: 14,
            min_adx: 18.0,
            w_market_structure: 25.0,
            w_liquidity_sweep: 25.0,
            w_cisd: 20.0,
            w_fvg: 15.0,
            w_order_block: 10.0,
            w_premium_discount: 10.0,
            w_mtf_alignment: 15.0,
            w_displacement: 10.0,
        };
        let spec = CBrokerSpec {
            point: 0.01,
            tick_size: 0.01,
            tick_value: 1.0,
            commission_per_lot_roundtrip: 7.0,
            swap_per_night_per_lot: -3.5,
            slippage_points: 2.0,
            execution_delay_bars: 1,
        };
        let bt = run_backtest_core(&candles, &params, &spec, 10_000.0, 0.10);
        assert!(bt.summary.initial_balance == 10_000.0);
        assert!(bt.summary.max_drawdown_pct >= 0.0);
    }

    #[test]
    fn test_ffi_boundary_safety_rst002_rst003() {
        let candles = synth_candles(120);
        let highs: Vec<f64> = candles.iter().map(|c| c.high).collect();
        let lows: Vec<f64> = candles.iter().map(|c| c.low).collect();
        let closes: Vec<f64> = candles.iter().map(|c| c.close).collect();

        // RST-003: swings_cap smaller than total swings reports exact copied count (<= cap)
        let mut out_st = CStructureOut {
            trend: 0,
            bos_direction: 0,
            choch_direction: 0,
            mss_direction: 0,
            has_last_sh: 0,
            last_sh: CSwingPoint { index: 0, price: 0.0, is_high: 0, confirmed_at: 0 },
            has_last_sl: 0,
            last_sl: CSwingPoint { index: 0, price: 0.0, is_high: 0, confirmed_at: 0 },
            swings_count: 999,
        };
        let mut small_buf = [CSwingPoint { index: 0, price: 0.0, is_high: 0, confirmed_at: 0 }; 2];
        let rc = unsafe {
            dbs_analyze_structure(
                candles.len(),
                highs.as_ptr(),
                lows.as_ptr(),
                closes.as_ptr(),
                2,
                2,
                &mut out_st,
                small_buf.as_mut_ptr(),
                small_buf.len(),
            )
        };
        assert_eq!(rc, 0);
        assert!(out_st.swings_count <= 2);

        // RST-002: Reject NaN / Inf inputs across FFI safely
        let bad = [1.0, f64::NAN, 3.0];
        let mut ema_out = [0.0; 3];
        assert_eq!(unsafe { dbs_compute_ema(3, bad.as_ptr(), 2, ema_out.as_mut_ptr()) }, -1);
        assert!(unsafe { dbs_compute_rsi(3, bad.as_ptr(), 2) }.is_nan());
        assert_eq!(
            unsafe {
                dbs_analyze_structure(
                    3,
                    bad.as_ptr(),
                    bad.as_ptr(),
                    bad.as_ptr(),
                    1,
                    1,
                    &mut out_st,
                    small_buf.as_mut_ptr(),
                    2,
                )
            },
            -1
        );

        // RST-002: Reject n > MAX_CANDLES without OOM
        assert_eq!(
            unsafe { dbs_compute_ema(MAX_CANDLES + 1, bad.as_ptr(), 2, ema_out.as_mut_ptr()) },
            -1
        );

        // RST-003: Null pointers & empty backtest vectors return null (never dangling)
        let mut len_out: usize = 99;
        assert!(unsafe { dbs_backtest_trades_ptr(std::ptr::null(), &mut len_out) }.is_null());
        assert!(unsafe { dbs_backtest_equity_ptr(std::ptr::null(), &mut len_out) }.is_null());
        unsafe { dbs_free_backtest(std::ptr::null_mut()) };
    }
}
