"""Exhaustion Filter (Anti-Late-Entry Guard).

Rejects continuation entries when price has already moved > X*ATR from the leg origin
or printed >= N consecutive directional candles without a pullback (preventing late entries
at the bottom/top of exhausted legs). Counter-trend reversal setups are NOT blocked.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.strategies.regime.detector import RegimeAssessment, RegimeType


@dataclass(frozen=True)
class ExhaustionCheckResult:
    blocked: bool
    reason: str | None
    leg_atr_distance: float
    consecutive_bars: int


def evaluate_exhaustion_filter(
    *,
    direction: str,
    regime: RegimeAssessment,
    modules_triggered: list[str],
    exhaustion_atr_mult: float = 2.8,
    exhaustion_max_bars: int = 5,
) -> ExhaustionCheckResult:
    """Reject late continuation entries in exhausted legs while allowing valid reversals.

    Parameters:
        direction: Candidate trade direction ('BUY' or 'SELL').
        regime: Current RegimeAssessment from detect_market_regime.
        modules_triggered: List of strategy modules that voted for this direction.
        exhaustion_atr_mult: Max allowed leg distance in ATR multiples for continuation.
        exhaustion_max_bars: Max allowed consecutive directional bars for continuation.

    Returns:
        ExhaustionCheckResult indicating whether the setup should be rejected.
    """
    is_same_as_exhausted_leg = (
        regime.consecutive_direction == direction
        or (regime.trend_direction == direction and regime.regime == RegimeType.EXHAUSTION)
    )
    if not is_same_as_exhausted_leg:
        return ExhaustionCheckResult(
            blocked=False,
            reason=None,
            leg_atr_distance=regime.leg_atr_distance,
            consecutive_bars=regime.consecutive_dir_bars,
        )

    # Reversal setups (Sweep + CISD) counter to an exhausted leg are handled above;
    # here direction is WITH the exhausted leg -> block chasing!
    if regime.leg_atr_distance >= exhaustion_atr_mult:
        return ExhaustionCheckResult(
            blocked=True,
            reason=(
                f"EXHAUSTION_LEG_OVEREXTENDED ({regime.leg_atr_distance:.2f} ATR >= {exhaustion_atr_mult:.2f} ATR)"
            ),
            leg_atr_distance=regime.leg_atr_distance,
            consecutive_bars=regime.consecutive_dir_bars,
        )

    if regime.consecutive_dir_bars >= exhaustion_max_bars:
        return ExhaustionCheckResult(
            blocked=True,
            reason=(
                f"EXHAUSTION_CONSECUTIVE_BARS ({regime.consecutive_dir_bars} >= {exhaustion_max_bars})"
            ),
            leg_atr_distance=regime.leg_atr_distance,
            consecutive_bars=regime.consecutive_dir_bars,
        )

    return ExhaustionCheckResult(
        blocked=False,
        reason=None,
        leg_atr_distance=regime.leg_atr_distance,
        consecutive_bars=regime.consecutive_dir_bars,
    )
