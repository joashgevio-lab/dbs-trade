//! Zero-lookahead Walk-Forward Backtest Engine in Native Rust (exact parity with Python `backtest/engine.py`).

use crate::strategy::{evaluate_strategy_setup_core, CModeParams};
use crate::types::{
    round_py, Candle, DIR_BUY, EXIT_MAX_HOLDING, EXIT_SL_HIT, EXIT_TP_HIT,
};

#[derive(Clone, Copy, Debug)]
#[repr(C)]
pub struct CBrokerSpec {
    pub point: f64,
    pub tick_size: f64,
    pub tick_value: f64,
    pub commission_per_lot_roundtrip: f64,
    pub swap_per_night_per_lot: f64,
    pub slippage_points: f64,
    pub execution_delay_bars: u32,
}

#[derive(Clone, Copy, Debug)]
#[repr(C)]
pub struct CBacktestTrade {
    pub entry_bar_index: u32,
    pub exit_bar_index: u32,
    pub direction: i32,
    pub exit_reason: i32,
    pub entry_ts_sec: i64,
    pub exit_ts_sec: i64,
    pub entry_price: f64,
    pub exit_price: f64,
    pub stop_loss: f64,
    pub take_profit: f64,
    pub gross_pnl: f64,
    pub commission: f64,
    pub swap: f64,
    pub net_pnl: f64,
    pub r_multiple: f64,
}

#[derive(Clone, Copy, Debug)]
#[repr(C)]
pub struct CEquityPoint {
    pub ts_sec: i64,
    pub balance: f64,
}

#[derive(Clone, Copy, Debug)]
#[repr(C)]
pub struct CBacktestSummary {
    pub initial_balance: f64,
    pub final_balance: f64,
    pub net_profit: f64,
    pub total_trades: u32,
    pub wins: u32,
    pub losses: u32,
    pub win_rate_pct: f64,
    pub profit_factor: f64,
    pub expectancy: f64,
    pub average_r: f64,
    pub max_drawdown_pct: f64,
    pub pending_expired_count: u32,
}

pub struct BacktestOutput {
    pub summary: CBacktestSummary,
    pub trades: Vec<CBacktestTrade>,
    pub equity_curve: Vec<CEquityPoint>,
}

struct PendingState {
    direction: i32,
    entry_price: f64,
    sl: f64,
    tp: f64,
    active_from_bar: usize,
    expires_at_sec: i64,
}

struct PositionState {
    direction: i32,
    entry_price: f64,
    sl: f64,
    tp: f64,
    entry_ts_sec: i64,
    entry_bar_index: usize,
}

