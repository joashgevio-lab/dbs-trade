"""Independent Trading Mode Profiles: SCALPING, INTRADAY, SWING.

Parameters are completely isolated per mode. Changing one mode never mutates another.
Supports regime-adaptive module weights, exhaustion thresholds, stale pending invalidation,
and dynamic broker spread filtering per mode.
"""

from __future__ import annotations

from copy import deepcopy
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

    # Regime-adaptive & momentum continuation parameters (isolated per mode)
    regime_module_weights: dict[str, dict[str, float]] = field(default_factory=dict)
    swing_left: int = 2
    swing_right: int = 2
    use_confirmation_tf_primary_bias: bool = False
    exhaustion_atr_mult: float = 3.5
    exhaustion_max_bars: int = 6
    stale_pending_max_bars: int = 5
    stale_pending_runaway_atr: float = 1.5
    dynamic_spread_enabled: bool = True
    dynamic_spread_floor_points: float = 20.0
    dynamic_spread_hard_cap_points: float = 50.0
    dynamic_spread_median_mult: float = 1.6
    adaptive_entry_min_offset_atr: float = 0.08
    adaptive_entry_impulse_fallback_atr: float = 0.22


def default_mode_configs() -> dict[str, ModeConfig]:
    """Return safe, independent baseline configurations for all 3 trading modes."""
    scalping_trend_weights = {
        "MARKET_STRUCTURE": 20.0,
        "MOMENTUM_CONTINUATION": 25.0,
        "BREAK_RETEST": 20.0,
        "DISPLACEMENT": 15.0,
        "MTF_ALIGNMENT": 15.0,
        "FVG": 10.0,
        "LIQUIDITY_SWEEP": 5.0,
        "CISD": 5.0,
        "ORDER_BLOCK": 5.0,
        "PREMIUM_DISCOUNT": 5.0,
    }
    scalping_range_weights = {
        "LIQUIDITY_SWEEP": 25.0,
        "CISD": 25.0,
        "FVG": 15.0,
        "MARKET_STRUCTURE": 15.0,
        "PREMIUM_DISCOUNT": 10.0,
        "DISPLACEMENT": 10.0,
        "MTF_ALIGNMENT": 10.0,
        "MOMENTUM_CONTINUATION": 5.0,
        "BREAK_RETEST": 10.0,
        "ORDER_BLOCK": 10.0,
    }

    intraday_trend_weights = {
        "MARKET_STRUCTURE": 25.0,
        "FVG": 15.0,
        "ORDER_BLOCK": 15.0,
        "BREAK_RETEST": 15.0,
        "MOMENTUM_CONTINUATION": 15.0,
        "DISPLACEMENT": 10.0,
        "MTF_ALIGNMENT": 20.0,
        "LIQUIDITY_SWEEP": 10.0,
        "CISD": 10.0,
        "PREMIUM_DISCOUNT": 10.0,
    }
    intraday_range_weights = {
        "LIQUIDITY_SWEEP": 25.0,
        "CISD": 20.0,
        "PREMIUM_DISCOUNT": 15.0,
        "FVG": 15.0,
        "ORDER_BLOCK": 15.0,
        "MARKET_STRUCTURE": 15.0,
        "MTF_ALIGNMENT": 15.0,
        "DISPLACEMENT": 10.0,
        "MOMENTUM_CONTINUATION": 5.0,
        "BREAK_RETEST": 10.0,
    }

    swing_trend_weights = {
        "MARKET_STRUCTURE": 25.0,
        "ORDER_BLOCK": 20.0,
        "PREMIUM_DISCOUNT": 15.0,
        "FVG": 15.0,
        "MTF_ALIGNMENT": 25.0,
        "BREAK_RETEST": 15.0,
        "LIQUIDITY_SWEEP": 15.0,
        "DISPLACEMENT": 10.0,
        "MOMENTUM_CONTINUATION": 10.0,
        "CISD": 10.0,
    }
    swing_range_weights = {
        "LIQUIDITY_SWEEP": 25.0,
        "ORDER_BLOCK": 20.0,
        "PREMIUM_DISCOUNT": 20.0,
        "FVG": 15.0,
        "MTF_ALIGNMENT": 20.0,
        "MARKET_STRUCTURE": 15.0,
        "CISD": 15.0,
        "BREAK_RETEST": 10.0,
        "MOMENTUM_CONTINUATION": 5.0,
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
                "MOMENTUM_CONTINUATION",
                "BREAK_RETEST",
                "DISPLACEMENT",
                "FVG",
                "LIQUIDITY_SWEEP",
                "CISD",
                "MTF_ALIGNMENT",
                "PREMIUM_DISCOUNT",
            ],
            module_weights=dict(scalping_trend_weights),
            regime_module_weights={
                "TREND_IMPULSE": dict(scalping_trend_weights),
                "TREND_PULLBACK": dict(scalping_trend_weights),
                "RANGE": dict(scalping_range_weights),
                "EXHAUSTION": dict(scalping_range_weights),
            },
            score_threshold=60.0,
            confluence_threshold=3,
            min_risk_reward=1.5,
            sl_method="SWING_ATR_BUFFER",
            tp_method="LIQUIDITY_RR",
            atr_period=14,
            atr_multiplier=0.8,
            max_spread_points=45.0,
            allowed_sessions=["ASIA", "LONDON", "NEW_YORK", "LONDON_NY_OVERLAP"],
            max_holding_minutes=45,
            setup_expiry_minutes=15,
            pending_order_expiry_minutes=15,
            allow_overnight=False,
            allow_weekend=False,
            ai_prompt_profile="scalping_v2",
            ai_timeout_seconds=5,
            hard_filters={"require_closed_candle": True, "max_latency_ms": 250},
            optional_filters={"use_ema_filter": False, "use_rsi_filter": False, "use_adx_filter": False},
            swing_left=2,
            swing_right=1,
            use_confirmation_tf_primary_bias=True,
            exhaustion_atr_mult=2.8,
            exhaustion_max_bars=5,
            stale_pending_max_bars=3,
            stale_pending_runaway_atr=1.2,
            dynamic_spread_enabled=True,
            dynamic_spread_floor_points=20.0,
            dynamic_spread_hard_cap_points=45.0,
            dynamic_spread_median_mult=1.6,
            adaptive_entry_min_offset_atr=0.08,
            adaptive_entry_impulse_fallback_atr=0.22,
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
                "BREAK_RETEST",
                "MOMENTUM_CONTINUATION",
            ],
            module_weights=dict(intraday_trend_weights),
            regime_module_weights={
                "TREND_IMPULSE": dict(intraday_trend_weights),
                "TREND_PULLBACK": dict(intraday_trend_weights),
                "RANGE": dict(intraday_range_weights),
                "EXHAUSTION": dict(intraday_range_weights),
            },
            score_threshold=70.0,
            confluence_threshold=3,
            min_risk_reward=2.0,
            sl_method="SWING_ATR_BUFFER",
            tp_method="LIQUIDITY_RR",
            atr_period=14,
            atr_multiplier=1.0,
            max_spread_points=50.0,
            allowed_sessions=["LONDON", "NEW_YORK", "LONDON_NY_OVERLAP"],
            max_holding_minutes=360,
            setup_expiry_minutes=45,
            pending_order_expiry_minutes=90,
            allow_overnight=False,
            allow_weekend=False,
            ai_prompt_profile="intraday_v2",
            ai_timeout_seconds=12,
            hard_filters={"require_closed_candle": True},
            optional_filters={"use_ema_filter": False, "use_rsi_filter": False, "use_adx_filter": False},
            swing_left=2,
            swing_right=2,
            use_confirmation_tf_primary_bias=False,
            exhaustion_atr_mult=3.5,
            exhaustion_max_bars=6,
            stale_pending_max_bars=5,
            stale_pending_runaway_atr=1.5,
            dynamic_spread_enabled=True,
            dynamic_spread_floor_points=25.0,
            dynamic_spread_hard_cap_points=50.0,
            dynamic_spread_median_mult=1.6,
            adaptive_entry_min_offset_atr=0.10,
            adaptive_entry_impulse_fallback_atr=0.28,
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
                "BREAK_RETEST",
            ],
            module_weights=dict(swing_trend_weights),
            regime_module_weights={
                "TREND_IMPULSE": dict(swing_trend_weights),
                "TREND_PULLBACK": dict(swing_trend_weights),
                "RANGE": dict(swing_range_weights),
                "EXHAUSTION": dict(swing_range_weights),
            },
            score_threshold=70.0,
            confluence_threshold=3,
            min_risk_reward=2.5,
            sl_method="SWING_ATR_BUFFER",
            tp_method="LIQUIDITY_RR",
            atr_period=14,
            atr_multiplier=1.5,
            max_spread_points=70.0,
            allowed_sessions=["ASIA", "LONDON", "NEW_YORK"],
            max_holding_minutes=4320,
            setup_expiry_minutes=240,
            pending_order_expiry_minutes=720,
            allow_overnight=False,  # Requires explicit user activation!
            allow_weekend=False,
            ai_prompt_profile="swing_v2",
            ai_timeout_seconds=18,
            hard_filters={"require_closed_candle": True, "consider_swap_and_gap": True},
            optional_filters={"use_ema_filter": False, "use_rsi_filter": False, "use_adx_filter": False},
            swing_left=3,
            swing_right=2,
            use_confirmation_tf_primary_bias=False,
            exhaustion_atr_mult=4.0,
            exhaustion_max_bars=7,
            stale_pending_max_bars=4,
            stale_pending_runaway_atr=1.8,
            dynamic_spread_enabled=True,
            dynamic_spread_floor_points=35.0,
            dynamic_spread_hard_cap_points=70.0,
            dynamic_spread_median_mult=1.8,
            adaptive_entry_min_offset_atr=0.12,
            adaptive_entry_impulse_fallback_atr=0.35,
        ),
    }


