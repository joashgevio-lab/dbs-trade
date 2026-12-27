"""Non-repainting Walk-Forward Backtest Engine for DBS TRADE.

Respects:
- Zero lookahead bias (each step i sees ONLY candles[:i+1])
- Single Active Trade Cycle invariant (max 1 pending order OR 1 open position at any bar)
- Pending limit orders ONLY (BUY_LIMIT / SELL_LIMIT) with execution delay & expiry
- Spread, commission, swap, slippage, and broker contract specifications
- Explicit assumptions & limitations disclosure
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.market_data.validator import Candle, filter_closed_candles
from app.strategies.builder.engine import evaluate_strategy_setup
from app.strategies.execution.stale_pending import evaluate_stale_pending
from app.strategies.modes import ModeConfig
from app.strategies.smc.indicators import compute_atr, is_in_allowed_session


@dataclass
class BacktestBrokerSpec:
    symbol: str = "XAUUSD"
    point: float = 0.01
    tick_size: float = 0.01
    tick_value: float = 1.0  # USD per tick per 1.0 lot
    contract_size: float = 100.0
    commission_per_lot_roundtrip: float = 7.0
    swap_per_night_per_lot: float = -3.5
    slippage_points: float = 2.0
    execution_delay_bars: int = 1


@dataclass
class BacktestTrade:
    setup_id: str
    mode: str
    direction: str
    order_type: str
    lot_size: float
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    stop_loss: float
    take_profit: float
    gross_pnl: float
    commission: float
    swap: float
    net_pnl: float
    r_multiple: float
    exit_reason: str  # TP_HIT | SL_HIT | MAX_HOLDING_EXIT | END_OF_DATA


@dataclass
class BacktestResult:
    mode: str
    symbol: str
    strategy_version: str
    initial_balance: float
    final_balance: float
    net_profit: float
    total_trades: int
    wins: int
    losses: int
    win_rate_pct: float
    profit_factor: float
    expectancy: float
    average_r: float
    max_drawdown_pct: float
    pending_expired_count: int
    trades: list[BacktestTrade]
    equity_curve: list[dict[str, Any]]
    assumptions_and_limitations: list[str]
    ai_replay_metadata: dict[str, Any] = field(default_factory=dict)
    # Extended execution & momentum capture diagnostics
    total_setups_placed: int = 0
    fill_rate_pct: float = 0.0
    missed_move_rate_pct: float = 0.0
    stale_cancelled_count: int = 0
    avg_bars_to_fill: float = 0.0


def run_backtest(
    *,
    candles_raw: list[Candle],
    mode_config: ModeConfig,
    broker_spec: BacktestBrokerSpec | None = None,
    initial_balance: float = 10_000.0,
    lot_size: float = 0.10,
    strategy_version: str = "v1",
    ai_decisions_by_fingerprint: dict[str, str] | None = None,
    ai_replay_label: str = "LOCAL_STRATEGY_ONLY",
) -> BacktestResult:
    spec = broker_spec or BacktestBrokerSpec()
    candles = filter_closed_candles(candles_raw, allow_intrabar_risky=False)
    balance = initial_balance
    peak_balance = initial_balance
    max_dd_pct = 0.0

    trades: list[BacktestTrade] = []
    equity_curve: list[dict[str, Any]] = []
    pending_expired = 0
    stale_cancelled = 0
    total_setups_placed = 0
    bars_to_fill_samples: list[int] = []
    significant_moves_total = 0
    significant_moves_missed = 0
    last_move_counted_bar = -10

    # Single Active Trade Cycle state inside backtest
    active_pending: dict[str, Any] | None = None
    active_position: dict[str, Any] | None = None

    price_to_usd_per_lot = spec.tick_value / max(spec.tick_size, 1e-9)
    slippage_price = spec.slippage_points * spec.point

    for i in range(len(candles)):
        bar = candles[i]
        spread_price = bar.spread_points * spec.point

        # 1. Manage active position (conservative: SL evaluated before TP if both touched in same bar)
        if active_position is not None:
            pos = active_position
            exit_price: float | None = None
            exit_reason: str | None = None

            if pos["direction"] == "BUY":
                if bar.low <= pos["sl"]:
                    exit_price = pos["sl"] - slippage_price
                    exit_reason = "SL_HIT"
                elif bar.high >= pos["tp"]:
                    exit_price = pos["tp"]
                    exit_reason = "TP_HIT"
            else:
                if bar.high + spread_price >= pos["sl"]:
                    exit_price = pos["sl"] + slippage_price
                    exit_reason = "SL_HIT"
                elif bar.low + spread_price <= pos["tp"]:
                    exit_price = pos["tp"]
                    exit_reason = "TP_HIT"

            held_minutes = (bar.time_utc - pos["entry_time"]).total_seconds() / 60.0
            if exit_reason is None and held_minutes >= mode_config.max_holding_minutes:
                exit_price = bar.close
                exit_reason = "MAX_HOLDING_EXIT"

            if exit_reason is not None and exit_price is not None:
                nights = max(0, (bar.time_utc.date() - pos["entry_time"].date()).days)
                swap_cost = nights * spec.swap_per_night_per_lot * lot_size
                comm_cost = spec.commission_per_lot_roundtrip * lot_size
                diff = (
                    (exit_price - pos["entry_price"])
                    if pos["direction"] == "BUY"
                    else (pos["entry_price"] - exit_price)
                )
                gross = diff * price_to_usd_per_lot * lot_size
                net = gross - comm_cost + swap_cost
                risk_dist = abs(pos["entry_price"] - pos["sl"])
                r_mult = (diff / risk_dist) if risk_dist > 0 else 0.0

                balance += net
                peak_balance = max(peak_balance, balance)
                dd = ((peak_balance - balance) / peak_balance * 100.0) if peak_balance > 0 else 0.0
                max_dd_pct = max(max_dd_pct, dd)

                trades.append(
                    BacktestTrade(
                        setup_id=pos["setup_id"],
                        mode=mode_config.mode,
                        direction=pos["direction"],
                        order_type=pos["order_type"],
                        lot_size=lot_size,
                        entry_time=pos["entry_time"].isoformat(),
                        exit_time=bar.time_utc.isoformat(),
                        entry_price=round(pos["entry_price"], 5),
                        exit_price=round(exit_price, 5),
                        stop_loss=pos["sl"],
                        take_profit=pos["tp"],
                        gross_pnl=round(gross, 2),
                        commission=round(comm_cost, 2),
                        swap=round(swap_cost, 2),
                        net_pnl=round(net, 2),
                        r_multiple=round(r_mult, 3),
                        exit_reason=exit_reason,
                    )
                )
                equity_curve.append({"time_utc": bar.time_utc.isoformat(), "balance": round(balance, 2)})
                active_position = None
            continue  # Active cycle locked -> do NOT scan new setups on this bar

        # Track significant directional impulse moves (>= 2.0 ATR over 6 bars in allowed session)
        if i >= 26 and (i - last_move_counted_bar) >= 6 and is_in_allowed_session(bar.time_utc, mode_config.allowed_sessions):
            local_atr = compute_atr(candles[max(0, i - 20) : i + 1], period=mode_config.atr_period)
            if local_atr > 0:
                move_dist = abs(bar.close - candles[i - 6].close)
                if move_dist >= 2.0 * local_atr:
                    significant_moves_total += 1
                    last_move_counted_bar = i
                    if active_position is None:
                        significant_moves_missed += 1

        # 2. Manage active pending limit order (Single Active Cycle: blocks new scans!)
        if active_pending is not None:
            pend = active_pending
            if bar.time_utc > pend["expires_at"]:
                pending_expired += 1
                active_pending = None
                continue
            if i < pend["active_from_bar"]:
                continue

            filled = False
            if pend["order_type"] == "BUY_LIMIT" and (bar.low + spread_price) <= pend["entry_price"]:
                filled = True
            elif pend["order_type"] == "SELL_LIMIT" and bar.high >= pend["entry_price"]:
                filled = True

            if filled:
                bars_to_fill_samples.append(max(1, i - pend["placed_at_bar"]))
                active_position = {
                    "setup_id": pend["setup_id"],
                    "direction": pend["direction"],
                    "order_type": pend["order_type"],
                    "entry_price": pend["entry_price"],
                    "sl": pend["sl"],
                    "tp": pend["tp"],
                    "entry_time": bar.time_utc,
                }
                active_pending = None
                continue

            # Stale pending invalidation check (releases cycle on next bar after simulated cancel)
            cur_atr = compute_atr(candles[max(0, i - 20) : i + 1], period=mode_config.atr_period)
            stale_dec = evaluate_stale_pending(
                order_type=pend["order_type"],
                entry_price=pend["entry_price"],
                stop_loss=pend["sl"],
                current_close=bar.close,
                atr=cur_atr,
                bars_elapsed=i - pend["placed_at_bar"],
                max_pending_bars=mode_config.stale_pending_max_bars,
                runaway_atr_mult=mode_config.stale_pending_runaway_atr,
            )
            if stale_dec.should_cancel:
                stale_cancelled += 1
                active_pending = None
            continue

        # 3. IDLE -> Evaluate ONLY historical closed bars up to i (zero lookahead!)
        if i < 20:
            continue
        history_slice = candles[: i + 1]
        setup = evaluate_strategy_setup(
            symbol=spec.symbol,
            mode_config=mode_config,
            entry_candles_raw=history_slice,
            current_spread_points=bar.spread_points,
        )
        if not setup.valid or setup.entry_price is None or setup.stop_loss_price is None or setup.take_profit_price is None:
            continue

        # Optional historical/controlled AI replay check
        if ai_decisions_by_fingerprint is not None:
            ai_dec = ai_decisions_by_fingerprint.get(setup.structure_fingerprint, "WAIT")
            if ai_dec != "APPROVE":
                continue

        total_setups_placed += 1
        active_pending = {
            "setup_id": setup.setup_id,
            "direction": setup.direction,
            "order_type": setup.order_type,
            "entry_price": setup.entry_price,
            "sl": setup.stop_loss_price,
            "tp": setup.take_profit_price,
            "placed_at_bar": i,
            "active_from_bar": i + max(1, spec.execution_delay_bars),
            "expires_at": bar.time_utc + timedelta(minutes=mode_config.pending_order_expiry_minutes),
        }

    # Summary statistics
    total = len(trades)
    wins = sum(1 for t in trades if t.net_pnl > 0)
    losses = sum(1 for t in trades if t.net_pnl <= 0)
    gross_profit = sum(t.net_pnl for t in trades if t.net_pnl > 0)
    gross_loss = abs(sum(t.net_pnl for t in trades if t.net_pnl < 0))
    pf = round(gross_profit / gross_loss, 3) if gross_loss > 0 else (round(gross_profit, 3) if gross_profit > 0 else 0.0)
    win_rate = round((wins / total) * 100.0, 2) if total else 0.0
    expectancy = round(sum(t.net_pnl for t in trades) / total, 2) if total else 0.0
    avg_r = round(sum(t.r_multiple for t in trades) / total, 3) if total else 0.0
    fill_rate = round((total / total_setups_placed) * 100.0, 2) if total_setups_placed > 0 else 0.0
    missed_move_rate = (
        round((significant_moves_missed / significant_moves_total) * 100.0, 2)
        if significant_moves_total > 0
        else 0.0
    )
    avg_bars_to_fill = (
        round(sum(bars_to_fill_samples) / len(bars_to_fill_samples), 2)
        if bars_to_fill_samples
        else 0.0
    )

    return BacktestResult(
        mode=mode_config.mode,
        symbol=spec.symbol,
        strategy_version=strategy_version,
        initial_balance=round(initial_balance, 2),
        final_balance=round(balance, 2),
        net_profit=round(balance - initial_balance, 2),
        total_trades=total,
        wins=wins,
        losses=losses,
        win_rate_pct=win_rate,
        profit_factor=pf,
        expectancy=expectancy,
        average_r=avg_r,
        max_drawdown_pct=round(max_dd_pct, 2),
        pending_expired_count=pending_expired,
        trades=trades,
        equity_curve=equity_curve,
        assumptions_and_limitations=[
            "Evaluasi bar-by-bar menggunakan candle closed saja (tanpa lookahead bias).",
            "Jika SL dan TP tersentuh pada bar yang sama, simulasi mengasumsikan SL terkena terlebih dahulu (konservatif).",
            "Slippage, spread, komisi, dan swap dihitung dari parameter broker simulasi; eksekusi live dapat berbeda saat volatilitas berita.",
            "Hasil backtest historis tidak menjamin performa masa depan; wajib uji Demo forward test sebelum Live.",
        ],
        ai_replay_metadata={
            "mode": ai_replay_label,
            "disclaimer": "Controlled replay/local backtest is not identical to live real-time AI inference latency.",
            "evaluated_at_utc": datetime.now(UTC).isoformat(),
        },
        total_setups_placed=total_setups_placed,
        fill_rate_pct=fill_rate,
        missed_move_rate_pct=missed_move_rate,
        stale_cancelled_count=stale_cancelled,
        avg_bars_to_fill=avg_bars_to_fill,
    )
