"""Momentum Continuation Detector (Shallow Pullback After Strong Displacement).

Captures M5/M15 continuation moves where price prints a strong impulse leg,
retraces shallowly (1-4 bars, 15%-50% of impulse), and resumes in the impulse direction.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.market_data.validator import Candle


@dataclass(frozen=True)
class MomentumContinuationSignal:
    direction: str  # BUY | SELL
    impulse_index: int
    impulse_origin: float
    impulse_extreme: float
    pullback_bars: int
    retrace_ratio: float
    retrace_shallow_price: float  # ~25-30% retrace for shallow limit
    retrace_mid_price: float  # ~38.2% retrace
    impulse_atr_strength: float


def detect_momentum_continuation(
    candles: list[Candle],
    *,
    atr: float,
    min_impulse_atr: float = 1.0,
    max_pullback_bars: int = 4,
    min_retrace_pct: float = 0.12,
    max_retrace_pct: float = 0.55,
    lookback: int = 12,
) -> MomentumContinuationSignal | None:
    """Detect a closed-candle momentum continuation after a shallow pullback.

    Parameters:
        candles: Closed candles on entry timeframe.
        atr: Current ATR on entry timeframe.
        min_impulse_atr: Minimum impulse body/range size relative to ATR.
        max_pullback_bars: Maximum number of pullback candles between impulse and resumption.
        min_retrace_pct: Minimum pullback retracement fraction of impulse range.
        max_retrace_pct: Maximum pullback retracement fraction of impulse range.
        lookback: Maximum bars to look back for the impulse leg.

    Returns:
        MomentumContinuationSignal if a valid continuation is confirmed on the last closed bar, else None.
    """
    n = len(candles)
    if n < 5 or atr <= 0:
        return None

    last = candles[-1]
    last_idx = n - 1
    earliest = max(1, n - lookback)

    # Search backwards for the most recent displacement impulse bar before a 1..max_pullback_bars pullback
    for imp_idx in range(last_idx - 1, earliest - 1, -1):
        pb_bars = last_idx - imp_idx - 1
        if pb_bars > max_pullback_bars:
            break

        imp = candles[imp_idx]
        imp_body = abs(imp.close - imp.open)
        strength_atr = imp_body / atr

        if strength_atr < min_impulse_atr:
            continue

        # Bullish impulse -> optional shallow pullback (0..max_pullback_bars) -> bullish continuation close
        if imp.close > imp.open and last.close > last.open:
            origin = imp.low
            extreme = imp.high
            leg_span = max(extreme - origin, 1e-9)

            if pb_bars == 0:
                # Immediate 2-bar momentum follow-through with shallow wick retrace
                retrace_depth = max(0.0, (extreme - last.low) / leg_span)
                if retrace_depth <= max_retrace_pct and last.close > imp.close:
                    return MomentumContinuationSignal(
                        direction="BUY",
                        impulse_index=imp_idx,
                        impulse_origin=origin,
                        impulse_extreme=last.high,
                        pullback_bars=0,
                        retrace_ratio=round(retrace_depth, 3),
                        retrace_shallow_price=round(last.close - 0.25 * (last.high - imp.low), 5),
                        retrace_mid_price=round(last.close - 0.382 * (last.high - imp.low), 5),
                        impulse_atr_strength=round(strength_atr, 2),
                    )
                continue

            pb_slice = candles[imp_idx + 1 : last_idx]
            pb_low = min(c.low for c in pb_slice)
            pb_high = max(c.high for c in pb_slice)
            retrace_depth = (extreme - pb_low) / leg_span
            if (
                min_retrace_pct <= retrace_depth <= max_retrace_pct
                and pb_low > origin
                and last.close > (pb_low + pb_high) / 2.0
            ):
                return MomentumContinuationSignal(
                    direction="BUY",
                    impulse_index=imp_idx,
                    impulse_origin=origin,
                    impulse_extreme=max(extreme, last.high),
                    pullback_bars=pb_bars,
                    retrace_ratio=round(retrace_depth, 3),
                    retrace_shallow_price=round(extreme - 0.28 * leg_span, 5),
                    retrace_mid_price=round(extreme - 0.382 * leg_span, 5),
                    impulse_atr_strength=round(strength_atr, 2),
                )

        # Bearish impulse -> optional shallow pullback -> bearish continuation close
        if imp.close < imp.open and last.close < last.open:
            origin = imp.high
            extreme = imp.low
            leg_span = max(origin - extreme, 1e-9)

            if pb_bars == 0:
                retrace_depth = max(0.0, (last.high - extreme) / leg_span)
                if retrace_depth <= max_retrace_pct and last.close < imp.close:
                    return MomentumContinuationSignal(
                        direction="SELL",
                        impulse_index=imp_idx,
                        impulse_origin=origin,
                        impulse_extreme=last.low,
                        pullback_bars=0,
                        retrace_ratio=round(retrace_depth, 3),
                        retrace_shallow_price=round(last.close + 0.25 * (imp.high - last.low), 5),
                        retrace_mid_price=round(last.close + 0.382 * (imp.high - last.low), 5),
                        impulse_atr_strength=round(strength_atr, 2),
                    )
                continue

            pb_slice = candles[imp_idx + 1 : last_idx]
            pb_high = max(c.high for c in pb_slice)
            pb_low = min(c.low for c in pb_slice)
            retrace_depth = (pb_high - extreme) / leg_span
            if (
                min_retrace_pct <= retrace_depth <= max_retrace_pct
                and pb_high < origin
                and last.close < (pb_low + pb_high) / 2.0
            ):
                return MomentumContinuationSignal(
                    direction="SELL",
                    impulse_index=imp_idx,
                    impulse_origin=origin,
                    impulse_extreme=min(extreme, last.low),
                    pullback_bars=pb_bars,
                    retrace_ratio=round(retrace_depth, 3),
                    retrace_shallow_price=round(extreme + 0.28 * leg_span, 5),
                    retrace_mid_price=round(extreme + 0.382 * leg_span, 5),
                    impulse_atr_strength=round(strength_atr, 2),
                )

    return None
