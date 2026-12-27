"""Risk Engine — Independent Final Authority for DBS TRADE.

AI cannot override, relax, or bypass any rule in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.lot.calculator import BrokerSymbolSpec, LotCalculationResult, calculate_and_validate_lot
from app.market_data.validator import is_market_data_stale


@dataclass
class RiskInputContext:
    environment: str  # DEMO | LIVE
    auto_trading_enabled: bool
    live_trading_enabled: bool
    live_risk_confirmed: bool
    emergency_stop_active: bool
    ea_online: bool
    reconciliation_ok: bool

    order_type: str  # ONLY BUY_LIMIT | SELL_LIMIT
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

    # Risk Settings (must be explicitly configured by user)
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

    now_utc: datetime | None = None


@dataclass
class RiskDecision:
    approved: bool
    lot_result: LotCalculationResult | None
    checks_passed: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)


class RiskEngine:
    """Deterministic final risk gatekeeper."""

    def evaluate(self, ctx: RiskInputContext) -> RiskDecision:
        passed: list[str] = []
        rejected: list[str] = []
        now = ctx.now_utc or datetime.now(UTC)

        # 1. Global controls & environment safety
        if ctx.emergency_stop_active:
            rejected.append("EMERGENCY_STOP_ACTIVE")
        else:
            passed.append("EMERGENCY_STOP_INACTIVE")

        if not ctx.auto_trading_enabled:
            rejected.append("AUTO_TRADING_DISABLED")
        else:
            passed.append("AUTO_TRADING_ENABLED")

        if ctx.environment.upper() == "LIVE":
            if not ctx.live_trading_enabled or not ctx.live_risk_confirmed:
                rejected.append("LIVE_TRADING_NOT_EXPLICITLY_CONFIRMED")
            else:
                passed.append("LIVE_TRADING_CONFIRMED")
        else:
            passed.append("DEMO_ENVIRONMENT")

        # 2. Connectivity & broker reconciliation integrity (fail-closed)
        if not ctx.ea_online:
            rejected.append("MT5_EA_OFFLINE")
        else:
            passed.append("MT5_EA_ONLINE")

        if not ctx.reconciliation_ok:
            rejected.append("BROKER_RECONCILIATION_UNVERIFIED")
        else:
            passed.append("BROKER_RECONCILIATION_OK")

        # 3. User-configured Risk & Lot mandatory check
        if not ctx.risk_configured_by_user:
            rejected.append("RISK_SETTINGS_NOT_CONFIRMED_BY_USER")
        else:
            passed.append("RISK_SETTINGS_CONFIRMED")

        if not ctx.lot_configured_by_user:
            rejected.append("LOT_SETTINGS_NOT_CONFIRMED_BY_USER")
        else:
            passed.append("LOT_SETTINGS_CONFIRMED")

        # 4. Order Type Validation: Pending Limit by default; Market Execution (BUY_NOW/SELL_NOW) ONLY when explicitly opted-in
        is_market_order = ctx.order_type in ("BUY_NOW", "SELL_NOW")
        if ctx.order_type in ("BUY_LIMIT", "SELL_LIMIT"):
            if (ctx.direction == "BUY" and ctx.order_type != "BUY_LIMIT") or (
                ctx.direction == "SELL" and ctx.order_type != "SELL_LIMIT"
            ):
                rejected.append("ORDER_TYPE_DIRECTION_MISMATCH")
            else:
                passed.append("PENDING_LIMIT_ORDER_ONLY")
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
        else:
            rejected.append(f"FORBIDDEN_ORDER_TYPE:{ctx.order_type}")

        # 5. Single active cycle exposure cap (allow pending_orders_count==1 ONLY when modifying the existing pending order)
        if ctx.open_positions_count > 0 or (
            ctx.pending_orders_count > (1 if ctx.is_pending_modification else 0)
        ):
            rejected.append(
                f"EXISTING_BROKER_EXPOSURE (open={ctx.open_positions_count}, pending={ctx.pending_orders_count})"
            )
        else:
            passed.append("ZERO_EXISTING_EXPOSURE")

        # 6. Market data freshness & spread guard
        if is_market_data_stale(ctx.latest_candle_utc, max_age_seconds=ctx.market_data_max_age_seconds, now_utc=now):
            rejected.append("MARKET_DATA_STALE")
        else:
            passed.append("MARKET_DATA_FRESH")

        if ctx.max_spread_points is not None and ctx.current_spread_points > ctx.max_spread_points:
            rejected.append(f"SPREAD_EXCEEDS_MAX ({ctx.current_spread_points} > {ctx.max_spread_points})")
        else:
            passed.append("SPREAD_WITHIN_LIMIT")

        # 7. Weekend guard
        if not ctx.allow_weekend and now.weekday() >= 5:
            rejected.append("WEEKEND_TRADING_BLOCKED")
        else:
            passed.append("WEEKEND_POLICY_OK")

        # 8. Stop Loss, Take Profit, Pending Price Side & RR checks
        sl_valid = True
        if ctx.require_stop_loss and (ctx.stop_loss is None or ctx.stop_loss <= 0):
            rejected.append("STOP_LOSS_MANDATORY")
            sl_valid = False
        elif ctx.direction == "BUY" and not (ctx.stop_loss < ctx.entry_price < ctx.take_profit):
            rejected.append("INVALID_BUY_LIMIT_PRICE_GEOMETRY")
            sl_valid = False
        elif ctx.direction == "SELL" and not (ctx.take_profit < ctx.entry_price < ctx.stop_loss):
            rejected.append("INVALID_SELL_LIMIT_PRICE_GEOMETRY")
            sl_valid = False

        # Ensure pending limit is strictly on valid limit side of current market quote if quote is available
        if sl_valid and ctx.order_type == "BUY_LIMIT" and ctx.current_ask is not None:
            if ctx.entry_price >= ctx.current_ask:
                rejected.append(
                    f"BUY_LIMIT_PRICE_NOT_BELOW_ASK (entry={ctx.entry_price}, ask={ctx.current_ask})"
                )
        if sl_valid and ctx.order_type == "SELL_LIMIT" and ctx.current_bid is not None:
            if ctx.entry_price <= ctx.current_bid:
                rejected.append(
                    f"SELL_LIMIT_PRICE_NOT_ABOVE_BID (entry={ctx.entry_price}, bid={ctx.current_bid})"
                )

        # Market execution requires live verified broker Bid/Ask & slippage tolerance check
        if sl_valid and is_market_order:
            if ctx.current_bid is None or ctx.current_ask is None or ctx.current_bid <= 0 or ctx.current_ask <= 0:
                rejected.append("MARKET_EXECUTION_MISSING_LIVE_QUOTE")
            elif ctx.max_market_slippage_points is not None and ctx.broker_spec and ctx.broker_spec.point > 0:
                ref_price = ctx.current_ask if ctx.order_type == "BUY_NOW" else ctx.current_bid
                slippage_pts = abs(ctx.entry_price - ref_price) / ctx.broker_spec.point
                if slippage_pts > ctx.max_market_slippage_points:
                    rejected.append(
                        f"MARKET_SLIPPAGE_EXCEEDS_MAX ({slippage_pts:.1f} > {ctx.max_market_slippage_points:.1f} pts)"
                    )
                else:
                    passed.append("MARKET_SLIPPAGE_WITHIN_LIMIT")

        if sl_valid and ctx.broker_spec and ctx.broker_spec.stops_level_points > 0:
            min_stop_dist = ctx.broker_spec.stops_level_points * ctx.broker_spec.point
            if abs(ctx.entry_price - ctx.stop_loss) < min_stop_dist:
                rejected.append("SL_CLOSER_THAN_BROKER_STOPS_LEVEL")
            if abs(ctx.take_profit - ctx.entry_price) < min_stop_dist:
                rejected.append("TP_CLOSER_THAN_BROKER_STOPS_LEVEL")

        if sl_valid:
            rr = abs(ctx.take_profit - ctx.entry_price) / abs(ctx.entry_price - ctx.stop_loss)
            if ctx.min_risk_reward is not None and rr < ctx.min_risk_reward:
                rejected.append(f"RR_BELOW_MINIMUM ({rr:.2f} < {ctx.min_risk_reward:.2f})")
            else:
                passed.append("PRICE_GEOMETRY_AND_RR_OK")

        # 9. Drawdown, Daily/Weekly Loss, Consecutive Losses
        if ctx.max_daily_loss_pct is not None and ctx.daily_loss_pct >= ctx.max_daily_loss_pct:
            rejected.append(f"DAILY_LOSS_LIMIT_REACHED ({ctx.daily_loss_pct:.2f}% >= {ctx.max_daily_loss_pct:.2f}%)")
        else:
            passed.append("DAILY_LOSS_OK")

        if ctx.max_weekly_loss_pct is not None and ctx.weekly_loss_pct >= ctx.max_weekly_loss_pct:
            rejected.append(f"WEEKLY_LOSS_LIMIT_REACHED ({ctx.weekly_loss_pct:.2f}% >= {ctx.max_weekly_loss_pct:.2f}%)")
        else:
            passed.append("WEEKLY_LOSS_OK")

        if ctx.max_drawdown_pct is not None and ctx.drawdown_pct >= ctx.max_drawdown_pct:
            rejected.append(f"MAX_DRAWDOWN_REACHED ({ctx.drawdown_pct:.2f}% >= {ctx.max_drawdown_pct:.2f}%)")
        else:
            passed.append("DRAWDOWN_OK")

        if ctx.max_consecutive_losses is not None and ctx.consecutive_losses >= ctx.max_consecutive_losses:
            rejected.append(
                f"MAX_CONSECUTIVE_LOSSES_REACHED ({ctx.consecutive_losses} >= {ctx.max_consecutive_losses})"
            )
        else:
            passed.append("CONSECUTIVE_LOSSES_OK")

        # 10. Lot calculation & validation (Manual lot immutability OR Auto lot broker specs)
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

            # Even in MANUAL lot mode, Risk Engine enforces max risk per trade & margin usage!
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
                if ctx.max_margin_usage_pct is not None and usage_pct > ctx.max_margin_usage_pct:
                    rejected.append(
                        f"MARGIN_USAGE_EXCEEDS_MAX ({usage_pct:.2f}% > {ctx.max_margin_usage_pct:.2f}%)"
                    )
                margin_level = (ctx.equity / projected_margin * 100.0) if projected_margin > 0 else 99999.0
                if ctx.min_margin_level_pct is not None and margin_level < ctx.min_margin_level_pct:
                    rejected.append(
                        f"MARGIN_LEVEL_BELOW_MIN ({margin_level:.1f}% < {ctx.min_margin_level_pct:.1f}%)"
                    )

        return RiskDecision(
            approved=len(rejected) == 0 and lot_res.valid,
            lot_result=lot_res,
            checks_passed=passed,
            rejection_reasons=rejected,
        )


risk_engine = RiskEngine()