pub fn run_backtest_core(
    candles: &[Candle],
    params: &CModeParams,
    spec: &CBrokerSpec,
    initial_balance: f64,
    lot_size: f64,
) -> BacktestOutput {
    let mut balance = if initial_balance.is_finite() && initial_balance > 0.0 {
        initial_balance
    } else {
        0.0
    };
    let mut peak_balance = balance;
    let mut max_dd_pct = 0.0_f64;

    let mut trades: Vec<CBacktestTrade> = Vec::new();
    let mut equity_curve: Vec<CEquityPoint> = Vec::new();
    let mut pending_expired: u32 = 0;

    if balance <= 0.0
        || !(lot_size.is_finite() && lot_size > 0.0)
        || !(spec.point.is_finite() && spec.point > 0.0)
        || !(spec.tick_size.is_finite() && spec.tick_size > 0.0)
        || !(spec.tick_value.is_finite() && spec.tick_value > 0.0)
    {
        return BacktestOutput {
            summary: CBacktestSummary {
                initial_balance: round_py(balance, 2),
                final_balance: round_py(balance, 2),
                net_profit: 0.0,
                total_trades: 0,
                wins: 0,
                losses: 0,
                win_rate_pct: 0.0,
                profit_factor: 0.0,
                expectancy: 0.0,
                average_r: 0.0,
                max_drawdown_pct: 0.0,
                pending_expired_count: 0,
            },
            trades,
            equity_curve,
        };
    }

    let mut active_pending: Option<PendingState> = None;
    let mut active_position: Option<PositionState> = None;

    let price_to_usd_per_lot = spec.tick_value / spec.tick_size.max(1e-9);
    let slippage_price = spec.slippage_points * spec.point;
    let delay_bars = (spec.execution_delay_bars as usize).max(1);
    let expiry_secs = params.pending_order_expiry_minutes * 60;

    for i in 0..candles.len() {
        let bar = candles[i];
        let spread_price = bar.spread * spec.point;

        // 1. Manage active position (conservative: SL evaluated before TP if both touched on same bar)
        if let Some(pos) = active_position.as_ref() {
            let mut exit_price: Option<f64> = None;
            let mut exit_reason: i32 = 0;

            if pos.direction == DIR_BUY {
                if bar.low <= pos.sl {
                    exit_price = Some(pos.sl - slippage_price);
                    exit_reason = EXIT_SL_HIT;
                } else if bar.high >= pos.tp {
                    exit_price = Some(pos.tp);
                    exit_reason = EXIT_TP_HIT;
                }
            } else if bar.high + spread_price >= pos.sl {
                exit_price = Some(pos.sl + slippage_price);
                exit_reason = EXIT_SL_HIT;
            } else if bar.low + spread_price <= pos.tp {
                exit_price = Some(pos.tp);
                exit_reason = EXIT_TP_HIT;
            }

            let held_minutes = (bar.ts_sec - pos.entry_ts_sec) as f64 / 60.0;
            if exit_reason == 0 && held_minutes >= params.max_holding_minutes as f64 {
                exit_price = Some(bar.close);
                exit_reason = EXIT_MAX_HOLDING;
            }

            if exit_reason != 0 {
                if let Some(ep) = exit_price {
                    let nights = (bar.ts_sec.div_euclid(86_400) - pos.entry_ts_sec.div_euclid(86_400)).max(0);
                    let swap_cost = (nights as f64) * spec.swap_per_night_per_lot * lot_size;
                    let comm_cost = spec.commission_per_lot_roundtrip * lot_size;
                    let diff = if pos.direction == DIR_BUY {
                        ep - pos.entry_price
                    } else {
                        pos.entry_price - ep
                    };
                    let gross = diff * price_to_usd_per_lot * lot_size;
                    let net = gross - comm_cost + swap_cost;
                    let risk_dist = (pos.entry_price - pos.sl).abs();
                    let r_mult = if risk_dist > 0.0 { diff / risk_dist } else { 0.0 };

                    balance += net;
                    if balance > peak_balance {
                        peak_balance = balance;
                    }
                    let dd = if peak_balance > 0.0 {
                        (peak_balance - balance) / peak_balance * 100.0
                    } else {
                        0.0
                    };
                    if dd > max_dd_pct {
                        max_dd_pct = dd;
                    }

                    trades.push(CBacktestTrade {
                        entry_bar_index: pos.entry_bar_index as u32,
                        exit_bar_index: i as u32,
                        direction: pos.direction,
                        exit_reason,
                        entry_ts_sec: pos.entry_ts_sec,
                        exit_ts_sec: bar.ts_sec,
                        entry_price: round_py(pos.entry_price, 5),
                        exit_price: round_py(ep, 5),
                        stop_loss: pos.sl,
                        take_profit: pos.tp,
                        gross_pnl: round_py(gross, 2),
                        commission: round_py(comm_cost, 2),
                        swap: round_py(swap_cost, 2),
                        net_pnl: round_py(net, 2),
                        r_multiple: round_py(r_mult, 3),
                    });
                    equity_curve.push(CEquityPoint {
                        ts_sec: bar.ts_sec,
                        balance: round_py(balance, 2),
                    });
                    active_position = None;
                }
            }
            continue;
        }

        // 2. Manage active pending limit order (Single Active Cycle Lock!)
        if let Some(pend) = active_pending.as_ref() {
            if bar.ts_sec > pend.expires_at_sec {
                pending_expired += 1;
                active_pending = None;
                continue;
            }
            if i < pend.active_from_bar {
                continue;
            }
            let filled = if pend.direction == DIR_BUY {
                (bar.low + spread_price) <= pend.entry_price
            } else {
                bar.high >= pend.entry_price
            };
            if filled {
                active_position = Some(PositionState {
                    direction: pend.direction,
                    entry_price: pend.entry_price,
                    sl: pend.sl,
                    tp: pend.tp,
                    entry_ts_sec: bar.ts_sec,
                    entry_bar_index: i,
                });
                active_pending = None;
            }
            continue;
        }

        // 3. IDLE -> Zero-copy historical slice &candles[..=i] (ZERO lookahead bias!)
        if i < 20 {
            continue;
        }
        let setup = evaluate_strategy_setup_core(
            &candles[..=i],
            &[],
            &[],
            Some(bar.spread),
            params,
        );
        if setup.valid == 0
            || setup.has_prices == 0
            || !(setup.entry_price.is_finite()
                && setup.entry_price > 0.0
                && setup.stop_loss_price.is_finite()
                && setup.stop_loss_price > 0.0
                && setup.take_profit_price.is_finite()
                && setup.take_profit_price > 0.0)
        {
            continue;
        }

        active_pending = Some(PendingState {
            direction: setup.direction,
            entry_price: setup.entry_price,
            sl: setup.stop_loss_price,
            tp: setup.take_profit_price,
            active_from_bar: i + delay_bars,
            expires_at_sec: bar.ts_sec + expiry_secs,
        });
    }

    let total = trades.len() as u32;
    let mut wins = 0u32;
    let mut losses = 0u32;
    let mut gross_profit = 0.0_f64;
    let mut gross_loss = 0.0_f64;
    let mut sum_net = 0.0_f64;
    let mut sum_r = 0.0_f64;

    for t in &trades {
        sum_net += t.net_pnl;
        sum_r += t.r_multiple;
        if t.net_pnl > 0.0 {
            wins += 1;
            gross_profit += t.net_pnl;
        } else {
            losses += 1;
            if t.net_pnl < 0.0 {
                gross_loss += t.net_pnl.abs();
            }
        }
    }

    let pf = if gross_loss > 0.0 {
        round_py(gross_profit / gross_loss, 3)
    } else if gross_profit > 0.0 {
        round_py(gross_profit, 3)
    } else {
        0.0
    };
    let win_rate = if total > 0 {
        round_py((wins as f64 / total as f64) * 100.0, 2)
    } else {
        0.0
    };
    let expectancy = if total > 0 {
        round_py(sum_net / total as f64, 2)
    } else {
        0.0
    };
    let avg_r = if total > 0 {
        round_py(sum_r / total as f64, 3)
    } else {
        0.0
    };

    BacktestOutput {
        summary: CBacktestSummary {
            initial_balance: round_py(initial_balance, 2),
            final_balance: round_py(balance, 2),
            net_profit: round_py(balance - initial_balance, 2),
            total_trades: total,
            wins,
            losses,
            win_rate_pct: win_rate,
            profit_factor: pf,
            expectancy,
            average_r: avg_r,
            max_drawdown_pct: round_py(max_dd_pct, 2),
            pending_expired_count: pending_expired,
        },
        trades,
        equity_curve,
    }
}