def resolve_mode_config(mode: str, db_profile: Any | None = None) -> ModeConfig:
    """Resolve an isolated ModeConfig by merging optional DB StrategyModeProfile overrides."""
    defaults = default_mode_configs()
    cfg = deepcopy(defaults.get(mode, defaults["INTRADAY"]))
    if db_profile is None:
        return cfg

    if getattr(db_profile, "entry_timeframe", None):
        cfg.entry_timeframe = db_profile.entry_timeframe
    if getattr(db_profile, "confirmation_timeframe", None):
        cfg.confirmation_timeframe = db_profile.confirmation_timeframe
    if getattr(db_profile, "higher_timeframe", None):
        cfg.higher_timeframe = db_profile.higher_timeframe
    if getattr(db_profile, "active_modules_json", None):
        cfg.active_modules = list(db_profile.active_modules_json)
    if getattr(db_profile, "score_threshold", None) is not None:
        cfg.score_threshold = float(db_profile.score_threshold)
    if getattr(db_profile, "confluence_threshold", None) is not None:
        cfg.confluence_threshold = int(db_profile.confluence_threshold)
    if getattr(db_profile, "min_risk_reward", None) is not None:
        cfg.min_risk_reward = float(db_profile.min_risk_reward)
    if getattr(db_profile, "max_spread_points", None) is not None:
        cfg.max_spread_points = float(db_profile.max_spread_points)
        cfg.dynamic_spread_hard_cap_points = float(db_profile.max_spread_points)
    if getattr(db_profile, "max_holding_minutes", None) is not None:
        cfg.max_holding_minutes = int(db_profile.max_holding_minutes)
    if getattr(db_profile, "setup_expiry_minutes", None) is not None:
        cfg.setup_expiry_minutes = int(db_profile.setup_expiry_minutes)
    if getattr(db_profile, "pending_order_expiry_minutes", None) is not None:
        cfg.pending_order_expiry_minutes = int(db_profile.pending_order_expiry_minutes)
    if getattr(db_profile, "allow_overnight", None) is not None:
        cfg.allow_overnight = bool(db_profile.allow_overnight)
    if getattr(db_profile, "allow_weekend", None) is not None:
        cfg.allow_weekend = bool(db_profile.allow_weekend)
    if getattr(db_profile, "ai_timeout_seconds", None) is not None:
        cfg.ai_timeout_seconds = int(db_profile.ai_timeout_seconds)

    sess_cfg = getattr(db_profile, "session_config_json", None) or {}
    if isinstance(sess_cfg, dict) and sess_cfg.get("allowed_sessions"):
        cfg.allowed_sessions = list(sess_cfg["allowed_sessions"])
    opt_cfg = getattr(db_profile, "optional_filters_json", None)
    if isinstance(opt_cfg, dict) and opt_cfg:
        cfg.optional_filters.update(opt_cfg)
    return cfg
