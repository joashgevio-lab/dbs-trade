"""Non-repainting Market Structure Engine: Confirmed Swing High/Low, BOS, CHoCH, MSS."""

from __future__ import annotations

from dataclasses import dataclass

from app.market_data.validator import Candle
from app.rust_core.bridge import rust_core


@dataclass(frozen=True)
class SwingPoint:
    index: int
    price: float
    kind: str  # HIGH | LOW
    confirmed_at_index: int


@dataclass(frozen=True)
class StructureState:
    trend: str  # BULLISH | BEARISH | NEUTRAL
    last_swing_high: SwingPoint | None
    last_swing_low: SwingPoint | None
    bos_direction: str | None  # BUY | SELL | None
    choch_direction: str | None  # BUY | SELL | None
    mss_direction: str | None  # BUY | SELL | None
    swings: list[SwingPoint]


def detect_confirmed_swings(
    candles: list[Candle],
    *,
    left: int = 2,
    right: int = 2,
) -> list[SwingPoint]:
    """Detect pivot swing highs/lows ONLY after `right` subsequent closed candles confirm them.

    Because index `i` is only emitted once `i + right < len(candles)`, this function has
    ZERO lookahead bias and NEVER repaints historical swings.
    """
    n = len(candles)
    swings: list[SwingPoint] = []
    if n < left + right + 1:
        return swings

    for i in range(left, n - right):
        c_high = candles[i].high
        c_low = candles[i].low
        is_sh = all(c_high > candles[j].high for j in range(i - left, i)) and all(
            c_high >= candles[j].high for j in range(i + 1, i + right + 1)
        )
        is_sl = all(c_low < candles[j].low for j in range(i - left, i)) and all(
            c_low <= candles[j].low for j in range(i + 1, i + right + 1)
        )
        if is_sh:
            swings.append(SwingPoint(index=i, price=c_high, kind="HIGH", confirmed_at_index=i + right))
        if is_sl:
            swings.append(SwingPoint(index=i, price=c_low, kind="LOW", confirmed_at_index=i + right))
    return swings


def analyze_market_structure(
    candles: list[Candle],
    *,
    left: int = 2,
    right: int = 2,
) -> StructureState:
    if rust_core.is_available:
        return rust_core.analyze_market_structure(candles, left=left, right=right)
    swings = detect_confirmed_swings(candles, left=left, right=right)
    highs = [s for s in swings if s.kind == "HIGH"]
    lows = [s for s in swings if s.kind == "LOW"]

    last_sh = highs[-1] if highs else None
    last_sl = lows[-1] if lows else None

    trend = "NEUTRAL"
    if len(highs) >= 2 and len(lows) >= 2:
        hh = highs[-1].price > highs[-2].price
        hl = lows[-1].price > lows[-2].price
        lh = highs[-1].price < highs[-2].price
        ll = lows[-1].price < lows[-2].price
        if hh and hl:
            trend = "BULLISH"
        elif lh and ll:
            trend = "BEARISH"
        elif hh:
            trend = "BULLISH"
        elif ll:
            trend = "BEARISH"

    bos_dir: str | None = None
    choch_dir: str | None = None
    mss_dir: str | None = None

    if candles:
        last_close = candles[-1].close
        if last_sh and last_close > last_sh.price:
            if trend == "BULLISH":
                bos_dir = "BUY"
            elif trend == "BEARISH":
                choch_dir = "BUY"
                mss_dir = "BUY"
            else:
                bos_dir = "BUY"
        elif last_sl and last_close < last_sl.price:
            if trend == "BEARISH":
                bos_dir = "SELL"
            elif trend == "BULLISH":
                choch_dir = "SELL"
                mss_dir = "SELL"
            else:
                bos_dir = "SELL"

    return StructureState(
        trend=trend,
        last_swing_high=last_sh,
        last_swing_low=last_sl,
        bos_direction=bos_dir,
        choch_direction=choch_dir,
        mss_direction=mss_dir,
        swings=swings,
    )
