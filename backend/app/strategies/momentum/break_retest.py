"""Break & Retest Detector (BOS Level or Micro-Range Breakout + Shallow Retest).

Captures chart patterns where price breaks a confirmed swing high/low or compression range
and pulls back shallowly to retest the broken level before continuing.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.market_data.validator import Candle
from app.strategies.smc.structure import SwingPoint


@dataclass(frozen=True)
class BreakRetestSignal:
    direction: str  # BUY | SELL
    broken_level: float
    breakout_bar_index: int
    retest_zone_proximal: float
    retest_zone_distal: float
    source: str  # SWING_BOS | MICRO_RANGE


def detect_break_and_retest(
    candles: list[Candle],
    swings: list[SwingPoint],
    *,
    atr: float,
    retest_window_bars: int = 5,
    retest_tolerance_atr: float = 0.35,
    min_break_body_atr: float = 0.55,
) -> BreakRetestSignal | None:
    """Detect a confirmed breakout of a swing level or micro-range followed by a valid retest.

    Parameters:
        candles: Closed candles on entry timeframe.
        swings: Confirmed non-repainting SwingPoint list.
        atr: Current ATR on entry timeframe.
        retest_window_bars: Max bars after breakout in which a retest is valid.
        retest_tolerance_atr: Max distance from broken level (in ATR) to qualify as retest.
        min_break_body_atr: Minimum breakout candle body relative to ATR.

    Returns:
        BreakRetestSignal if a valid break & retest is active on the last closed bar, else None.
    """
    n = len(candles)
    if n < 8 or atr <= 0:
        return None

    last = candles[-1]
    last_idx = n - 1
    tol = atr * retest_tolerance_atr

    # Collect candidate resistance/support levels from confirmed swings + prior micro-range
    bull_levels: list[tuple[float, str, int]] = []
    bear_levels: list[tuple[float, str, int]] = []

    for s in swings:
        if s.confirmed_at_index < last_idx:
            if s.kind == "HIGH":
                bull_levels.append((s.price, "SWING_BOS", s.confirmed_at_index))
            else:
                bear_levels.append((s.price, "SWING_BOS", s.confirmed_at_index))

    # Also evaluate a micro-range base (bars [-10:-4]) for range breakout -> retest
    if n >= 12:
        base = candles[-10:-4]
        base_high = max(c.high for c in base)
        base_low = min(c.low for c in base)
        if (base_high - base_low) <= atr * 2.5:
            bull_levels.append((base_high, "MICRO_RANGE", n - 5))
            bear_levels.append((base_low, "MICRO_RANGE", n - 5))

    # Check Bullish Break & Retest
    for level, source, valid_after_idx in reversed(bull_levels[-4:]):
        start_idx = max(valid_after_idx + 1, last_idx - retest_window_bars)
        for b_idx in range(last_idx, start_idx - 1, -1):
            brk = candles[b_idx]
            prev = candles[b_idx - 1]
            body = brk.close - brk.open
            if prev.close <= level and brk.close > level and body >= atr * min_break_body_atr:
                # Either breakout just occurred (last bar) or price retested near level & held above it
                if b_idx == last_idx:
                    return BreakRetestSignal(
                        direction="BUY",
                        broken_level=round(level, 5),
                        breakout_bar_index=b_idx,
                        retest_zone_proximal=round(level + tol * 0.35, 5),
                        retest_zone_distal=round(level - tol * 0.25, 5),
                        source=source,
                    )
                post = candles[b_idx + 1 : last_idx + 1]
                touched = any(c.low <= level + tol for c in post)
                held = last.close > level - (tol * 0.2) and last.close >= last.open
                if touched and held:
                    return BreakRetestSignal(
                        direction="BUY",
                        broken_level=round(level, 5),
                        breakout_bar_index=b_idx,
                        retest_zone_proximal=round(level + tol * 0.35, 5),
                        retest_zone_distal=round(level - tol * 0.25, 5),
                        source=source,
                    )

    # Check Bearish Break & Retest
    for level, source, valid_after_idx in reversed(bear_levels[-4:]):
        start_idx = max(valid_after_idx + 1, last_idx - retest_window_bars)
        for b_idx in range(last_idx, start_idx - 1, -1):
            brk = candles[b_idx]
            prev = candles[b_idx - 1]
            body = brk.open - brk.close
            if prev.close >= level and brk.close < level and body >= atr * min_break_body_atr:
                if b_idx == last_idx:
                    return BreakRetestSignal(
                        direction="SELL",
                        broken_level=round(level, 5),
                        breakout_bar_index=b_idx,
                        retest_zone_proximal=round(level - tol * 0.35, 5),
                        retest_zone_distal=round(level + tol * 0.25, 5),
                        source=source,
                    )
                post = candles[b_idx + 1 : last_idx + 1]
                touched = any(c.high >= level - tol for c in post)
                held = last.close < level + (tol * 0.2) and last.close <= last.open
                if touched and held:
                    return BreakRetestSignal(
                        direction="SELL",
                        broken_level=round(level, 5),
                        breakout_bar_index=b_idx,
                        retest_zone_proximal=round(level - tol * 0.35, 5),
                        retest_zone_distal=round(level + tol * 0.25, 5),
                        source=source,
                    )

    return None
