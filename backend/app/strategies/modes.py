"""Independent Trading Mode Profiles: SCALPING, INTRADAY, SWING.

Parameters are completely isolated per mode. Changing one mode never mutates another.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModeConfig:
    mode: str  # SCALPING | INTRADAY | SWING
    entry_timeframe: str
    confirmation_timeframe: str
    higher_timeframe: str
    active_modules: list[str]
    module_weights: dict[str, float]
    score_threshold: float
    confluence_threshold: int
    min_risk_reward: float
    sl_method: str
    tp_method: str
    atr_period: int
    atr_multiplier: float
    max_spread_points: float
    allowed_sessions: list[str]
    max_holding_minutes: int
    setup_expiry_minutes: int
    pending_order_expiry_minutes: int
    allow_overnight: bool
    allow_weekend: bool
    ai_prompt_profile: str
    ai_timeout_seconds: int
    hard_filters: dict[str, Any] = field(default_factory=dict)
    optional_filters: dict[str, Any] = field(default_factory=dict)


def default_mode_configs() -> dict[str, ModeConfig]:
    """Return safe, independent baseline configurations for all 3 trading modes."""
    base_weights = {
        "MARKET_STRUCTURE": 25.0,
        "LIQUIDITY_SWEEP": 25.0,
        "CISD": 20.0,
        "FVG": 15.0,
        "ORDER_BLOCK": 10.0,
        "PREMIUM_DISCOUNT": 10.0,
        "MTF_ALIGNMENT": 15.0,
        "DISPLACEMENT": 10.0,
    }
    return {
        "SCALPING": ModeConfig(
            mode="SCALPING",
            entry_timeframe="M5",
            confirmation_timeframe="M15",
            higher_timeframe="H1",
            active_modules=[
                "MARKET_STRUCTURE",
                "LIQUIDITY_SWEEP",
                "CISD",
                "FVG",
                "DISPLACEMENT",
                "MTF_ALIGNMENT",
            ],
            module_weights=dict(base_weights),
            score_threshold=65.0,
            confluence_threshold=3,
            min_risk_reward=1.8,
            sl_method="SWING_ATR_BUFFER",
            tp_method="LIQUIDITY_RR",
            atr_period=14,
            atr_multiplier=0.8,
            max_spread_points=20.0,
            allowed_sessions=["LONDON", "NEW_YORK", "LONDON_NY_OVERLAP"],
            max_holding_minutes=45,
            setup_expiry_minutes=15,
            pending_order_expiry_minutes=20,
            allow_overnight=False,
            allow_weekend=False,
            ai_prompt_profile="scalping_v1",
            ai_timeout_seconds=10,
            hard_filters={"require_closed_candle": True, "max_latency_ms": 250},
            optional_filters={"use_ema_filter": False, "use_rsi_filter": False, "use_adx_filter": False},
        ),
        "INTRADAY": ModeConfig(
            mode="INTRADAY",
            entry_timeframe="M15",
            confirmation_timeframe="H1",
            higher_timeframe="H4",
            active_modules=[
                "MARKET_STRUCTURE",
                "LIQUIDITY_SWEEP",
                "CISD",
                "FVG",
                "ORDER_BLOCK",
                "PREMIUM_DISCOUNT",
                "MTF_ALIGNMENT",
                "DISPLACEMENT",
            ],
            module_weights=dict(base_weights),
            score_threshold=70.0,
            confluence_threshold=3,
            min_risk_reward=2.0,
            sl_method="SWING_ATR_BUFFER",
            tp_method="LIQUIDITY_RR",
            atr_period=14,
            atr_multiplier=1.0,
            max_spread_points=30.0,
            allowed_sessions=["LONDON", "NEW_YORK", "LONDON_NY_OVERLAP"],
            max_holding_minutes=360,
            setup_expiry_minutes=45,
            pending_order_expiry_minutes=90,
            allow_overnight=False,
            allow_weekend=False,
            ai_prompt_profile="intraday_v1",
            ai_timeout_seconds=15,
            hard_filters={"require_closed_candle": True},
            optional_filters={"use_ema_filter": False, "use_rsi_filter": False, "use_adx_filter": False},
        ),
        "SWING": ModeConfig(
            mode="SWING",
            entry_timeframe="H4",
            confirmation_timeframe="D1",
            higher_timeframe="W1",
            active_modules=[
                "MARKET_STRUCTURE",
                "LIQUIDITY_SWEEP",
                "ORDER_BLOCK",
                "FVG",
                "PREMIUM_DISCOUNT",
                "MTF_ALIGNMENT",
            ],
            module_weights=dict(base_weights),
            score_threshold=70.0,
            confluence_threshold=3,
            min_risk_reward=2.5,
            sl_method="SWING_ATR_BUFFER",
            tp_method="LIQUIDITY_RR",
            atr_period=14,
            atr_multiplier=1.5,
            max_spread_points=50.0,
            allowed_sessions=["ASIA", "LONDON", "NEW_YORK"],
            max_holding_minutes=4320,
            setup_expiry_minutes=240,
            pending_order_expiry_minutes=720,
            allow_overnight=False,  # Requires explicit user activation!
            allow_weekend=False,
            ai_prompt_profile="swing_v1",
            ai_timeout_seconds=20,
            hard_filters={"require_closed_candle": True, "consider_swap_and_gap": True},
            optional_filters={"use_ema_filter": False, "use_rsi_filter": False, "use_adx_filter": False},
        ),
    }
