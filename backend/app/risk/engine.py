"""Risk Engine — Independent Final Authority & Five-Mode Risk Configuration Engine (DBS TRADE v2.0.3).

Supports five backend-enforced Risk Operating Modes:
1. PROTECTED  — Full configurable risk limits enforced.
2. BALANCED   — Moderate editable preset limits enforced.
3. AGGRESSIVE — Relaxed / selectively disabled configurable limits (requires acknowledgment).
4. CUSTOM     — Individual parameter values & per-parameter enable/disable switches.
5. OFF        — All user-configurable Risk Management Center policies disabled (requires acknowledgment),
                while ALL mandatory technical, broker, authentication, margin, precision, staleness,
                idempotency, and Single Active Trade Cycle Lock validations remain strictly enforced.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.lot.calculator import BrokerSymbolSpec, LotCalculationResult, calculate_and_validate_lot
from app.market_data.validator import is_market_data_stale


class RiskOperatingMode(StrEnum):
    PROTECTED = "PROTECTED"
    BALANCED = "BALANCED"
    AGGRESSIVE = "AGGRESSIVE"
    CUSTOM = "CUSTOM"
    OFF = "OFF"


CONFIGURABLE_RISK_POLICIES: tuple[str, ...] = (
    "max_risk_per_trade_pct",
    "max_daily_loss_pct",
    "max_weekly_loss_pct",
    "max_drawdown_pct",
    "min_risk_reward",
    "max_consecutive_losses",
    "max_spread_points",
    "max_slippage_points",
    "max_margin_usage_pct",
    "min_margin_level_pct",
    "max_holding_minutes",
    "allow_overnight",
    "allow_weekend",
)

MANDATORY_TECHNICAL_PROTECTIONS: tuple[str, ...] = (
    "MT5_AUTHENTICATION_AND_HMAC",
    "USER_AUTHORIZATION_AND_OWNERSHIP",
    "EXACT_BROKER_SYMBOL_AND_SPECS",
    "BROKER_VOLUME_PRECISION_AND_STEP",
    "BROKER_REQUIRED_MARGIN_CHECK",
    "VALID_ORDER_PRICE_AND_SL_TP_GEOMETRY",
    "BROKER_STOPS_AND_FREEZE_LEVEL",
    "MARKET_DATA_INTEGRITY_AND_FRESHNESS",
    "DUPLICATE_ORDER_PREVENTION_IDEMPOTENCY",
    "SINGLE_ACTIVE_TRADE_CYCLE_LOCK",
    "BROKER_EXECUTION_CONFIRMATION",
    "EMERGENCY_STOP_CIRCUIT_BREAKER",
    "DATABASE_CONSISTENCY_AND_AUDIT_LOGGING",
)

BALANCED_PRESET_VALUES: dict[str, Any] = {
    "max_risk_per_trade_pct": 2.0,
    "max_daily_loss_pct": 5.0,
    "max_weekly_loss_pct": 10.0,
    "max_drawdown_pct": 10.0,
    "min_risk_reward": 2.0,
    "max_consecutive_losses": 3,
    "max_margin_usage_pct": 30.0,
    "min_margin_level_pct": 300.0,
    "max_holding_minutes": 360,
    "allow_overnight": False,
    "allow_weekend": False,
}

RISK_MODE_CATALOG: list[dict[str, Any]] = [
    {
        "mode": RiskOperatingMode.PROTECTED.value,
        "title": "PROTECTED",
        "banner": "PROTECTED MODE ACTIVE",
        "color": "green",
        "description": "Konfigurasi perlindungan risiko sesuai batas yang ditetapkan.",
        "behavior": "Seluruh batas risiko yang dikonfigurasi aktif penuh bersama validasi teknis broker.",
        "requires_confirmation": False,
    },
    {
        "mode": RiskOperatingMode.BALANCED.value,
        "title": "BALANCED",
        "banner": "BALANCED MODE ACTIVE",
        "color": "blue",
        "description": "Preset risiko moderat yang dapat disesuaikan.",
        "behavior": "Preset awal moderat (Risk 2%, Daily 5%, Weekly 10%, DD 10%, RR 2.0, Margin 30%/300%) yang dapat diedit.",
        "requires_confirmation": False,
        "suggested_preset": BALANCED_PRESET_VALUES,
    },
    {
        "mode": RiskOperatingMode.AGGRESSIVE.value,
        "title": "AGGRESSIVE",
        "banner": "AGGRESSIVE MODE ACTIVE — ELEVATED RISK",
        "color": "amber",
        "description": "Batas risiko lebih longgar untuk pengguna berpengalaman.",
        "behavior": "Mengizinkan pelonggaran batas risiko dan menonaktifkan kebijakan opsional tertentu secara selektif.",
        "requires_confirmation": True,
    },
    {
        "mode": RiskOperatingMode.CUSTOM.value,
        "title": "CUSTOM",
        "banner": "CUSTOM MODE ACTIVE",
        "color": "neutral",
        "description": "Atur parameter risiko secara manual.",
        "behavior": "Kontrol individual nilai serta status aktif/nonaktif untuk setiap parameter risiko.",
        "requires_confirmation": False,
    },
    {
        "mode": RiskOperatingMode.OFF.value,
        "title": "RISK MANAGEMENT OFF",
        "banner": "RISK MANAGEMENT DISABLED",
        "color": "red",
        "description": "Nonaktifkan seluruh batas risiko konfigurasi pada Risk Management Center.",
        "behavior": "Seluruh kebijakan batas risiko strategi dimatikan; validasi teknis MT5, margin broker, dan Single Active Cycle Lock tetap aktif.",
        "requires_confirmation": True,
    },
]

MODE_BANNER_MAP: dict[str, str] = {item["mode"]: item["banner"] for item in RISK_MODE_CATALOG}


@dataclass
class EffectiveRiskConfig:
    risk_mode: str
    status_banner: str
    is_risk_off: bool
    display_notice: str
    enabled_policies: list[str]
    relaxed_policies: list[str]
    disabled_policies: list[str]
    mandatory_protections: list[str]
    effective_values: dict[str, Any]
    parameter_states: dict[str, bool]

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk_mode": self.risk_mode,
            "status_banner": self.status_banner,
            "is_risk_off": self.is_risk_off,
            "display_notice": self.display_notice,
            "enabled_policies": self.enabled_policies,
            "relaxed_policies": self.relaxed_policies,
            "disabled_policies": self.disabled_policies,
            "mandatory_protections": self.mandatory_protections,
            "effective_values": self.effective_values,
            "parameter_states": self.parameter_states,
        }


def resolve_effective_risk_config(
    *,
    risk_mode: str = "PROTECTED",
    values: dict[str, Any] | None = None,
    parameter_states: dict[str, bool] | None = None,
) -> EffectiveRiskConfig:
    """Resolve the authoritative backend effective risk configuration for a given mode & user settings."""
    mode = (risk_mode or RiskOperatingMode.PROTECTED.value).upper()
    if mode not in MODE_BANNER_MAP:
        mode = RiskOperatingMode.PROTECTED.value

    raw_vals = dict(values or {})
    raw_states = dict(parameter_states or {})
    is_off = mode == RiskOperatingMode.OFF.value

    resolved_states: dict[str, bool] = {}
    enabled: list[str] = []
    relaxed: list[str] = []
    disabled: list[str] = []

    for policy in CONFIGURABLE_RISK_POLICIES:
        if is_off:
            resolved_states[policy] = False
            disabled.append(policy)
        elif mode in (RiskOperatingMode.CUSTOM.value, RiskOperatingMode.AGGRESSIVE.value):
            is_on = bool(raw_states.get(policy, True))
            resolved_states[policy] = is_on
            if is_on:
                enabled.append(policy)
                if mode == RiskOperatingMode.AGGRESSIVE.value:
                    relaxed.append(policy)
            else:
                disabled.append(policy)
        else:
            resolved_states[policy] = True
            enabled.append(policy)

    notice = (
        "RISK MANAGEMENT CHECKS DISABLED BY USER"
        if is_off
        else (
            "AGGRESSIVE MODE ACTIVE — ELEVATED RISK"
            if mode == RiskOperatingMode.AGGRESSIVE.value
            else MODE_BANNER_MAP[mode]
        )
    )
    return EffectiveRiskConfig(
        risk_mode=mode,
        status_banner=MODE_BANNER_MAP[mode],
        is_risk_off=is_off,
        display_notice=notice,
        enabled_policies=enabled,
        relaxed_policies=relaxed,
        disabled_policies=disabled,
        mandatory_protections=list(MANDATORY_TECHNICAL_PROTECTIONS),
        effective_values=raw_vals,
        parameter_states=resolved_states,
    )


@dataclass
class RiskInputContext:
    environment: str  # DEMO | LIVE
    auto_trading_enabled: bool
    live_trading_enabled: bool
    live_risk_confirmed: bool
    emergency_stop_active: bool
    ea_online: bool
    reconciliation_ok: bool

    order_type: str  # BUY_LIMIT | SELL_LIMIT | BUY_NOW | SELL_NOW
    direction: str  # BUY | SELL
    entry_price: float
    stop_loss: float
    take_profit: float
    current_bid: float | None
    current_ask: float | None
    current_spread_points: float
    latest_candle_utc: datetime | None
    market_data_max_age_seconds: int

    balance: float
    equity: float
    margin_used: float
    free_margin: float
    open_positions_count: int
    pending_orders_count: int

    daily_loss_pct: float
    weekly_loss_pct: float
    drawdown_pct: float
    consecutive_losses: int

    broker_spec: BrokerSymbolSpec | None

    # Risk Settings (must be explicitly configured by user unless OFF acknowledged)
    risk_configured_by_user: bool
    require_stop_loss: bool
    min_risk_reward: float | None
    max_risk_per_trade_pct: float | None
    max_daily_loss_pct: float | None
    max_weekly_loss_pct: float | None
    max_drawdown_pct: float | None
    max_consecutive_losses: int | None
    max_spread_points: float | None
    max_margin_usage_pct: float | None
    min_margin_level_pct: float | None
    allow_overnight: bool
    allow_weekend: bool

    # Lot Settings (must be explicitly configured by user)
    lot_configured_by_user: bool
    lot_mode: str  # MANUAL | AUTO
    manual_lot_size: float | None
    auto_lot_basis: str
    auto_risk_percent: float | None

    # v2.0.2 opt-in Market Execution & Pending Modification safety gates (all default OFF/False)
    allow_market_execution: bool = False
    live_market_execution_confirmed: bool = False
    max_market_slippage_points: float | None = None
    is_pending_modification: bool = False

    # v2.0.3 Five-Mode Risk Control (default PROTECTED for 100% backward compatibility)
    risk_mode: str = RiskOperatingMode.PROTECTED.value
    parameter_states: dict[str, bool] = field(default_factory=dict)
    off_acknowledged: bool = False

    now_utc: datetime | None = None


@dataclass
class RiskDecision:
    approved: bool
    lot_result: LotCalculationResult | None
    checks_passed: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)
    # v2.0.3 additive explainability & audit fields
    risk_mode: str = RiskOperatingMode.PROTECTED.value
    disabled_policies: list[str] = field(default_factory=list)
    mandatory_checks: list[str] = field(default_factory=list)
    audit_label: str = "RISK_ENGINE_VALIDATED"
    display_notice: str = "PROTECTED MODE ACTIVE"


class RiskEngine:
    """Deterministic final risk & mandatory technical gatekeeper."""

    def evaluate(self, ctx: RiskInputContext) -> RiskDecision:
        passed: list[str] = []
        mandatory: list[str] = []
        rejected: list[str] = []
        disabled_policies: list[str] = []
        now = ctx.now_utc or datetime.now(UTC)

        mode = (ctx.risk_mode or RiskOperatingMode.PROTECTED.value).upper()
        if mode not in MODE_BANNER_MAP:
            mode = RiskOperatingMode.PROTECTED.value
        is_risk_off = mode == RiskOperatingMode.OFF.value

        def _policy_enabled(policy_name: str) -> bool:
            if is_risk_off:
                if policy_name not in disabled_policies:
                    disabled_policies.append(policy_name)
                return False
            if mode in (RiskOperatingMode.CUSTOM.value, RiskOperatingMode.AGGRESSIVE.value):
                if not bool(ctx.parameter_states.get(policy_name, True)):
                    if policy_name not in disabled_policies:
                        disabled_policies.append(policy_name)
                    return False
            return True

        # ===================================================================
        # MANDATORY TECHNICAL & BROKER VALIDATIONS (ALWAYS ACTIVE EVEN IN OFF)
        # ===================================================================

        # 1. Global controls & environment safety
        if ctx.emergency_stop_active:
            rejected.append("EMERGENCY_STOP_ACTIVE")
        else:
            passed.append("EMERGENCY_STOP_INACTIVE")
            mandatory.append("EMERGENCY_STOP_INACTIVE")

        if not ctx.auto_trading_enabled:
            rejected.append("AUTO_TRADING_DISABLED")
        else:
            passed.append("AUTO_TRADING_ENABLED")
            mandatory.append("AUTO_TRADING_ENABLED")

        if ctx.environment.upper() == "LIVE":
            if not ctx.live_trading_enabled or not ctx.live_risk_confirmed:
                rejected.append("LIVE_TRADING_NOT_EXPLICITLY_CONFIRMED")
            else:
                passed.append("LIVE_TRADING_CONFIRMED")
                mandatory.append("LIVE_TRADING_CONFIRMED")
        else:
            passed.append("DEMO_ENVIRONMENT")
            mandatory.append("DEMO_ENVIRONMENT")

        # 2. Connectivity & broker reconciliation integrity (fail-closed)
        if not ctx.ea_online:
            rejected.append("MT5_EA_OFFLINE")
        else:
            passed.append("MT5_EA_ONLINE")
            mandatory.append("MT5_EA_ONLINE")

        if not ctx.reconciliation_ok:
            rejected.append("BROKER_RECONCILIATION_UNVERIFIED")
        else:
            passed.append("BROKER_RECONCILIATION_OK")
            mandatory.append("BROKER_RECONCILIATION_OK")

        # 3. User-configured Risk & Lot mandatory check
        if is_risk_off:
            if not ctx.off_acknowledged:
                rejected.append("RISK_MODE_OFF_NOT_ACKNOWLEDGED")
            else:
                passed.append("RISK_MODE_OFF_CONFIGURABLE_POLICIES_DISABLED")
        elif not ctx.risk_configured_by_user:
            rejected.append("RISK_SETTINGS_NOT_CONFIRMED_BY_USER")
        else:
            passed.append("RISK_SETTINGS_CONFIRMED")

        if not ctx.lot_configured_by_user:
            rejected.append("LOT_SETTINGS_NOT_CONFIRMED_BY_USER")
        else:
            passed.append("LOT_SETTINGS_CONFIRMED")
            mandatory.append("LOT_SETTINGS_CONFIRMED")

        # 4. Order Type Validation (Pending Limit default; Market Execution opt-in)
        is_market_order = ctx.order_type in ("BUY_NOW", "SELL_NOW")
        if ctx.order_type in ("BUY_LIMIT", "SELL_LIMIT"):
            if (ctx.direction == "BUY" and ctx.order_type != "BUY_LIMIT") or (
                ctx.direction == "SELL" and ctx.order_type != "SELL_LIMIT"
            ):
                rejected.append("ORDER_TYPE_DIRECTION_MISMATCH")
            else:
                passed.append("PENDING_LIMIT_ORDER_ONLY")
                mandatory.append("ORDER_TYPE_VERIFIED")
        elif is_market_order:
            if not ctx.allow_market_execution:
                rejected.append(f"MARKET_EXECUTION_DISABLED:{ctx.order_type}")
            elif ctx.environment.upper() == "LIVE" and not ctx.live_market_execution_confirmed:
                rejected.append("LIVE_MARKET_EXECUTION_NOT_EXPLICITLY_CONFIRMED")
            elif (ctx.direction == "BUY" and ctx.order_type != "BUY_NOW") or (
                ctx.direction == "SELL" and ctx.order_type != "SELL_NOW"
            ):
                rejected.append("ORDER_TYPE_DIRECTION_MISMATCH")
            else:
                passed.append("OPT_IN_MARKET_EXECUTION_AUTHORIZED")
                mandatory.append("ORDER_TYPE_VERIFIED")
        else:
            rejected.append(f"FORBIDDEN_ORDER_TYPE:{ctx.order_type}")

        # 5. Single Active Trade Cycle Lock exposure cap (ALWAYS ACTIVE!)
        if ctx.open_positions_count > 0 or (
            ctx.pending_orders_count > (1 if ctx.is_pending_modification else 0)
        ):
            rejected.append(
                f"EXISTING_BROKER_EXPOSURE (open={ctx.open_positions_count}, pending={ctx.pending_orders_count})"
            )
        else:
            passed.append("ZERO_EXISTING_EXPOSURE")
            mandatory.append("SINGLE_ACTIVE_TRADE_CYCLE_VERIFIED")

        # 6. Market data freshness (MANDATORY) & configurable spread guard
        if is_market_data_stale(ctx.latest_candle_utc, max_age_seconds=ctx.market_data_max_age_seconds, now_utc=now):
            rejected.append("MARKET_DATA_STALE")
        else:
            passed.append("MARKET_DATA_FRESH")
            mandatory.append("MARKET_DATA_FRESH")

        if _policy_enabled("max_spread_points"):
            if ctx.max_spread_points is not None and ctx.current_spread_points > ctx.max_spread_points:
                rejected.append(f"SPREAD_EXCEEDS_MAX ({ctx.current_spread_points} > {ctx.max_spread_points})")
            else:
                passed.append("SPREAD_WITHIN_LIMIT")

        # 7. Configurable Weekend & Overnight policy
        if _policy_enabled("allow_weekend"):
            if not ctx.allow_weekend and now.weekday() >= 5:
                rejected.append("WEEKEND_TRADING_BLOCKED")
            else:
                passed.append("WEEKEND_POLICY_OK")
        _policy_enabled("allow_overnight")
        _policy_enabled("max_holding_minutes")

        # 8. Mandatory Stop Loss, Take Profit, Finite Sanity, Pending Price Side & Broker Stops Level
        sl_valid = True
        if not all(
            math.isfinite(v) for v in (ctx.entry_price, ctx.stop_loss, ctx.take_profit)
        ) or ctx.entry_price <= 0 or ctx.take_profit <= 0:
            rejected.append("NON_FINITE_OR_NON_POSITIVE_PRICES")
            sl_valid = False
        elif ctx.require_stop_loss and (ctx.stop_loss is None or ctx.stop_loss <= 0):
            rejected.append("STOP_LOSS_MANDATORY")
            sl_valid = False
        elif ctx.direction == "BUY" and not (ctx.stop_loss < ctx.entry_price < ctx.take_profit):
            rejected.append("INVALID_BUY_LIMIT_PRICE_GEOMETRY")
            sl_valid = False
        elif ctx.direction == "SELL" and not (ctx.take_profit < ctx.entry_price < ctx.stop_loss):
            rejected.append("INVALID_SELL_LIMIT_PRICE_GEOMETRY")
            sl_valid = False

        # Mandatory anti-hallucination sanity ceiling against live market quote (ALWAYS ACTIVE — AI-007)
        if sl_valid:
            live_ref = (
                ctx.current_ask
                if (ctx.direction == "BUY" and ctx.current_ask and ctx.current_ask > 0)
                else (ctx.current_bid if (ctx.current_bid and ctx.current_bid > 0) else None)
            )
            if live_ref is not None and math.isfinite(live_ref) and live_ref > 0:
                if abs(ctx.entry_price - live_ref) / live_ref > 0.15:
                    rejected.append("ENTRY_PRICE_OUTSIDE_MARKET_SANITY_BOUNDS")
                    sl_valid = False
                if abs(ctx.take_profit - ctx.entry_price) / ctx.entry_price > 0.25:
                    rejected.append("TAKE_PROFIT_OUTSIDE_MARKET_SANITY_BOUNDS")
                    sl_valid = False
                if abs(ctx.entry_price - ctx.stop_loss) / ctx.entry_price > 0.20:
                    rejected.append("STOP_LOSS_OUTSIDE_MARKET_SANITY_BOUNDS")
                    sl_valid = False

        # Ensure pending limit is strictly on valid limit side + stops_level of current market quote (TRD-015)
        min_stop_dist = (
            ctx.broker_spec.stops_level_points * ctx.broker_spec.point
            if (ctx.broker_spec and ctx.broker_spec.stops_level_points > 0)
            else 0.0
        )
        if sl_valid and ctx.order_type == "BUY_LIMIT" and ctx.current_ask is not None:
            if ctx.entry_price >= ctx.current_ask:
                rejected.append(
                    f"BUY_LIMIT_PRICE_NOT_BELOW_ASK (entry={ctx.entry_price}, ask={ctx.current_ask})"
                )
            elif min_stop_dist > 0 and (ctx.current_ask - ctx.entry_price) < min_stop_dist:
                rejected.append("BUY_LIMIT_CLOSER_THAN_BROKER_STOPS_LEVEL")
        if sl_valid and ctx.order_type == "SELL_LIMIT" and ctx.current_bid is not None:
            if ctx.entry_price <= ctx.current_bid:
                rejected.append(
                    f"SELL_LIMIT_PRICE_NOT_ABOVE_BID (entry={ctx.entry_price}, bid={ctx.current_bid})"
                )
            elif min_stop_dist > 0 and (ctx.entry_price - ctx.current_bid) < min_stop_dist:
                rejected.append("SELL_LIMIT_CLOSER_THAN_BROKER_STOPS_LEVEL")

        # Market execution requires live verified broker Bid/Ask (MANDATORY) + configurable slippage policy
        if sl_valid and is_market_order:
            if ctx.current_bid is None or ctx.current_ask is None or ctx.current_bid <= 0 or ctx.current_ask <= 0:
                rejected.append("MARKET_EXECUTION_MISSING_LIVE_QUOTE")
            else:
                mandatory.append("LIVE_BROKER_QUOTE_VERIFIED")
                if _policy_enabled("max_slippage_points"):
                    if ctx.max_market_slippage_points is not None and ctx.broker_spec and ctx.broker_spec.point > 0:
                        ref_price = ctx.current_ask if ctx.order_type == "BUY_NOW" else ctx.current_bid
                        slippage_pts = abs(ctx.entry_price - ref_price) / ctx.broker_spec.point
                        if slippage_pts > ctx.max_market_slippage_points:
                            rejected.append(
                                f"MARKET_SLIPPAGE_EXCEEDS_MAX ({slippage_pts:.1f} > {ctx.max_market_slippage_points:.1f} pts)"
                            )
                        else:
                            passed.append("MARKET_SLIPPAGE_WITHIN_LIMIT")
        elif is_risk_off:
            _policy_enabled("max_slippage_points")

        # Broker stops_level is a MANDATORY broker constraint (ALWAYS ACTIVE)
        if sl_valid and ctx.broker_spec and ctx.broker_spec.stops_level_points > 0:
            min_stop_dist = ctx.broker_spec.stops_level_points * ctx.broker_spec.point
            if abs(ctx.entry_price - ctx.stop_loss) < min_stop_dist:
                rejected.append("SL_CLOSER_THAN_BROKER_STOPS_LEVEL")
            if abs(ctx.take_profit - ctx.entry_price) < min_stop_dist:
                rejected.append("TP_CLOSER_THAN_BROKER_STOPS_LEVEL")

        if sl_valid:
            mandatory.append("PRICE_GEOMETRY_AND_BROKER_STOPS_OK")
            if _policy_enabled("min_risk_reward"):
                rr = abs(ctx.take_profit - ctx.entry_price) / abs(ctx.entry_price - ctx.stop_loss)
                if ctx.min_risk_reward is not None and rr < ctx.min_risk_reward:
                    rejected.append(f"RR_BELOW_MINIMUM ({rr:.2f} < {ctx.min_risk_reward:.2f})")
                else:
                    passed.append("PRICE_GEOMETRY_AND_RR_OK")

        # 9. Configurable Drawdown, Daily/Weekly Loss, Consecutive Losses
        if _policy_enabled("max_daily_loss_pct"):
            if ctx.max_daily_loss_pct is not None and ctx.daily_loss_pct >= ctx.max_daily_loss_pct:
                rejected.append(
                    f"DAILY_LOSS_LIMIT_REACHED ({ctx.daily_loss_pct:.2f}% >= {ctx.max_daily_loss_pct:.2f}%)"
                )
            else:
                passed.append("DAILY_LOSS_OK")

        if _policy_enabled("max_weekly_loss_pct"):
            if ctx.max_weekly_loss_pct is not None and ctx.weekly_loss_pct >= ctx.max_weekly_loss_pct:
                rejected.append(
                    f"WEEKLY_LOSS_LIMIT_REACHED ({ctx.weekly_loss_pct:.2f}% >= {ctx.max_weekly_loss_pct:.2f}%)"
                )
            else:
                passed.append("WEEKLY_LOSS_OK")

        if _policy_enabled("max_drawdown_pct"):
            if ctx.max_drawdown_pct is not None and ctx.drawdown_pct >= ctx.max_drawdown_pct:
                rejected.append(
                    f"MAX_DRAWDOWN_REACHED ({ctx.drawdown_pct:.2f}% >= {ctx.max_drawdown_pct:.2f}%)"
                )
            else:
                passed.append("DRAWDOWN_OK")

        if _policy_enabled("max_consecutive_losses"):
            if ctx.max_consecutive_losses is not None and ctx.consecutive_losses >= ctx.max_consecutive_losses:
                rejected.append(
                    f"MAX_CONSECUTIVE_LOSSES_REACHED ({ctx.consecutive_losses} >= {ctx.max_consecutive_losses})"
                )
            else:
                passed.append("CONSECUTIVE_LOSSES_OK")

        # 10. MANDATORY Broker Lot & Margin Validation (volume min/max/step + free_margin)
        lot_res = calculate_and_validate_lot(
            lot_mode=ctx.lot_mode,
            manual_lot_size=ctx.manual_lot_size,
            auto_lot_basis=ctx.auto_lot_basis,
            auto_risk_percent=ctx.auto_risk_percent,
            balance=ctx.balance,
            equity=ctx.equity,
            free_margin=ctx.free_margin,
            entry_price=ctx.entry_price,
            stop_loss=ctx.stop_loss,
            broker_spec=ctx.broker_spec,
        )
        if not lot_res.valid:
            rejected.extend(lot_res.rejection_reasons)
        else:
            passed.append(f"LOT_VALIDATED:{lot_res.lot_mode}:{lot_res.calculated_lot}")
            mandatory.append(f"BROKER_LOT_AND_MARGIN_VALIDATED:{lot_res.calculated_lot}")

            if _policy_enabled("max_risk_per_trade_pct"):
                if (
                    ctx.max_risk_per_trade_pct is not None
                    and lot_res.estimated_risk_percent is not None
                    and lot_res.estimated_risk_percent > ctx.max_risk_per_trade_pct
                ):
                    rejected.append(
                        f"RISK_PER_TRADE_EXCEEDS_MAX ({lot_res.estimated_risk_percent:.2f}% > {ctx.max_risk_per_trade_pct:.2f}%)"
                    )
                else:
                    passed.append("RISK_PER_TRADE_OK")

            if lot_res.estimated_margin is not None and ctx.equity > 0:
                projected_margin = ctx.margin_used + lot_res.estimated_margin
                usage_pct = (projected_margin / ctx.equity) * 100.0
                if _policy_enabled("max_margin_usage_pct"):
                    if ctx.max_margin_usage_pct is not None and usage_pct > ctx.max_margin_usage_pct:
                        rejected.append(
                            f"MARGIN_USAGE_EXCEEDS_MAX ({usage_pct:.2f}% > {ctx.max_margin_usage_pct:.2f}%)"
                        )
                margin_level = (ctx.equity / projected_margin * 100.0) if projected_margin > 0 else 99999.0
                if _policy_enabled("min_margin_level_pct"):
                    if ctx.min_margin_level_pct is not None and margin_level < ctx.min_margin_level_pct:
                        rejected.append(
                            f"MARGIN_LEVEL_BELOW_MIN ({margin_level:.1f}% < {ctx.min_margin_level_pct:.1f}%)"
                        )
            elif is_risk_off:
                _policy_enabled("max_margin_usage_pct")
                _policy_enabled("min_margin_level_pct")

        return RiskDecision(
            approved=len(rejected) == 0 and lot_res.valid,
            lot_result=lot_res,
            checks_passed=passed,
            rejection_reasons=rejected,
            risk_mode=mode,
            disabled_policies=disabled_policies,
            mandatory_checks=mandatory,
            audit_label="RISK_MODE_OFF" if is_risk_off else "RISK_ENGINE_VALIDATED",
            display_notice=(
                "RISK MANAGEMENT CHECKS DISABLED BY USER"
                if is_risk_off
                else MODE_BANNER_MAP[mode]
            ),
        )


risk_engine = RiskEngine()
