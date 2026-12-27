"""Momentum continuation, break & retest, and exhaustion filter package."""

from app.strategies.momentum.break_retest import BreakRetestSignal, detect_break_and_retest
from app.strategies.momentum.continuation import MomentumContinuationSignal, detect_momentum_continuation
from app.strategies.momentum.exhaustion import ExhaustionCheckResult, evaluate_exhaustion_filter

__all__ = [
    "BreakRetestSignal",
    "ExhaustionCheckResult",
    "MomentumContinuationSignal",
    "detect_break_and_retest",
    "detect_momentum_continuation",
    "evaluate_exhaustion_filter",
]
