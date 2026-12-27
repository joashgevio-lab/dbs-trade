"""Adaptive Pending Limit Entry Depth Calculator (STRICTLY BUY_LIMIT / SELL_LIMIT).

Selects a smarter limit price based on market regime and trading mode:
- TREND_IMPULSE (especially SCALPING): shallow proximal FVG edge, 23.6-38.2% impulse retrace, or BOS retest.
- TREND_PULLBACK: FVG midpoint or break-and-retest proximal level.
- RANGE / EXHAUSTION: deeper Order Block / FVG midpoint retracement.

SAFETY INVARIANT:
- BUY_LIMIT is ALWAYS strictly below current close (entry_price < last_close).
- SELL_LIMIT is ALWAYS strictly above current close (entry_price > last_close).
- NEVER produces market orders or stop orders.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.strategies.fvg.imbalance import FairValueGap
from app.strategies.ict.liquidity import OrderBlock
from app.strategies.momentum.break_retest import BreakRetestSignal
from app.strategies.momentum.continuation import MomentumContinuationSignal
from app.strategies.regime.detector import RegimeType


@dataclass(frozen=True)
class AdaptiveEntryResult:
    order_type: str  # BUY_LIMIT | SELL_LIMIT
    entry_price: float
    depth_source: str  # FVG_PROXIMAL | MOMENTUM_SHALLOW | BREAK_RETEST | FVG_MIDPOINT | ORDER_BLOCK | ATR_FALLBACK


def compute_adaptive_limit_entry(
    *,
    direction: str,
    mode: str,
    regime: RegimeType,
    last_close: float,
    atr: float,
    fvg: FairValueGap | None = None,
    order_block: OrderBlock | None = None,
    momentum: MomentumContinuationSignal | None = None,
    break_retest: BreakRetestSignal | None = None,
    min_offset_atr: float = 0.08,
    min_offset_price: float = 0.05,
    impulse_fallback_atr: float = 0.22,
    normal_fallback_atr: float = 0.35,
) -> AdaptiveEntryResult:
    """Compute a strictly valid BUY_LIMIT or SELL_LIMIT entry price adapted to regime & mode.

    Parameters:
        direction: 'BUY' or 'SELL'.
        mode: Trading mode ('SCALPING', 'INTRADAY', 'SWING').
        regime: Detected RegimeType.
        last_close: Close price of the last closed candle.
        atr: Current ATR on entry timeframe.
        fvg: Optional detected FairValueGap.
        order_block: Optional detected OrderBlock matching direction.
        momentum: Optional MomentumContinuationSignal.
        break_retest: Optional BreakRetestSignal.
        min_offset_atr: Minimum distance from close in ATR units so limit stays strictly pending.
        min_offset_price: Minimum absolute price offset.
        impulse_fallback_atr: Fallback ATR retrace multiplier for strong impulse regimes.
        normal_fallback_atr: Fallback ATR retrace multiplier for normal/range regimes.

    Returns:
        AdaptiveEntryResult with guaranteed BUY_LIMIT (< close) or SELL_LIMIT (> close).
    """
    min_gap = max(atr * min_offset_atr, min_offset_price)
    is_shallow_profile = mode == "SCALPING" and regime in (RegimeType.TREND_IMPULSE, RegimeType.TREND_PULLBACK)
    is_impulse = regime == RegimeType.TREND_IMPULSE

    if direction == "BUY":
        ceiling = last_close - min_gap
        raw_entry: float | None = None
        source = "ATR_FALLBACK"

        if is_shallow_profile or (mode == "INTRADAY" and is_impulse):
            # Priority 1: Proximal FVG edge (gap_high) if below close
            if fvg and fvg.direction == "BUY" and fvg.gap_high < last_close:
                raw_entry = fvg.gap_high
                source = "FVG_PROXIMAL"
            # Priority 2: Break & Retest level (broken resistance turned support)
            elif break_retest and break_retest.direction == "BUY" and break_retest.retest_zone_proximal < last_close:
                raw_entry = break_retest.retest_zone_proximal
                source = "BREAK_RETEST"
            # Priority 3: Shallow momentum retrace (23.6%-30%)
            elif momentum and momentum.direction == "BUY" and momentum.retrace_shallow_price < last_close:
                raw_entry = momentum.retrace_shallow_price
                source = "MOMENTUM_SHALLOW"
            elif fvg and fvg.direction == "BUY" and fvg.midpoint < last_close:
                raw_entry = fvg.midpoint
                source = "FVG_MIDPOINT"
            else:
                raw_entry = last_close - (impulse_fallback_atr * atr)
                source = "ATR_FALLBACK"
        else:
            # Deeper pullback / RANGE / SWING profile
            if fvg and fvg.direction == "BUY" and fvg.midpoint < last_close:
                raw_entry = fvg.midpoint
                source = "FVG_MIDPOINT"
            elif break_retest and break_retest.direction == "BUY" and break_retest.broken_level < last_close:
                raw_entry = break_retest.broken_level
                source = "BREAK_RETEST"
            elif order_block and order_block.direction == "BUY" and order_block.zone_high < last_close:
                raw_entry = order_block.zone_high
                source = "ORDER_BLOCK"
            else:
                raw_entry = last_close - (normal_fallback_atr * atr)
                source = "ATR_FALLBACK"

        # Hard invariant clamp: BUY_LIMIT strictly below last_close
        entry_price = round(min(raw_entry, ceiling), 5)
        return AdaptiveEntryResult(order_type="BUY_LIMIT", entry_price=entry_price, depth_source=source)

    if direction == "SELL":
        floor = last_close + min_gap
        raw_entry = None
        source = "ATR_FALLBACK"

        if is_shallow_profile or (mode == "INTRADAY" and is_impulse):
            # Priority 1: Proximal FVG edge (gap_low) if above close
            if fvg and fvg.direction == "SELL" and fvg.gap_low > last_close:
                raw_entry = fvg.gap_low
                source = "FVG_PROXIMAL"
            # Priority 2: Break & Retest level (broken support turned resistance)
            elif break_retest and break_retest.direction == "SELL" and break_retest.retest_zone_proximal > last_close:
                raw_entry = break_retest.retest_zone_proximal
                source = "BREAK_RETEST"
            # Priority 3: Shallow momentum retrace
            elif momentum and momentum.direction == "SELL" and momentum.retrace_shallow_price > last_close:
                raw_entry = momentum.retrace_shallow_price
                source = "MOMENTUM_SHALLOW"
            elif fvg and fvg.direction == "SELL" and fvg.midpoint > last_close:
                raw_entry = fvg.midpoint
                source = "FVG_MIDPOINT"
            else:
                raw_entry = last_close + (impulse_fallback_atr * atr)
                source = "ATR_FALLBACK"
        else:
            if fvg and fvg.direction == "SELL" and fvg.midpoint > last_close:
                raw_entry = fvg.midpoint
                source = "FVG_MIDPOINT"
            elif break_retest and break_retest.direction == "SELL" and break_retest.broken_level > last_close:
                raw_entry = break_retest.broken_level
                source = "BREAK_RETEST"
            elif order_block and order_block.direction == "SELL" and order_block.zone_low > last_close:
                raw_entry = order_block.zone_low
                source = "ORDER_BLOCK"
            else:
                raw_entry = last_close + (normal_fallback_atr * atr)
                source = "ATR_FALLBACK"

        # Hard invariant clamp: SELL_LIMIT strictly above last_close
        entry_price = round(max(raw_entry, floor), 5)
        return AdaptiveEntryResult(order_type="SELL_LIMIT", entry_price=entry_price, depth_source=source)

    raise ValueError(f"Unsupported trade direction for pending limit: {direction}")
