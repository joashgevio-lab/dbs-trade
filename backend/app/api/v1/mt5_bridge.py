"""REST API router for MT5 Connection Management (User) and MT5 EA Bridge (HMAC Authenticated)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, not_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import create_notification, record_audit
from app.auth.dependencies import get_current_user, get_owned_account
from app.core.config import get_settings
from app.core.security import SecretCipher, generate_secure_token
from app.database.session import AsyncSessionLocal, get_db
from app.decision.dual_ai_engine import run_dual_ai_pipeline
from app.decision.pipeline import (
    run_decision_pipeline,
    run_full_ai_decision_pipeline,
)
from app.market_data.validator import Candle, detect_broker_future_offset_seconds
from app.models.entities import (
    AccountSnapshot,
    BrokerAccount,
    Deal,
    DualAIConsensusRun,
    EAProcessedEvent,
    LotSetting,
    MarketData,
    MT5Connection,
    PendingOrder,
    Position,
    RiskSetting,
    TradeCommand,
    TradeCycle,
    User,
    VPSHeartbeat,
)
from app.monitoring.ws_hub import ws_hub
from app.mt5_bridge.auth import EAAuthContext, verify_ea_request
from app.mt5_bridge.reconciler import reconcile_mt5_snapshot
from app.risk.metrics import is_ea_online_and_fresh
from app.strategies.modes import default_mode_configs
from app.trade_cycle.manager import CycleState, trade_cycle_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["MT5 Bridge & EA"])
_background_tasks: set[asyncio.Task[Any]] = set()
_AMBIGUOUS_ENTRY_RETCODES = frozenset({0, 10008, 10009, 10010, 10012, 10025, 10031})
_AMBIGUOUS_MESSAGE_MARKERS = ("DUPLICATE", "EXISTING_ORDER_OR_POSITION", "CYCLE_VIOLATION")


def clear_processed_event_keys() -> None:
    """No-op kept for backward-compatible test hooks (dedup is now persistent in PostgreSQL/DB)."""
    return None


class MT5ConnectRequest(BaseModel):
    account_id: str | None = None


class EAHeartbeatPayload(BaseModel):
    vps_hostname: str = Field(min_length=1, max_length=128)
    ea_version: str = Field(default="1.0.0", max_length=32)
    terminal_build: str = Field(default="", max_length=32)
    cpu_percent: float | None = None
    memory_percent: float | None = None
    ping_ms: float | None = None
    terminal_connected: bool = True
    mt5_trade_allowed: bool = True
    ea_loaded: bool = True
    balance: float
    equity: float
    margin: float = 0.0
    free_margin: float = 0.0
    margin_level: float | None = None
    floating_pl: float = 0.0
    open_positions_count: int = 0
    pending_orders_count: int = 0
    current_spread_points: float | None = None
    current_bid: float | None = None
    current_ask: float | None = None
    broker_server_time_utc: datetime | None = None


class EASymbolSpecsPayload(BaseModel):
    symbol: str
    digits: int
    point: float
    tick_size: float
    tick_value: float
    contract_size: float
    volume_min: float
    volume_max: float
    volume_step: float
    leverage: int = 100
    stops_level_points: int = 0
    currency_conversion_rate: float = 1.0
    margin_per_1_lot: float | None = None
    account_currency: str | None = None


class EACandleItem(BaseModel):
    timeframe: str
    candle_time_utc: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0
    spread_points: float = 0.0
    is_closed: bool = True


class EAMarketDataPayload(BaseModel):
    symbol: str
    candles: list[EACandleItem]


class EACommandAckPayload(BaseModel):
    status: str = Field(pattern="^(EXECUTED|REJECTED|EXPIRED|FAILED|DUPLICATE)$")
    retcode: int
    message: str = ""
    broker_order_ticket: int | None = None
    broker_position_ticket: int | None = None


class EAEventPayload(BaseModel):
    event_idempotency_key: str = Field(min_length=4, max_length=128)
    event_type: str = Field(
        pattern="^(ORDER_PLACED|ORDER_FILLED|ORDER_PARTIAL|ORDER_CANCELLED|ORDER_EXPIRED|POSITION_CLOSED|SL_HIT|TP_HIT|BROKER_ERROR)$"
    )
    setup_id: str | None = None
    command_id: str | None = None
    symbol: str = "XAUUSD"
    order_type: str | None = None
    direction: str | None = None
    broker_order_ticket: int | None = None
    broker_position_ticket: int | None = None
    broker_deal_ticket: int | None = None
    volume: float | None = None
    price: float | None = None
    sl: float | None = None
    tp: float | None = None
    profit: float = 0.0
    commission: float = 0.0
    swap: float = 0.0
    fee: float = 0.0
    retcode: int | None = None
    message: str = ""
    remaining_open_positions: int = 0
    remaining_pending_orders: int = 0
    broker_time_utc: datetime | None = None


class EAReconcileSnapshotPayload(BaseModel):
    terminal_connected: bool = True
    pending_orders: list[dict[str, Any]] = Field(default_factory=list)
    open_positions: list[dict[str, Any]] = Field(default_factory=list)
    recent_deals: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


# ---------------------------------------------------------------------------
# User-Facing MT5 Connection Management
# ---------------------------------------------------------------------------
@router.get("/mt5/status")
async def get_mt5_status(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    conn = res.scalar_one_or_none()
    hb_res = await db.execute(
        select(VPSHeartbeat)
        .where(VPSHeartbeat.broker_account_id == acct.id)
        .order_by(VPSHeartbeat.received_at.desc())
        .limit(1)
    )
    hb = hb_res.scalar_one_or_none()
    return {
        "account_id": acct.id,
        "connected": bool(conn and conn.connection_status == "ONLINE"),
        "connection_status": conn.connection_status if conn else "DISCONNECTED",
        "reconciliation_status": conn.reconciliation_status if conn else "UNKNOWN",
        "mt5_trade_allowed": conn.mt5_trade_allowed if conn else False,
        "ea_client_id": conn.ea_client_id if conn else None,
        "ea_version": conn.ea_version if conn else None,
        "last_heartbeat_utc": conn.last_heartbeat_at.isoformat() if conn and conn.last_heartbeat_at else None,
        "last_reconciliation_utc": conn.last_reconciliation_at.isoformat() if conn and conn.last_reconciliation_at else None,
        "symbol_specs": acct.symbol_specs_json,
        "vps": (
            {
                "hostname": hb.vps_hostname,
                "cpu_percent": hb.cpu_percent,
                "memory_percent": hb.memory_percent,
                "ping_ms": hb.ping_ms,
                "terminal_connected": hb.terminal_connected,
            }
            if hb
            else None
        ),
    }


@router.post("/mt5/connect")
async def generate_mt5_ea_credentials(
    payload: MT5ConnectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    conn = res.scalar_one_or_none()

    client_id = f"dbs_ea_{uuid.uuid4().hex[:16]}"
    raw_secret = generate_secure_token(32)
    enc_secret = SecretCipher().encrypt(raw_secret)

    if conn is None:
        conn = MT5Connection(
            broker_account_id=acct.id,
            ea_client_id=client_id,
            ea_secret_encrypted=enc_secret,
            ea_secret_prefix=raw_secret[:6],
            connection_status="DISCONNECTED",
            reconciliation_status="UNKNOWN",
        )
        db.add(conn)
    else:
        conn.ea_client_id = client_id
        conn.ea_secret_encrypted = enc_secret
        conn.ea_secret_prefix = raw_secret[:6]
        conn.connection_status = "DISCONNECTED"

    await record_audit(
        db,
        event_type="MT5_EA_CREDENTIALS_ROTATED",
        resource_type="mt5_connection",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        details={"ea_client_id": client_id},
    )
    await db.commit()
    return {
        "account_id": acct.id,
        "ea_client_id": client_id,
        "ea_client_secret_once": raw_secret,
        "warning": "Simpan ea_client_secret ini di parameter input DBS_TRADE.mq5 sekarang. Tidak akan ditampilkan lagi.",
    }


@router.post("/mt5/disconnect")
async def disconnect_mt5_ea(
    payload: MT5ConnectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    conn = res.scalar_one_or_none()
    acct.auto_trading_enabled = False
    if conn:
        conn.connection_status = "REVOKED"
    await record_audit(
        db,
        event_type="MT5_EA_DISCONNECTED",
        resource_type="mt5_connection",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
    )
    await db.commit()
    return {
        "account_id": acct.id,
        "status": "disconnected",
        "note": "Kredensial EA dicabut dan entry baru dihentikan. SL/TP broker pada posisi terbuka tidak dihapus.",
    }


@router.post("/trade-cycles/{cycle_id}/resolve-error-lock")
async def resolve_error_lock(
    cycle_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cycle = await db.get(TradeCycle, cycle_id)
    if cycle is None:
        raise HTTPException(status_code=404, detail="Trade cycle not found")
    acct = await get_owned_account(db, user_id=current_user.id, account_id=cycle.broker_account_id)
    if cycle.state != CycleState.ERROR_LOCKED.value:
        raise HTTPException(status_code=400, detail="Trade cycle is not in ERROR_LOCKED state")

    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    mt5 = mt5_res.scalar_one_or_none()
    if mt5 is None or mt5.reconciliation_status != "OK" or mt5.last_reconciliation_at is None:
        raise HTTPException(
            status_code=400,
            detail="Cannot clear ERROR_LOCKED until fresh MT5 reconciliation confirms OK with 0 exposure.",
        )

    # DBS-SEC-015 + SEC-006: Verify EA is online, reconciliation is fresh AND post-dates error_locked_at,
    # and zero active positions/pending orders/in-flight commands exist before clearing ERROR_LOCKED.
    settings = get_settings()
    now = datetime.now(UTC)
    if not is_ea_online_and_fresh(mt5, now_utc=now, max_stale_seconds=settings.ea_heartbeat_stale_seconds):
        raise HTTPException(
            status_code=400,
            detail="Cannot clear ERROR_LOCKED while MT5 EA is offline or heartbeat is stale.",
        )

    last_rec = (
        mt5.last_reconciliation_at
        if mt5.last_reconciliation_at.tzinfo
        else mt5.last_reconciliation_at.replace(tzinfo=UTC)
    )
    locked_at = cycle.locked_at if cycle.locked_at.tzinfo else cycle.locked_at.replace(tzinfo=UTC)
    error_ts = locked_at
    if cycle.updated_at is not None:
        upd = cycle.updated_at if cycle.updated_at.tzinfo else cycle.updated_at.replace(tzinfo=UTC)
        if upd > error_ts:
            error_ts = upd
    raw_err_ts = (cycle.locked_params_json or {}).get("error_locked_at")
    if isinstance(raw_err_ts, str) and raw_err_ts:
        try:
            parsed_err = datetime.fromisoformat(raw_err_ts.replace("Z", "+00:00"))
            if parsed_err.tzinfo is None:
                parsed_err = parsed_err.replace(tzinfo=UTC)
            if parsed_err > error_ts:
                error_ts = parsed_err
        except ValueError:
            pass
    if last_rec < error_ts or (now - last_rec).total_seconds() > settings.ea_heartbeat_stale_seconds:
        raise HTTPException(
            status_code=400,
            detail="MT5 reconciliation snapshot is stale or predates ERROR_LOCKED. Await fresh EA reconciliation.",
        )

    open_pos_res = await db.execute(
        select(Position.id).where(
            Position.broker_account_id == acct.id,
            Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
        )
    )
    open_pend_res = await db.execute(
        select(PendingOrder.id).where(
            PendingOrder.broker_account_id == acct.id,
            PendingOrder.status == "PLACED",
        )
    )
    inflight_cmd_res = await db.execute(
        select(TradeCommand.id).where(
            TradeCommand.broker_account_id == acct.id,
            TradeCommand.status.in_(["CREATED", "DISPATCHED"]),
        )
    )
    if (
        open_pos_res.first() is not None
        or open_pend_res.first() is not None
        or inflight_cmd_res.first() is not None
    ):
        raise HTTPException(
            status_code=400,
            detail="Cannot clear ERROR_LOCKED while open positions, active pending orders, or in-flight commands exist.",
        )

    await trade_cycle_manager.transition(
        db,
        cycle,
        CycleState.CLOSED,
        reason="OPERATOR_RESOLVED_AFTER_MT5_RECONCILIATION_OK",
        broker_verified_closed=True,
    )
    await db.commit()
    return {"cycle_id": cycle.id, "state": cycle.state, "is_active_lock": cycle.is_active_lock}


# ---------------------------------------------------------------------------
# EA Bridge Endpoints (HMAC-SHA256 Authenticated)
# ---------------------------------------------------------------------------
@router.post("/mt5/ea/heartbeat")
async def ea_heartbeat(
    payload: EAHeartbeatPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    now = datetime.now(UTC)
    conn = ctx.connection
    acct = ctx.account
    conn.connection_status = "ONLINE" if payload.terminal_connected else "DEGRADED"
    conn.mt5_trade_allowed = payload.mt5_trade_allowed
    conn.ea_version = payload.ea_version
    conn.terminal_build = payload.terminal_build
    conn.last_heartbeat_at = now

    db.add(
        VPSHeartbeat(
            broker_account_id=acct.id,
            mt5_connection_id=conn.id,
            vps_hostname=payload.vps_hostname,
            cpu_percent=payload.cpu_percent,
            memory_percent=payload.memory_percent,
            ping_ms=payload.ping_ms,
            terminal_connected=payload.terminal_connected,
            ea_loaded=payload.ea_loaded,
            broker_server_time_utc=payload.broker_server_time_utc,
            received_at=now,
        )
    )
    db.add(
        AccountSnapshot(
            broker_account_id=acct.id,
            balance=payload.balance,
            equity=payload.equity,
            margin=payload.margin,
            free_margin=payload.free_margin,
            margin_level=payload.margin_level,
            floating_pl=payload.floating_pl,
            open_positions_count=payload.open_positions_count,
            pending_orders_count=payload.pending_orders_count,
            current_spread_points=payload.current_spread_points,
            current_bid=payload.current_bid,
            current_ask=payload.current_ask,
            broker_time_utc=payload.broker_server_time_utc,
        )
    )
    await db.commit()

    await ws_hub.broadcast_to_user(
        acct.user_id,
        "ea_heartbeat",
        {
            "connection_status": conn.connection_status,
            "vps_hostname": payload.vps_hostname,
            "ping_ms": payload.ping_ms,
            "balance": payload.balance,
            "equity": payload.equity,
            "spread_points": payload.current_spread_points,
        },
        account_id=acct.id,
    )
    return {
        "status": "ok",
        "server_time_utc": now.isoformat(),
        "auto_trading_enabled": acct.auto_trading_enabled,
        "auto_breakeven_enabled": bool(getattr(acct, "auto_breakeven_enabled", False)),
        "breakeven_trigger_pct": float(getattr(acct, "breakeven_trigger_pct", 50.0)),
        "breakeven_offset_points": float(getattr(acct, "breakeven_offset_points", 5.0)),
        "trailing_stop_enabled": bool(getattr(acct, "trailing_stop_enabled", False)),
        "trailing_distance_points": float(getattr(acct, "trailing_distance_points", 250.0)),
        "trailing_step_points": float(getattr(acct, "trailing_step_points", 50.0)),
    }


@router.post("/mt5/ea/symbol-specs")
async def ea_symbol_specs(
    payload: EASymbolSpecsPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    clean_sym = payload.symbol.strip()
    specs = payload.model_dump()
    if clean_sym:
        specs["symbol"] = clean_sym
        ctx.account.active_symbol = clean_sym
    if payload.account_currency and payload.account_currency.strip():
        clean_ccy = payload.account_currency.strip().upper()[:16]
        specs["account_currency"] = clean_ccy
        ctx.account.currency = clean_ccy
    ctx.account.symbol_specs_json = specs
    ctx.account.leverage = payload.leverage
    await db.commit()
    return {"status": "synced", "symbol": clean_sym or payload.symbol}


async def _run_ea_pipeline_for_account(
    *,
    account_id: str,
    sym_upper: str,
    mode_name: str,
    pipeline_kind: str,
) -> str | None:
    """Execute EA closed-candle decision pipeline inside a fresh DB session (safe for async background task)."""
    async with AsyncSessionLocal() as bg_db:
        try:
            acct = await bg_db.get(BrokerAccount, account_id)
            if acct is None or acct.emergency_stop_active or not getattr(acct, "ai_enabled", True):
                return "SKIPPED"
            mt5_res = await bg_db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
            mt5_conn = mt5_res.scalar_one_or_none()
            if mt5_conn is None:
                return "NO_MT5_CONN"
            mode_cfg = default_mode_configs().get(mode_name, default_mode_configs()["INTRADAY"])

            async def _load_tf_bg(tf_name: str, limit: int = 80) -> list[Candle]:
                now_bg = datetime.now(UTC)
                q = await bg_db.execute(
                    select(MarketData)
                    .where(
                        MarketData.broker_account_id == acct.id,
                        func.upper(MarketData.symbol) == sym_upper,
                        MarketData.timeframe == tf_name,
                        MarketData.is_closed.is_(True),
                        not_(
                            and_(
                                MarketData.candle_time_utc > now_bg + timedelta(seconds=120),
                                MarketData.candle_time_utc <= now_bg + timedelta(hours=15),
                            )
                        ),
                    )
                    .order_by(MarketData.candle_time_utc.desc())
                    .limit(limit)
                )
                rows = list(reversed(q.scalars().all()))
                return [
                    Candle(
                        time_utc=r.candle_time_utc if r.candle_time_utc.tzinfo else r.candle_time_utc.replace(tzinfo=UTC),
                        open=r.open,
                        high=r.high,
                        low=r.low,
                        close=r.close,
                        tick_volume=int(r.tick_volume),
                        spread_points=float(r.spread_points or 0.0),
                        is_closed=True,
                    )
                    for r in rows
                ]

            snap_res = await bg_db.execute(
                select(AccountSnapshot)
                .where(AccountSnapshot.broker_account_id == acct.id)
                .order_by(AccountSnapshot.created_at.desc())
                .limit(1)
            )
            risk_res = await bg_db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
            lot_res = await bg_db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))

            if pipeline_kind == "DUAL_AI":
                candles_by_tf = {
                    "H4": await _load_tf_bg("H4", 80),
                    "H1": await _load_tf_bg("H1", 80),
                    "M30": await _load_tf_bg("M30", 80),
                    "M15": await _load_tf_bg("M15", 80),
                    "M5": await _load_tf_bg("M5", 80),
                    "M1": await _load_tf_bg("M1", 60),
                }
                dual_outcome = await run_dual_ai_pipeline(
                    bg_db,
                    account=acct,
                    mt5_conn=mt5_conn,
                    latest_snapshot=snap_res.scalar_one_or_none(),
                    risk_setting=risk_res.scalar_one_or_none(),
                    lot_setting=lot_res.scalar_one_or_none(),
                    mode_config=mode_cfg,
                    candles_by_tf=candles_by_tf,
                    trigger_reason="CLOSED_CANDLE_SYNC",
                )
                await bg_db.commit()
                return f"DUAL_AI:{dual_outcome.status}"

            if pipeline_kind in ("FULL_AI", "HYBRID"):
                candles_by_tf = {
                    "H4": await _load_tf_bg("H4", 80),
                    "H1": await _load_tf_bg("H1", 80),
                    "M30": await _load_tf_bg("M30", 80),
                    "M15": await _load_tf_bg("M15", 80),
                    "M5": await _load_tf_bg("M5", 80),
                    "M1": await _load_tf_bg("M1", 60),
                }
                full_outcome = await run_full_ai_decision_pipeline(
                    bg_db,
                    account=acct,
                    mt5_conn=mt5_conn,
                    latest_snapshot=snap_res.scalar_one_or_none(),
                    risk_setting=risk_res.scalar_one_or_none(),
                    lot_setting=lot_res.scalar_one_or_none(),
                    mode_config=mode_cfg,
                    candles_by_tf=candles_by_tf,
                    trigger_reason="CLOSED_CANDLE_SYNC",
                    require_scanner_prefilter=(pipeline_kind == "HYBRID"),
                )
                await bg_db.commit()
                return f"{pipeline_kind}:{full_outcome.status}"

            entry_bars = await _load_tf_bg(mode_cfg.entry_timeframe)
            if len(entry_bars) >= 15:
                conf_bars = await _load_tf_bg(mode_cfg.confirmation_timeframe)
                htf_bars = await _load_tf_bg(mode_cfg.higher_timeframe)
                outcome = await run_decision_pipeline(
                    bg_db,
                    account=acct,
                    mt5_conn=mt5_conn,
                    latest_snapshot=snap_res.scalar_one_or_none(),
                    risk_setting=risk_res.scalar_one_or_none(),
                    lot_setting=lot_res.scalar_one_or_none(),
                    mode_config=mode_cfg,
                    entry_candles=entry_bars,
                    confirmation_candles=conf_bars,
                    higher_tf_candles=htf_bars,
                )
                await bg_db.commit()
                return outcome.status
            return None
        except Exception as exc:  # noqa: BLE001
            await bg_db.rollback()
            logger.exception("EA background pipeline failed for account=%s kind=%s: %s", account_id, pipeline_kind, exc)
            return None


@router.post("/mt5/ea/market-data")
async def ea_market_data(
    payload: EAMarketDataPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    clean_sym = payload.symbol.strip()
    if clean_sym and ctx.account.active_symbol != clean_sym:
        ctx.account.active_symbol = clean_sym
    sym_upper = (clean_sym or ctx.account.active_symbol).upper()

    now_utc = datetime.now(UTC)
    future_min = now_utc + timedelta(seconds=120)
    future_max = now_utc + timedelta(hours=15)

    # Auto-clean any legacy broker-timezone future candles sitting in DB for this account
    await db.execute(
        delete(MarketData).where(
            MarketData.broker_account_id == ctx.account.id,
            MarketData.candle_time_utc > future_min,
            MarketData.candle_time_utc <= future_max,
        )
    )

    closed_items = [c for c in payload.candles if c.is_closed]
    broker_offset_sec = detect_broker_future_offset_seconds(
        [(c.timeframe, c.candle_time_utc) for c in closed_items],
        now_utc=now_utc,
    )
    if broker_offset_sec > 0:
        logger.info(
            "Normalized legacy MT5 EA broker-timezone candle batch by -%ds for account=%s symbol=%s",
            broker_offset_sec,
            ctx.account.id,
            sym_upper,
        )

    inserted = 0
    for c in closed_items:
        ts = c.candle_time_utc if c.candle_time_utc.tzinfo else c.candle_time_utc.replace(tzinfo=UTC)
        if broker_offset_sec > 0:
            ts = ts - timedelta(seconds=broker_offset_sec)
        if future_min < ts <= future_max:
            continue
        exists = await db.execute(
            select(MarketData.id).where(
                MarketData.broker_account_id == ctx.account.id,
                func.upper(MarketData.symbol) == sym_upper,
                MarketData.timeframe == c.timeframe.upper(),
                MarketData.candle_time_utc == ts,
                MarketData.data_source == "MT5_EA",
            )
        )
        if exists.scalar_one_or_none() is None:
            try:
                async with db.begin_nested():
                    db.add(
                        MarketData(
                            broker_account_id=ctx.account.id,
                            symbol=sym_upper,
                            timeframe=c.timeframe.upper(),
                            candle_time_utc=ts,
                            open=c.open,
                            high=c.high,
                            low=c.low,
                            close=c.close,
                            tick_volume=c.tick_volume,
                            spread_points=c.spread_points,
                            is_closed=True,
                            data_source="MT5_EA",
                        )
                    )
                    await db.flush()
                inserted += 1
            except IntegrityError:
                continue
    await db.commit()

    pipeline_status: str | None = None
    if inserted > 0:
        await ws_hub.broadcast_to_user(
            ctx.account.user_id,
            "market_update",
            {"symbol": payload.symbol.upper(), "inserted_closed_candles": inserted},
            account_id=ctx.account.id,
        )

        # Auto-evaluate 24/7 decision pipeline ONLY when the primary entry timeframe candle closed
        # (prevents redundant back-to-back AI calls when M1/M15/M30/H1/H4/D1 sync in the same tick).
        synced_tfs = {item.timeframe.upper() for item in payload.candles if item.is_closed}
        mode_cfg = default_mode_configs().get(ctx.account.active_mode, default_mode_configs()["INTRADAY"])
        if not ctx.account.emergency_stop_active and mode_cfg.entry_timeframe.upper() in synced_tfs:
            settings = get_settings()
            eff_ai_mode = str(getattr(ctx.account, "ai_operating_mode", "STANDARD")).upper()
            if eff_ai_mode == "STANDARD" and ctx.account.full_ai_mode_enabled:
                eff_ai_mode = "FULL_AI"

            active_cycle = await trade_cycle_manager.get_active_cycle(db, ctx.account.id)
            if not getattr(ctx.account, "ai_enabled", True):
                pipeline_status = "AI_PAUSED"
            elif active_cycle is not None and eff_ai_mode in ("DUAL_AI", "FULL_AI", "HYBRID"):
                # Save AI tokens & never auto-cancel open/pending orders:
                # wait strictly until the active order/position closes before running AI again.
                pipeline_status = f"LOCKED_WAIT_CLOSE:{active_cycle.state}"
            else:
                should_trigger = False
                if eff_ai_mode == "DUAL_AI":
                    dual_exec_mode = str(getattr(ctx.account, "dual_ai_execution_mode", "ANALYSIS_ONLY")).upper()
                    should_trigger = bool(ctx.account.auto_trading_enabled or dual_exec_mode == "MANUAL_APPROVAL")
                elif eff_ai_mode in ("FULL_AI", "HYBRID", "STANDARD"):
                    should_trigger = bool(ctx.account.auto_trading_enabled)

                if should_trigger:
                    if settings.env != "test":
                        # TRD-003: Run LLM pipeline asynchronously so MT5 EA WebRequest (5s timeout) never blocks!
                        task = asyncio.create_task(
                            _run_ea_pipeline_for_account(
                                account_id=ctx.account.id,
                                sym_upper=sym_upper,
                                mode_name=ctx.account.active_mode,
                                pipeline_kind=eff_ai_mode,
                            )
                        )
                        _background_tasks.add(task)
                        task.add_done_callback(_background_tasks.discard)
                        pipeline_status = f"QUEUED_ASYNC:{eff_ai_mode}"
                    else:
                        # Deterministic inline execution in automated tests
                        async def _load_tf(tf_name: str, limit: int = 80) -> list[Candle]:
                            now_in = datetime.now(UTC)
                            q = await db.execute(
                                select(MarketData)
                                .where(
                                    MarketData.broker_account_id == ctx.account.id,
                                    func.upper(MarketData.symbol) == sym_upper,
                                    MarketData.timeframe == tf_name,
                                    MarketData.is_closed.is_(True),
                                    not_(
                                        and_(
                                            MarketData.candle_time_utc > now_in + timedelta(seconds=120),
                                            MarketData.candle_time_utc <= now_in + timedelta(hours=15),
                                        )
                                    ),
                                )
                                .order_by(MarketData.candle_time_utc.desc())
                                .limit(limit)
                            )
                            rows = list(reversed(q.scalars().all()))
                            return [
                                Candle(
                                    time_utc=r.candle_time_utc if r.candle_time_utc.tzinfo else r.candle_time_utc.replace(tzinfo=UTC),
                                    open=r.open,
                                    high=r.high,
                                    low=r.low,
                                    close=r.close,
                                    tick_volume=int(r.tick_volume),
                                    spread_points=float(r.spread_points or 0.0),
                                    is_closed=True,
                                )
                                for r in rows
                            ]

                        snap_res = await db.execute(
                            select(AccountSnapshot)
                            .where(AccountSnapshot.broker_account_id == ctx.account.id)
                            .order_by(AccountSnapshot.created_at.desc())
                            .limit(1)
                        )
                        risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == ctx.account.id))
                        lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == ctx.account.id))
                        if eff_ai_mode == "DUAL_AI":
                            candles_by_tf = {
                                "H4": await _load_tf("H4", 80),
                                "H1": await _load_tf("H1", 80),
                                "M30": await _load_tf("M30", 80),
                                "M15": await _load_tf("M15", 80),
                                "M5": await _load_tf("M5", 80),
                                "M1": await _load_tf("M1", 60),
                            }
                            dual_outcome = await run_dual_ai_pipeline(
                                db,
                                account=ctx.account,
                                mt5_conn=ctx.connection,
                                latest_snapshot=snap_res.scalar_one_or_none(),
                                risk_setting=risk_res.scalar_one_or_none(),
                                lot_setting=lot_res.scalar_one_or_none(),
                                mode_config=mode_cfg,
                                candles_by_tf=candles_by_tf,
                                trigger_reason="CLOSED_CANDLE_SYNC",
                            )
                            pipeline_status = f"DUAL_AI:{dual_outcome.status}"
                            await db.commit()
                        elif eff_ai_mode in ("FULL_AI", "HYBRID"):
                            candles_by_tf = {
                                "H4": await _load_tf("H4", 80),
                                "H1": await _load_tf("H1", 80),
                                "M30": await _load_tf("M30", 80),
                                "M15": await _load_tf("M15", 80),
                                "M5": await _load_tf("M5", 80),
                                "M1": await _load_tf("M1", 60),
                            }
                            full_outcome = await run_full_ai_decision_pipeline(
                                db,
                                account=ctx.account,
                                mt5_conn=ctx.connection,
                                latest_snapshot=snap_res.scalar_one_or_none(),
                                risk_setting=risk_res.scalar_one_or_none(),
                                lot_setting=lot_res.scalar_one_or_none(),
                                mode_config=mode_cfg,
                                candles_by_tf=candles_by_tf,
                                trigger_reason="CLOSED_CANDLE_SYNC",
                                require_scanner_prefilter=(eff_ai_mode == "HYBRID"),
                            )
                            pipeline_status = f"{eff_ai_mode}:{full_outcome.status}"
                            await db.commit()
                        else:
                            entry_bars = await _load_tf(mode_cfg.entry_timeframe)
                            if len(entry_bars) >= 15:
                                conf_bars = await _load_tf(mode_cfg.confirmation_timeframe)
                                htf_bars = await _load_tf(mode_cfg.higher_timeframe)
                                outcome = await run_decision_pipeline(
                                    db,
                                    account=ctx.account,
                                    mt5_conn=ctx.connection,
                                    latest_snapshot=snap_res.scalar_one_or_none(),
                                    risk_setting=risk_res.scalar_one_or_none(),
                                    lot_setting=lot_res.scalar_one_or_none(),
                                    mode_config=mode_cfg,
                                    entry_candles=entry_bars,
                                    confirmation_candles=conf_bars,
                                    higher_tf_candles=htf_bars,
                                )
                                pipeline_status = outcome.status
                                await db.commit()

    return {"status": "ok", "inserted_closed_candles": inserted, "pipeline_status": pipeline_status}


@router.get("/market-data/candles")
async def get_live_market_candles(
    symbol: str | None = Query(default=None),
    timeframe: str = Query(default="M15"),
    limit: int = Query(default=60, ge=10, le=200),
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    display_symbol = (symbol or acct.active_symbol).strip()
    target_symbol = display_symbol.upper()
    target_tf = timeframe.upper()

    async def _query_candles(sym_upper_val: str) -> list[MarketData]:
        now_chart = datetime.now(UTC)
        c_res = await db.execute(
            select(MarketData)
            .where(
                MarketData.broker_account_id == acct.id,
                func.upper(MarketData.symbol) == sym_upper_val,
                MarketData.timeframe == target_tf,
                MarketData.is_closed.is_(True),
                not_(
                    and_(
                        MarketData.candle_time_utc > now_chart + timedelta(seconds=120),
                        MarketData.candle_time_utc <= now_chart + timedelta(hours=15),
                    )
                ),
            )
            .order_by(MarketData.candle_time_utc.desc())
            .limit(limit)
        )
        return list(reversed(c_res.scalars().all()))

    rows = await _query_candles(target_symbol)
    if not rows:
        # Fallback for broker-suffixed symbols (e.g. XAUUSD -> XAUUSD.vx) already synced from MT5 EA
        spec_sym = str((acct.symbol_specs_json or {}).get("symbol") or "").strip()
        if spec_sym and spec_sym.upper() != target_symbol:
            rows = await _query_candles(spec_sym.upper())
            if rows:
                display_symbol = spec_sym
                target_symbol = spec_sym.upper()
    if not rows:
        latest_sym_res = await db.execute(
            select(MarketData.symbol)
            .where(
                MarketData.broker_account_id == acct.id,
                MarketData.timeframe == target_tf,
                MarketData.is_closed.is_(True),
            )
            .order_by(MarketData.candle_time_utc.desc())
            .limit(1)
        )
        latest_sym = latest_sym_res.scalar_one_or_none()
        if latest_sym and latest_sym.upper() != target_symbol:
            rows = await _query_candles(latest_sym.upper())
            if rows:
                display_symbol = latest_sym
                target_symbol = latest_sym.upper()

    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == acct.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    snap = snap_res.scalar_one_or_none()

    pend_res = await db.execute(
        select(PendingOrder)
        .where(PendingOrder.broker_account_id == acct.id, PendingOrder.status == "PLACED")
        .order_by(PendingOrder.created_at.desc())
        .limit(1)
    )
    pend = pend_res.scalar_one_or_none()

    pos_res = await db.execute(
        select(Position)
        .where(Position.broker_account_id == acct.id, Position.status.in_(["OPEN", "PARTIAL"]))
        .order_by(Position.created_at.desc())
        .limit(1)
    )
    pos = pos_res.scalar_one_or_none()

    active_levels: dict[str, Any] | None = None
    if pos is not None:
        active_levels = {
            "kind": "POSITION",
            "label": pos.direction,
            "entry": pos.price_open,
            "sl": pos.sl,
            "tp": pos.tp,
        }
    elif pend is not None:
        active_levels = {
            "kind": "PENDING",
            "label": pend.order_type,
            "entry": pend.price_open,
            "sl": pend.sl,
            "tp": pend.tp,
        }

    return {
        "symbol": target_symbol,
        "timeframe": target_tf,
        "current_bid": snap.current_bid if snap else None,
        "current_ask": snap.current_ask if snap else None,
        "current_spread_points": snap.current_spread_points if snap else None,
        "active_levels": active_levels,
        "candles": [
            {
                "time_utc": r.candle_time_utc.isoformat(),
                "open": r.open,
                "high": r.high,
                "low": r.low,
                "close": r.close,
                "tick_volume": int(r.tick_volume),
            }
            for r in rows
        ],
    }


async def _sync_dual_ai_run_execution_status(
    db: AsyncSession,
    *,
    broker_account_id: str,
    command_id: str,
    execution_status: str,
) -> None:
    run_res = await db.execute(
        select(DualAIConsensusRun).where(
            DualAIConsensusRun.broker_account_id == broker_account_id,
            DualAIConsensusRun.trade_command_id == command_id,
        )
    )
    run = run_res.scalar_one_or_none()
    if run is not None:
        run.execution_status = execution_status


@router.get("/mt5/ea/commands")
@router.post("/mt5/ea/commands/poll")
async def ea_poll_commands(
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    res = await db.execute(
        select(TradeCommand)
        .where(
            TradeCommand.broker_account_id == ctx.account.id,
            TradeCommand.status.in_(["CREATED", "DISPATCHED"]),
        )
        .order_by(TradeCommand.created_at.asc())
    )
    cmds = res.scalars().all()
    out: list[dict[str, Any]] = []

    async def _block_command_safely(cmd_obj: TradeCommand, new_status: str, msg: str) -> None:
        was_dispatched = cmd_obj.status == "DISPATCHED" or cmd_obj.dispatched_at is not None
        cmd_obj.status = new_status
        cmd_obj.ea_message = msg
        cycle_obj = await db.get(TradeCycle, cmd_obj.trade_cycle_id) if cmd_obj.trade_cycle_id else None
        if was_dispatched:
            # SEC-004: Already sent to EA — outcome is unknown without fresh MT5 reconciliation!
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"DISPATCHED_COMMAND_BLOCKED_AT_POLL:{cmd_obj.action}:{msg}",
                cycle=cycle_obj,
            )
            await _sync_dual_ai_run_execution_status(
                db,
                broker_account_id=ctx.account.id,
                command_id=cmd_obj.command_id,
                execution_status="ERROR_LOCKED",
            )
        else:
            if cycle_obj is not None and cycle_obj.state == CycleState.APPROVED.value:
                target_state = CycleState.REJECTED if new_status == "REJECTED" else CycleState.CANCELLED
                await trade_cycle_manager.transition(
                    db,
                    cycle_obj,
                    target_state,
                    reason=f"COMMAND_BLOCKED_BEFORE_DISPATCH:{msg}",
                    broker_verified_closed=True,
                )
            await _sync_dual_ai_run_execution_status(
                db,
                broker_account_id=ctx.account.id,
                command_id=cmd_obj.command_id,
                execution_status="CANCELLED_POLICY",
            )

    for cmd in cmds:
        exp = cmd.expires_at if cmd.expires_at.tzinfo else cmd.expires_at.replace(tzinfo=UTC)
        if exp <= now:
            was_dispatched = cmd.status == "DISPATCHED" or cmd.dispatched_at is not None
            cmd.status = "EXPIRED"
            cycle = await db.get(TradeCycle, cmd.trade_cycle_id) if cmd.trade_cycle_id else None
            if was_dispatched or cmd.action in ("CLOSE_POSITION", "CANCEL_PENDING"):
                # SEC-004 + DBS-SEC-010: Fail-closed if an already-dispatched or close/cancel command timed out!
                await trade_cycle_manager.fail_closed_error_lock(
                    db,
                    broker_account=ctx.account,
                    reason=f"COMMAND_EXPIRED_AFTER_DISPATCH_OR_CLOSE:{cmd.action}",
                    cycle=cycle,
                )
                await _sync_dual_ai_run_execution_status(
                    db,
                    broker_account_id=ctx.account.id,
                    command_id=cmd.command_id,
                    execution_status="ERROR_LOCKED",
                )
            elif cycle is not None and cycle.state == CycleState.APPROVED.value:
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    CycleState.EXPIRED,
                    reason="COMMAND_EXPIRED_BEFORE_EA_EXECUTION",
                    broker_verified_closed=True,
                )
                await _sync_dual_ai_run_execution_status(
                    db,
                    broker_account_id=ctx.account.id,
                    command_id=cmd.command_id,
                    execution_status="EXPIRED_MT5",
                )
            continue

        is_user_approved = cmd.idempotency_key.startswith(("place_limit_usr:", "place_market_usr:"))
        auto_ok = ctx.account.auto_trading_enabled or is_user_approved

        # DBS-SEC-001 + BUG-002: Block PLACE_PENDING_LIMIT if Emergency Stop is active or Auto Trading OFF (except explicit user approval)
        if cmd.action == "PLACE_PENDING_LIMIT" and (ctx.account.emergency_stop_active or not auto_ok):
            await _block_command_safely(cmd, "CANCELLED", "Blocked by emergency stop or disabled auto-trading")
            continue
        # Double-guard: PLACE_PENDING_LIMIT only allows BUY_LIMIT / SELL_LIMIT
        if cmd.action == "PLACE_PENDING_LIMIT" and cmd.order_type not in ("BUY_LIMIT", "SELL_LIMIT"):
            await _block_command_safely(cmd, "REJECTED", "Blocked non-limit order_type")
            continue
        # v2.0.2 + BUG-001/002: Separated Market Execution guard (supports FULL_AI, HYBRID, and DUAL_AI)
        if cmd.action == "PLACE_MARKET_ORDER":
            live_mkt_ok = (
                ctx.account.environment.upper() != "LIVE"
                or ctx.account.live_market_execution_confirmed_at is not None
            )
            ai_mkt_mode_ok = (
                ctx.account.full_ai_mode_enabled
                or str(getattr(ctx.account, "ai_operating_mode", "")).upper() == "DUAL_AI"
            )
            if (
                ctx.account.emergency_stop_active
                or not auto_ok
                or not ai_mkt_mode_ok
                or not ctx.account.market_execution_enabled
                or not live_mkt_ok
            ):
                await _block_command_safely(cmd, "CANCELLED", "Blocked market execution by safety policy")
                continue
            if cmd.order_type not in ("BUY_NOW", "SELL_NOW"):
                await _block_command_safely(cmd, "REJECTED", "Blocked invalid market order_type")
                continue
        if cmd.action == "MODIFY_PENDING":
            if ctx.account.emergency_stop_active:
                await _block_command_safely(cmd, "CANCELLED", "Blocked pending modification during emergency stop")
                continue
            if cmd.order_type not in ("BUY_LIMIT", "SELL_LIMIT"):
                await _block_command_safely(cmd, "REJECTED", "Blocked invalid modify pending order_type")
                continue
        cmd.status = "DISPATCHED"
        cmd.dispatched_at = cmd.dispatched_at or now
        out.append(
            {
                "command_id": cmd.command_id,
                "idempotency_key": cmd.idempotency_key,
                "setup_id": cmd.setup_id,
                "action": cmd.action,
                "symbol": cmd.symbol,
                "order_type": cmd.order_type,
                "volume": cmd.volume,
                "entry_price": cmd.entry_price,
                "stop_loss": cmd.stop_loss,
                "take_profit": cmd.take_profit,
                "deviation_points": cmd.deviation_points,
                "magic_number": cmd.magic_number,
                "comment": cmd.comment,
                "expires_at_utc": exp.isoformat(),
            }
        )
    await db.commit()
    return out


@router.post("/mt5/ea/commands/{command_id}/ack")
async def ea_ack_command(
    command_id: str,
    payload: EACommandAckPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(TradeCommand).where(
            TradeCommand.command_id == command_id,
            TradeCommand.broker_account_id == ctx.account.id,
        )
    )
    cmd = res.scalar_one_or_none()
    if cmd is None:
        raise HTTPException(status_code=404, detail="Trade command not found")

    # Idempotent ack: commit consumed EA nonce before returning cleanly (SEC-026)
    if cmd.status in ("EXECUTED", "REJECTED", "EXPIRED", "DUPLICATE"):
        await db.commit()
        return {"status": "deduplicated", "command_status": cmd.status}

    now = datetime.now(UTC)
    cmd.status = payload.status
    cmd.ea_retcode = payload.retcode
    cmd.ea_message = payload.message
    cmd.acknowledged_at = now
    msg_upper = (payload.message or "").upper()
    is_ambiguous_ack = (
        payload.status == "DUPLICATE"
        or (
            payload.status == "REJECTED"
            and (
                payload.retcode in _AMBIGUOUS_ENTRY_RETCODES
                or any(marker in msg_upper for marker in _AMBIGUOUS_MESSAGE_MARKERS)
            )
        )
    )

    cycle = await db.get(TradeCycle, cmd.trade_cycle_id)
    if cycle is not None and cmd.action == "PLACE_PENDING_LIMIT":
        if payload.status == "EXECUTED" and payload.broker_order_ticket:
            cycle.broker_order_ticket = payload.broker_order_ticket
            if cycle.state == CycleState.APPROVED.value:
                await trade_cycle_manager.transition(
                    db, cycle, CycleState.ORDER_PENDING, reason=f"EA_PLACED_TICKET_{payload.broker_order_ticket}"
                )
            db.add(
                PendingOrder(
                    trade_cycle_id=cycle.id,
                    broker_account_id=ctx.account.id,
                    command_id=cmd.command_id,
                    broker_ticket=payload.broker_order_ticket,
                    symbol=cmd.symbol,
                    order_type=cmd.order_type or "BUY_LIMIT",
                    volume=cmd.volume or 0.0,
                    price_open=cmd.entry_price or 0.0,
                    sl=cmd.stop_loss or 0.0,
                    tp=cmd.take_profit or 0.0,
                    expiration_utc=cmd.expires_at,
                    status="PLACED",
                    entry_thesis_json=(cycle.locked_params_json or {}).get("entry_thesis"),
                )
            )
            await _sync_dual_ai_run_execution_status(
                db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="EXECUTED_MT5"
            )
        elif is_ambiguous_ack:
            # DBS-SEC-002 + SEC-005: Fail-closed! NEVER release lock on duplicate/ambiguous rejection without MT5 reconciliation.
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"COMMAND_ACK_AMBIGUOUS_OR_DUPLICATE:{payload.status}:{payload.retcode}:{payload.message}",
                cycle=cycle,
            )
            await _sync_dual_ai_run_execution_status(
                db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="ERROR_LOCKED"
            )
        elif payload.status in ("REJECTED", "EXPIRED"):
            # Only release if cycle is still APPROVED and DB confirms zero active orders/positions
            open_pos_res = await db.execute(
                select(Position.id).where(
                    Position.broker_account_id == ctx.account.id,
                    Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
                )
            )
            open_pend_res = await db.execute(
                select(PendingOrder.id).where(
                    PendingOrder.broker_account_id == ctx.account.id,
                    PendingOrder.status == "PLACED",
                )
            )
            if open_pos_res.first() is not None or open_pend_res.first() is not None:
                await trade_cycle_manager.fail_closed_error_lock(
                    db,
                    broker_account=ctx.account,
                    reason=f"COMMAND_REJECTED_WITH_ACTIVE_EXPOSURE:{payload.retcode}",
                    cycle=cycle,
                )
                await _sync_dual_ai_run_execution_status(
                    db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="ERROR_LOCKED"
                )
            elif cycle.state == CycleState.APPROVED.value:
                next_st = CycleState.EXPIRED if payload.status == "EXPIRED" else CycleState.REJECTED
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    next_st,
                    reason=f"EA_{payload.status}_RETCODE_{payload.retcode}",
                    broker_verified_closed=True,
                )
                await _sync_dual_ai_run_execution_status(
                    db,
                    broker_account_id=ctx.account.id,
                    command_id=cmd.command_id,
                    execution_status="EXPIRED_MT5" if payload.status == "EXPIRED" else "REJECTED_MT5",
                )
                await create_notification(
                    db,
                    user_id=ctx.account.user_id,
                    broker_account_id=ctx.account.id,
                    category="EA_ORDER_REJECTED",
                    severity="WARNING",
                    title=f"Order {cmd.order_type or ''} Ditolak MT5 ({payload.status})".strip(),
                    message=f"Retcode {payload.retcode}: {payload.message or 'Tanpa pesan tambahan'} (Entry {cmd.entry_price}, SL {cmd.stop_loss}, TP {cmd.take_profit}).",
                    metadata={"command_id": cmd.command_id, "retcode": payload.retcode, "message": payload.message},
                )
        else:
            # Uncertain FAILED outcome -> fail-closed ERROR_LOCKED until reconciliation!
            await trade_cycle_manager.fail_closed_error_lock(
                db, broker_account=ctx.account, reason=f"COMMAND_ACK_UNCERTAIN:{payload.message}", cycle=cycle
            )
            await _sync_dual_ai_run_execution_status(
                db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="ERROR_LOCKED"
            )
    elif cycle is not None and cmd.action == "PLACE_MARKET_ORDER":
        if payload.status == "EXECUTED" and (payload.broker_position_ticket or payload.broker_order_ticket):
            pos_ticket = payload.broker_position_ticket or payload.broker_order_ticket
            cycle.broker_position_ticket = pos_ticket
            if payload.broker_order_ticket:
                cycle.broker_order_ticket = payload.broker_order_ticket
            if cycle.state == CycleState.APPROVED.value:
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    CycleState.POSITION_ACTIVE,
                    reason=f"EA_MARKET_EXECUTED_TICKET_{pos_ticket}",
                )
            pos_exists = await db.execute(
                select(Position.id).where(
                    Position.broker_account_id == ctx.account.id,
                    Position.broker_position_ticket == pos_ticket,
                )
            )
            if pos_exists.scalar_one_or_none() is None:
                db.add(
                    Position(
                        trade_cycle_id=cycle.id,
                        broker_account_id=ctx.account.id,
                        broker_position_ticket=pos_ticket or 0,
                        symbol=cmd.symbol,
                        direction="BUY" if cmd.order_type == "BUY_NOW" else "SELL",
                        volume_initial=cmd.volume or 0.0,
                        volume_current=cmd.volume or 0.0,
                        price_open=cmd.entry_price or 0.0,
                        sl=cmd.stop_loss or 0.0,
                        tp=cmd.take_profit or 0.0,
                        status="OPEN",
                        opened_at_utc=now,
                    )
                )
            await _sync_dual_ai_run_execution_status(
                db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="EXECUTED_MT5"
            )
        elif is_ambiguous_ack:
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"MARKET_ACK_AMBIGUOUS_OR_DUPLICATE:{payload.status}:{payload.retcode}:{payload.message}",
                cycle=cycle,
            )
            await _sync_dual_ai_run_execution_status(
                db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="ERROR_LOCKED"
            )
        elif payload.status in ("REJECTED", "EXPIRED") and cycle.state == CycleState.APPROVED.value:
            open_pos_res = await db.execute(
                select(Position.id).where(
                    Position.broker_account_id == ctx.account.id,
                    Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
                )
            )
            open_pend_res = await db.execute(
                select(PendingOrder.id).where(
                    PendingOrder.broker_account_id == ctx.account.id,
                    PendingOrder.status == "PLACED",
                )
            )
            if open_pos_res.first() is not None or open_pend_res.first() is not None:
                await trade_cycle_manager.fail_closed_error_lock(
                    db,
                    broker_account=ctx.account,
                    reason=f"MARKET_REJECTED_WITH_ACTIVE_EXPOSURE:{payload.retcode}",
                    cycle=cycle,
                )
                await _sync_dual_ai_run_execution_status(
                    db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="ERROR_LOCKED"
                )
            else:
                next_st = CycleState.EXPIRED if payload.status == "EXPIRED" else CycleState.REJECTED
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    next_st,
                    reason=f"EA_MARKET_{payload.status}_RETCODE_{payload.retcode}",
                    broker_verified_closed=True,
                )
                await _sync_dual_ai_run_execution_status(
                    db,
                    broker_account_id=ctx.account.id,
                    command_id=cmd.command_id,
                    execution_status="EXPIRED_MT5" if payload.status == "EXPIRED" else "REJECTED_MT5",
                )
                await create_notification(
                    db,
                    user_id=ctx.account.user_id,
                    broker_account_id=ctx.account.id,
                    category="EA_ORDER_REJECTED",
                    severity="WARNING",
                    title=f"Market Order {cmd.order_type or ''} Ditolak MT5 ({payload.status})".strip(),
                    message=f"Retcode {payload.retcode}: {payload.message or 'Tanpa pesan tambahan'} (SL {cmd.stop_loss}, TP {cmd.take_profit}).",
                    metadata={"command_id": cmd.command_id, "retcode": payload.retcode, "message": payload.message},
                )
        else:
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"MARKET_ACK_UNCERTAIN:{payload.status}:{payload.message}",
                cycle=cycle,
            )
            await _sync_dual_ai_run_execution_status(
                db, broker_account_id=ctx.account.id, command_id=cmd.command_id, execution_status="ERROR_LOCKED"
            )
    elif cycle is not None and cmd.action == "MODIFY_PENDING":
        if payload.status == "EXECUTED":
            po_res = await db.execute(
                select(PendingOrder)
                .where(PendingOrder.trade_cycle_id == cycle.id, PendingOrder.status == "PLACED")
                .order_by(PendingOrder.created_at.desc())
                .limit(1)
            )
            po = po_res.scalar_one_or_none()
            if po is not None:
                if cmd.entry_price is not None:
                    po.price_open = cmd.entry_price
                if cmd.stop_loss is not None:
                    po.sl = cmd.stop_loss
                if cmd.take_profit is not None:
                    po.tp = cmd.take_profit
                po.modification_count += 1
                po.expiration_utc = cmd.expires_at
                await record_audit(
                    db,
                    event_type="PENDING_ORDER_MODIFIED_CONFIRMED",
                    resource_type="pending_order",
                    actor_type="EA",
                    user_id=ctx.account.user_id,
                    broker_account_id=ctx.account.id,
                    resource_id=po.id,
                    details={
                        "ticket": po.broker_ticket,
                        "entry": po.price_open,
                        "sl": po.sl,
                        "tp": po.tp,
                        "modification_count": po.modification_count,
                    },
                )
        elif payload.status in ("FAILED", "REJECTED", "EXPIRED", "DUPLICATE"):
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"MODIFY_PENDING_FAILED_AT_MT5:{payload.status}:{payload.retcode}:{payload.message}",
                cycle=cycle,
            )
            await create_notification(
                db,
                user_id=ctx.account.user_id,
                broker_account_id=ctx.account.id,
                category="PENDING_MODIFY_FAILED",
                severity="CRITICAL",
                title="Modifikasi Pending Order Gagal di MT5",
                message=f"Retcode={payload.retcode}: {payload.message}. Siklus dikunci ke ERROR_LOCKED.",
            )
    elif cycle is not None and cmd.action in ("CLOSE_POSITION", "CANCEL_PENDING"):
        # DBS-SEC-010: Never leave a cycle silently stuck in CLOSING if close/cancel failed/ambiguous at MT5!
        if payload.status in ("FAILED", "REJECTED", "EXPIRED", "DUPLICATE"):
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"{cmd.action}_FAILED_AT_MT5:{payload.status}:{payload.retcode}:{payload.message}",
                cycle=cycle,
            )
            await create_notification(
                db,
                user_id=ctx.account.user_id,
                broker_account_id=ctx.account.id,
                category="EMERGENCY_CLOSE_FAILED",
                severity="CRITICAL",
                title=f"Perintah {cmd.action} Gagal di MT5",
                message=f"Retcode={payload.retcode}: {payload.message}. Siklus dikunci ke ERROR_LOCKED — periksa posisi di MT5.",
            )
        elif cmd.action == "CANCEL_PENDING" and payload.status == "EXECUTED":
            # Mark active pending order row(s) as CANCELLED now that MT5 confirmed cancellation
            po_res = await db.execute(
                select(PendingOrder).where(
                    PendingOrder.trade_cycle_id == cycle.id,
                    PendingOrder.status == "PLACED",
                )
            )
            for po in po_res.scalars().all():
                po.status = "CANCELLED"

            # v2.0.2 CANCEL-FIRST REPLACEMENT / MARKET CONVERSION:
            # Only AFTER old pending order is confirmed cancelled by MT5 do we queue the replacement!
            locked = dict(cycle.locked_params_json or {})
            repl = locked.pop("pending_replacement", None)
            if (
                isinstance(repl, dict)
                and cycle.state == CycleState.ORDER_PENDING.value
                and not ctx.account.emergency_stop_active
                and ctx.account.auto_trading_enabled
            ):
                cycle.locked_params_json = locked
                if repl.get("direction") in ("BUY", "SELL"):
                    cycle.direction = repl["direction"]
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    CycleState.APPROVED,
                    reason="CANCEL_CONFIRMED_BEFORE_REPLACEMENT",
                )
                repl_corr = str(repl.get("correlation_id") or "") or None
                if repl.get("action") == "PLACE_MARKET_ORDER":
                    live_mkt_ok = (
                        ctx.account.environment.upper() != "LIVE"
                        or ctx.account.live_market_execution_confirmed_at is not None
                    )
                    if ctx.account.market_execution_enabled and live_mkt_ok:
                        await trade_cycle_manager.create_idempotent_market_command(
                            db,
                            cycle=cycle,
                            order_type=str(repl.get("order_type", "BUY_NOW")),
                            volume=float(repl.get("volume", 0.0)),
                            entry_price=float(repl.get("entry_price", 0.0)),
                            stop_loss=float(repl.get("stop_loss", 0.0)),
                            take_profit=float(repl.get("take_profit", 0.0)),
                            deviation_points=int(ctx.account.max_market_slippage_points),
                            idempotency_suffix=repl_corr,
                        )
                    else:
                        await trade_cycle_manager.transition(
                            db,
                            cycle,
                            CycleState.CANCELLED,
                            reason="MARKET_EXECUTION_DISABLED_AFTER_CANCEL",
                            broker_verified_closed=True,
                        )
                else:
                    await trade_cycle_manager.create_idempotent_pending_limit_command(
                        db,
                        cycle=cycle,
                        order_type=str(repl.get("order_type", "BUY_LIMIT")),
                        volume=float(repl.get("volume", 0.0)),
                        entry_price=float(repl.get("entry_price", 0.0)),
                        stop_loss=float(repl.get("stop_loss", 0.0)),
                        take_profit=float(repl.get("take_profit", 0.0)),
                        expiry_minutes=int(repl.get("expiry_minutes", 120)),
                        idempotency_suffix=repl_corr,
                    )

    await db.commit()
    return {"status": "acknowledged", "command_status": cmd.status, "cycle_state": cycle.state if cycle else None}


@router.post("/mt5/ea/events")
async def ea_ingest_event(
    payload: EAEventPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # DBS-SEC-003 + SEC-026: Persistent cross-worker event deduplication with IntegrityError race guard + nonce commit
    existing_evt = await db.execute(
        select(EAProcessedEvent.id).where(
            EAProcessedEvent.broker_account_id == ctx.account.id,
            EAProcessedEvent.event_idempotency_key == payload.event_idempotency_key,
        )
    )
    if existing_evt.scalar_one_or_none() is not None:
        await db.commit()
        return {"status": "deduplicated"}
    try:
        async with db.begin_nested():
            db.add(
                EAProcessedEvent(
                    broker_account_id=ctx.account.id,
                    event_idempotency_key=payload.event_idempotency_key,
                    event_type=payload.event_type,
                )
            )
            await db.flush()
    except IntegrityError:
        await db.commit()
        return {"status": "deduplicated"}

    cycle = await trade_cycle_manager.get_active_cycle(db, ctx.account.id)
    now = payload.broker_time_utc or datetime.now(UTC)

    if payload.event_type in ("ORDER_FILLED", "ORDER_PARTIAL") and cycle is not None:
        if payload.broker_position_ticket:
            cycle.broker_position_ticket = payload.broker_position_ticket
        if cycle.state == CycleState.ORDER_PENDING.value:
            await trade_cycle_manager.transition(
                db, cycle, CycleState.POSITION_ACTIVE, reason=f"MT5_{payload.event_type}"
            )
        # Update pending order & create Position
        if payload.broker_order_ticket:
            po_res = await db.execute(
                select(PendingOrder).where(
                    PendingOrder.broker_account_id == ctx.account.id,
                    PendingOrder.broker_ticket == payload.broker_order_ticket,
                )
            )
            po = po_res.scalar_one_or_none()
            if po:
                po.status = "PARTIAL_FILLED" if payload.event_type == "ORDER_PARTIAL" else "FILLED"
        if payload.broker_position_ticket:
            pos_res = await db.execute(
                select(Position).where(
                    Position.broker_account_id == ctx.account.id,
                    Position.broker_position_ticket == payload.broker_position_ticket,
                )
            )
            if pos_res.scalar_one_or_none() is None:
                db.add(
                    Position(
                        trade_cycle_id=cycle.id,
                        broker_account_id=ctx.account.id,
                        broker_position_ticket=payload.broker_position_ticket,
                        symbol=payload.symbol,
                        direction=payload.direction or cycle.direction or "BUY",
                        volume_initial=payload.volume or 0.0,
                        volume_current=payload.volume or 0.0,
                        price_open=payload.price or 0.0,
                        sl=payload.sl or 0.0,
                        tp=payload.tp or 0.0,
                        status="PARTIAL" if payload.event_type == "ORDER_PARTIAL" else "OPEN",
                        opened_at_utc=now,
                    )
                )

    elif payload.event_type in ("ORDER_CANCELLED", "ORDER_EXPIRED") and cycle is not None:
        if payload.broker_order_ticket:
            po_res = await db.execute(
                select(PendingOrder).where(
                    PendingOrder.broker_account_id == ctx.account.id,
                    PendingOrder.broker_ticket == payload.broker_order_ticket,
                )
            )
            po = po_res.scalar_one_or_none()
            if po:
                po.status = "CANCELLED" if payload.event_type == "ORDER_CANCELLED" else "EXPIRED"

        # CRITICAL SAFETY RULE: If pending cancelled/expired BUT a related position exists (partial fill),
        # lock MUST STAY ACTIVE in POSITION_ACTIVE!
        if payload.remaining_open_positions > 0:
            if cycle.state == CycleState.ORDER_PENDING.value:
                await trade_cycle_manager.transition(
                    db, cycle, CycleState.POSITION_ACTIVE, reason="PENDING_CANCELLED_BUT_POSITION_OPEN"
                )
        elif (
            payload.remaining_pending_orders == 0
            and cycle.state == CycleState.ORDER_PENDING.value
            and not (cycle.locked_params_json or {}).get("pending_replacement")
        ):
            target = CycleState.CANCELLED if payload.event_type == "ORDER_CANCELLED" else CycleState.EXPIRED
            await trade_cycle_manager.transition(
                db, cycle, target, reason=f"MT5_VERIFIED_{payload.event_type}", broker_verified_closed=True
            )

    elif payload.event_type in ("POSITION_CLOSED", "SL_HIT", "TP_HIT") and cycle is not None:
        if payload.broker_deal_ticket:
            d_exists = await db.execute(
                select(Deal.id).where(
                    Deal.broker_account_id == ctx.account.id,
                    Deal.broker_deal_ticket == payload.broker_deal_ticket,
                )
            )
            if d_exists.scalar_one_or_none() is None:
                try:
                    async with db.begin_nested():
                        db.add(
                            Deal(
                                trade_cycle_id=cycle.id,
                                broker_account_id=ctx.account.id,
                                broker_deal_ticket=payload.broker_deal_ticket,
                                broker_order_ticket=payload.broker_order_ticket,
                                broker_position_ticket=payload.broker_position_ticket,
                                symbol=payload.symbol,
                                entry_type="OUT",
                                direction=payload.direction or cycle.direction or "BUY",
                                volume=payload.volume or 0.0,
                                price=payload.price or 0.0,
                                commission=payload.commission,
                                swap=payload.swap,
                                fee=payload.fee,
                                profit=payload.profit,
                                deal_time_utc=now,
                                comment=payload.event_type,
                            )
                        )
                        await db.flush()
                except IntegrityError:
                    pass

        if payload.remaining_open_positions == 0 and payload.remaining_pending_orders == 0:
            if payload.broker_position_ticket:
                pos_res = await db.execute(
                    select(Position).where(
                        Position.broker_account_id == ctx.account.id,
                        Position.broker_position_ticket == payload.broker_position_ticket,
                    )
                )
                pos_row = pos_res.scalar_one_or_none()
                if pos_row:
                    pos_row.status = "CLOSED"
                    pos_row.realized_profit = payload.profit
                    pos_row.closed_at_utc = now
                    pos_row.close_reason = payload.event_type
            if cycle.state in (CycleState.POSITION_ACTIVE.value, CycleState.CLOSING.value):
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    CycleState.CLOSED,
                    reason=f"MT5_VERIFIED_{payload.event_type}",
                    broker_verified_closed=True,
                )

    elif payload.event_type == "BROKER_ERROR":
        await create_notification(
            db,
            user_id=ctx.account.user_id,
            broker_account_id=ctx.account.id,
            category="BROKER_ERROR",
            severity="ERROR",
            title=f"MT5 Broker Error (retcode={payload.retcode})",
            message=payload.message,
        )

    await db.commit()
    return {"status": "processed", "cycle_state": cycle.state if cycle else "IDLE"}


@router.post("/mt5/ea/reconcile-snapshot")
async def ea_reconcile_snapshot(
    payload: EAReconcileSnapshotPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # v2.0.4: Auto-sync recent closed MT5 deals idempotently so Trade History & Reports
    # always match 100% of actual MT5 broker deals (even if a live event was missed).
    deals_synced = 0
    for item in payload.recent_deals[:100]:
        try:
            deal_ticket = int(item.get("deal_ticket") or item.get("ticket") or 0)
            if deal_ticket <= 0:
                continue
            existing_res = await db.execute(
                select(Deal.id).where(
                    Deal.broker_account_id == ctx.account.id,
                    Deal.broker_deal_ticket == deal_ticket,
                )
            )
            if existing_res.scalar_one_or_none() is not None:
                continue
            raw_time = item.get("deal_time_utc")
            if isinstance(raw_time, str) and raw_time:
                try:
                    deal_dt = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
                    if deal_dt.tzinfo is None:
                        deal_dt = deal_dt.replace(tzinfo=UTC)
                except ValueError:
                    deal_dt = datetime.now(UTC)
            else:
                deal_dt = datetime.now(UTC)
            entry_t = str(item.get("entry_type") or "OUT").upper()[:16]
            if entry_t not in ("IN", "OUT", "INOUT"):
                entry_t = "OUT"
            dir_val = str(item.get("direction") or "BUY").upper()[:8]
            if dir_val not in ("BUY", "SELL"):
                dir_val = "BUY"
            ord_tkt = int(item["order_ticket"]) if item.get("order_ticket") else None
            pos_tkt = int(item["position_ticket"]) if item.get("position_ticket") else None
            # AI-016: Link reconciled Deal back to its TradeCycle so Dual-AI Scorecard PnL stays accurate
            matched_cycle_id: str | None = None
            if pos_tkt:
                mc_res = await db.execute(
                    select(TradeCycle.id)
                    .where(
                        TradeCycle.broker_account_id == ctx.account.id,
                        TradeCycle.broker_position_ticket == pos_tkt,
                    )
                    .order_by(TradeCycle.created_at.desc())
                    .limit(1)
                )
                matched_cycle_id = mc_res.scalar_one_or_none()
            if matched_cycle_id is None and ord_tkt:
                mc_res2 = await db.execute(
                    select(TradeCycle.id)
                    .where(
                        TradeCycle.broker_account_id == ctx.account.id,
                        TradeCycle.broker_order_ticket == ord_tkt,
                    )
                    .order_by(TradeCycle.created_at.desc())
                    .limit(1)
                )
                matched_cycle_id = mc_res2.scalar_one_or_none()
            try:
                async with db.begin_nested():
                    db.add(
                        Deal(
                            trade_cycle_id=matched_cycle_id,
                            broker_account_id=ctx.account.id,
                            broker_deal_ticket=deal_ticket,
                            broker_order_ticket=ord_tkt,
                            broker_position_ticket=pos_tkt,
                            symbol=str(item.get("symbol") or ctx.account.active_symbol)[:32],
                            entry_type=entry_t,
                            direction=dir_val,
                            volume=float(item.get("volume") or 0.0),
                            price=float(item.get("price") or 0.0),
                            commission=float(item.get("commission") or 0.0),
                            swap=float(item.get("swap") or 0.0),
                            profit=float(item.get("profit") or 0.0),
                            fee=float(item.get("fee") or 0.0),
                            deal_time_utc=deal_dt,
                            comment=str(item.get("comment") or "MT5_RECONCILE_SYNC")[:128],
                        )
                    )
                    await db.flush()
                deals_synced += 1
            except IntegrityError:
                continue
        except (TypeError, ValueError):
            continue

    result = await reconcile_mt5_snapshot(
        db,
        account=ctx.account,
        connection=ctx.connection,
        terminal_connected=payload.terminal_connected,
        mt5_pending_orders=payload.pending_orders,
        mt5_open_positions=payload.open_positions,
    )
    result["deals_synced"] = deals_synced
    return result
