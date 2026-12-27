"""Dynamic Rolling-Median Spread Filter.

Adapts spread tolerance to the actual broker's rolling median spread while enforcing
a strict floor, hard ceiling, and Risk Engine user-configured maximum.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from app.market_data.validator import Candle


@dataclass(frozen=True)
class DynamicSpreadResult:
    allowed: bool
    current_spread_points: float
    effective_max_spread_points: float
    rolling_median_spread_points: float | None
    reason: str | None


def evaluate_dynamic_spread(
    *,
    current_spread_points: float,
    recent_candles: list[Candle],
    base_floor_points: float,
    hard_cap_points: float,
    median_multiplier: float = 1.6,
    lookback: int = 40,
) -> DynamicSpreadResult:
    """Compute effective max spread from broker rolling median and validate current spread.

    Parameters:
        current_spread_points: Live/current spread in broker points.
        recent_candles: Closed candles carrying historical broker spread_points.
        base_floor_points: Minimum threshold (never tighter than this).
        hard_cap_points: Hard upper ceiling (never looser than this).
        median_multiplier: Factor applied to rolling median spread.
        lookback: Number of recent candles used for median calculation.

    Returns:
        DynamicSpreadResult with effective limit and pass/reject decision.
    """
    sample = [c.spread_points for c in recent_candles[-lookback:] if c.spread_points > 0]
    rolling_med = round(float(median(sample)), 2) if sample else None

    if rolling_med is not None:
        dynamic_limit = max(base_floor_points, rolling_med * median_multiplier)
    else:
        dynamic_limit = base_floor_points

    effective_max = round(min(hard_cap_points, dynamic_limit), 2)
    if current_spread_points > effective_max:
        return DynamicSpreadResult(
            allowed=False,
            current_spread_points=current_spread_points,
            effective_max_spread_points=effective_max,
            rolling_median_spread_points=rolling_med,
            reason=f"SPREAD_EXCEEDS_DYNAMIC_LIMIT ({current_spread_points:.1f} > {effective_max:.1f})",
        )

    return DynamicSpreadResult(
        allowed=True,
        current_spread_points=current_spread_points,
        effective_max_spread_points=effective_max,
        rolling_median_spread_points=rolling_med,
        reason=None,
    )
