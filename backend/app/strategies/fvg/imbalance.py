"""Fair Value Gap (FVG) / Imbalance and Displacement detection."""

from __future__ import annotations

from dataclasses import dataclass

from app.market_data.validator import Candle


@dataclass(frozen=True)
class FairValueGap:
    direction: str  # BUY (bullish FVG) | SELL (bearish FVG)
    index: int  # middle candle index
    gap_low: float
    gap_high: float
    midpoint: float
    displacement_ratio: float
    mitigated: bool


def detect_latest_fvg(
    candles: list[Candle],
    *,
    atr: float,
    min_displacement_ratio: float = 0.8,
    lookback: int = 12,
) -> FairValueGap | None:
    """Detect the most recent unmitigated (or partially unmitigated) 3-candle FVG."""
    if len(candles) < 3 or atr <= 0:
        return None

    start = max(2, len(candles) - lookback)
    for i in range(len(candles) - 1, start - 1, -1):
        c0 = candles[i - 2]
        c1 = candles[i - 1]
        c2 = candles[i]
        body1 = abs(c1.close - c1.open)
        disp_ratio = body1 / atr

        # Bullish FVG: c0.high < c2.low
        if c2.low > c0.high and c1.close > c1.open and disp_ratio >= min_displacement_ratio:
            gap_low = c0.high
            gap_high = c2.low
            mitigated = any(candles[k].low <= gap_low for k in range(i + 1, len(candles)))
            if not mitigated:
                return FairValueGap(
                    direction="BUY",
                    index=i - 1,
                    gap_low=gap_low,
                    gap_high=gap_high,
                    midpoint=(gap_low + gap_high) / 2.0,
                    displacement_ratio=round(disp_ratio, 2),
                    mitigated=False,
                )

        # Bearish FVG: c2.high < c0.low
        if c2.high < c0.low and c1.close < c1.open and disp_ratio >= min_displacement_ratio:
            gap_low = c2.high
            gap_high = c0.low
            mitigated = any(candles[k].high >= gap_high for k in range(i + 1, len(candles)))
            if not mitigated:
                return FairValueGap(
                    direction="SELL",
                    index=i - 1,
                    gap_low=gap_low,
                    gap_high=gap_high,
                    midpoint=(gap_low + gap_high) / 2.0,
                    displacement_ratio=round(disp_ratio, 2),
                    mitigated=False,
                )
    return None
