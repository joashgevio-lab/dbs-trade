"""Stale Pending Order Invalidation & Re-Arm Evaluator (Single Active Cycle Safe).

Determines when an unfilled BUY_LIMIT / SELL_LIMIT should be cancelled via MT5
because price ran away (> k*ATR), too many entry bars elapsed, or structure invalidated.
Never releases the TradeCycle lock directly; caller queues CANCEL_PENDING and waits
for MT5 broker verification (ORDER_CANCELLED / reconciliation 0 exposure).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StalePendingDecision:
    should_cancel: bool
    reason: str | None
    runaway_atr: float
    bars_elapsed: int


def evaluate_stale_pending(
    *,
    order_type: str,
    entry_price: float,
    stop_loss: float,
    current_close: float,
    atr: float,
    bars_elapsed: int,
    max_pending_bars: int = 3,
    runaway_atr_mult: float = 1.2,
    opposing_structure_break: bool = False,
) -> StalePendingDecision:
    """Evaluate whether an active unfilled pending limit order is stale and should be cancelled.

    Parameters:
        order_type: 'BUY_LIMIT' or 'SELL_LIMIT'.
        entry_price: Pending limit entry price.
        stop_loss: Pending order stop loss price.
        current_close: Latest closed candle close price (M1 or entry TF).
        atr: Current ATR on entry timeframe.
        bars_elapsed: Number of entry-timeframe bars elapsed since order placement.
        max_pending_bars: Maximum entry-timeframe bars to keep an unfilled limit.
        runaway_atr_mult: Cancel if price moves away from entry_price by >= this * ATR.
        opposing_structure_break: True if closed candle printed opposing CHoCH/BOS.

    Returns:
        StalePendingDecision with should_cancel flag and explicit diagnostic reason.
    """
    if atr <= 0:
        return StalePendingDecision(should_cancel=False, reason=None, runaway_atr=0.0, bars_elapsed=bars_elapsed)

    if order_type == "BUY_LIMIT":
        runaway_dist = max(0.0, current_close - entry_price)
        sl_breached = current_close <= stop_loss
    elif order_type == "SELL_LIMIT":
        runaway_dist = max(0.0, entry_price - current_close)
        sl_breached = current_close >= stop_loss
    else:
        return StalePendingDecision(should_cancel=False, reason=None, runaway_atr=0.0, bars_elapsed=bars_elapsed)

    runaway_atr = round(runaway_dist / atr, 3)

    if sl_breached:
        return StalePendingDecision(
            should_cancel=True,
            reason="STALE_PENDING_STRUCTURE_SL_BREACHED",
            runaway_atr=runaway_atr,
            bars_elapsed=bars_elapsed,
        )

    if opposing_structure_break:
        return StalePendingDecision(
            should_cancel=True,
            reason="STALE_PENDING_OPPOSING_STRUCTURE_BREAK",
            runaway_atr=runaway_atr,
            bars_elapsed=bars_elapsed,
        )

    if runaway_atr >= runaway_atr_mult:
        return StalePendingDecision(
            should_cancel=True,
            reason=f"STALE_PENDING_PRICE_RUNAWAY ({runaway_atr:.2f} ATR >= {runaway_atr_mult:.2f} ATR)",
            runaway_atr=runaway_atr,
            bars_elapsed=bars_elapsed,
        )

    if bars_elapsed >= max_pending_bars:
        return StalePendingDecision(
            should_cancel=True,
            reason=f"STALE_PENDING_MAX_BARS_ELAPSED ({bars_elapsed} >= {max_pending_bars})",
            runaway_atr=runaway_atr,
            bars_elapsed=bars_elapsed,
        )

    return StalePendingDecision(
        should_cancel=False,
        reason=None,
        runaway_atr=runaway_atr,
        bars_elapsed=bars_elapsed,
    )
