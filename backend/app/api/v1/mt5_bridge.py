"""REST API router for MT5 Connection Management (User) and MT5 EA Bridge (HMAC Authenticated)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import create_notification, record_audit
from app.auth.dependencies import get_current_user, get_owned_account
from app.core.config import get_settings
from app.core.security import SecretCipher, generate_secure_token
from app.database.session import AsyncSessionLocal, get_db
from app.decision.pipeline import run_decision_pipeline
from app.market_data.validator import Candle
from app.models.entities import (
    AccountSnapshot,
    BrokerAccount,
    Deal,
    EAProcessedEvent,
    LotSetting,
    MarketData,
    MT5Connection,
    PendingOrder,
    Position,
    RiskSetting,
    Strategy,
    StrategyModeProfile,
    TradeCommand,
    TradeCycle,
    User,
    VPSHeartbeat,
)
from app.monitoring.ws_hub import ws_hub
from app.mt5_bridge.auth import EAAuthContext, verify_ea_request
from app.mt5_bridge.reconciler import reconcile_mt5_snapshot
from app.strategies.execution.stale_pending import evaluate_stale_pending
from app.strategies.modes import resolve_mode_config
from app.strategies.smc.indicators import compute_atr
from app.trade_cycle.manager import CycleState, trade_cycle_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["MT5 Bridge & EA"])

# Per-account async lock to serialize background pipeline & stale-pending evaluation
_account_eval_locks: dict[str, asyncio.Lock] = {}
_background_tasks: set[asyncio.Task[Any]] = set()


def _get_account_eval_lock(account_id: str) -> asyncio.Lock:
    lock = _account_eval_locks.get(account_id)
    if lock is None:
        lock = asyncio.Lock()
        _account_eval_locks[account_id] = lock
    return lock


async def _load_account_tf_candles(
    db: AsyncSession,
    *,
    account_id: str,
    symbol: str,
    tf_name: str,
    limit: int = 80,
) -> list[Candle]:
    """Load strictly closed candles for a specific broker account and timeframe."""
    q = await db.execute(
        select(MarketData)
        .where(
            MarketData.broker_account_id == account_id,
            MarketData.symbol == symbol,
            MarketData.timeframe == tf_name,
            MarketData.is_closed.is_(True),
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


async def _run_post_market_data_evaluation(account_id: str, inserted_tfs: set[str]) -> None:
    """Run stale-pending check or decision pipeline asynchronously without blocking EA HTTP requests."""
    lock = _get_account_eval_lock(account_id)
    if lock.locked():
        return

    async with lock:
        try:
            async with AsyncSessionLocal() as db:
                acct = await db.get(BrokerAccount, account_id)
                if acct is None or not acct.auto_trading_enabled or acct.emergency_stop_active:
                    return

                mt5_res = await db.execute(
                    select(MT5Connection).where(MT5Connection.broker_account_id == acct.id)
                )
                mt5_conn = mt5_res.scalar_one_or_none()

                # Load user's custom StrategyModeProfile from DB if present, merged onto safe defaults
                prof_res = await db.execute(
                    select(StrategyModeProfile)
                    .join(Strategy, StrategyModeProfile.strategy_id == Strategy.id)
                    .where(
                        Strategy.user_id == acct.user_id,
                        Strategy.is_active.is_(True),
                        StrategyModeProfile.mode == acct.active_mode,
                    )
                    .limit(1)
                )
                db_profile = prof_res.scalar_one_or_none()
                mode_cfg = resolve_mode_config(acct.active_mode, db_profile)

                entry_bars = await _load_account_tf_candles(
                    db, account_id=acct.id, symbol=acct.active_symbol, tf_name=mode_cfg.entry_timeframe
                )
                if len(entry_bars) < 15:
                    return

                # 1. Check active cycle first: if ORDER_PENDING, evaluate stale pending invalidation
                active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
                if active_cycle is not None:
                    if active_cycle.state == CycleState.ORDER_PENDING.value:
                        pend_res = await db.execute(
                            select(PendingOrder)
                            .where(
                                PendingOrder.trade_cycle_id == active_cycle.id,
                                PendingOrder.status == "PLACED",
                            )
                            .limit(1)
                        )
                        pend = pend_res.scalar_one_or_none()
                        if pend is not None:
                            # Latest closed close from M1 (if available) or entry timeframe
                            m1_bars = await _load_account_tf_candles(
                                db, account_id=acct.id, symbol=acct.active_symbol, tf_name="M1", limit=5
                            )
                            latest_close = m1_bars[-1].close if m1_bars else entry_bars[-1].close
                            atr_val = compute_atr(entry_bars, period=mode_cfg.atr_period)
                            tf_minutes = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}.get(
                                mode_cfg.entry_timeframe, 5
                            )
                            placed_at = (
                                pend.created_at
                                if pend.created_at.tzinfo
                                else pend.created_at.replace(tzinfo=UTC)
                            )
                            bars_elapsed = max(0, int((datetime.now(UTC) - placed_at).total_seconds() // (tf_minutes * 60)))
                            stale = evaluate_stale_pending(
                                order_type=pend.order_type,
                                entry_price=pend.price_open,
                                stop_loss=pend.sl,
                                current_close=latest_close,
                                atr=atr_val,
                                bars_elapsed=bars_elapsed,
                                max_pending_bars=mode_cfg.stale_pending_max_bars,
                                runaway_atr_mult=mode_cfg.stale_pending_runaway_atr,
                            )
                            if stale.should_cancel:
                                idem_key = f"stale_cancel:{active_cycle.id}"
                                existing_cancel = await db.execute(
                                    select(TradeCommand.id).where(TradeCommand.idempotency_key == idem_key)
                                )
                                if existing_cancel.scalar_one_or_none() is None:
                                    db.add(
                                        TradeCommand(
                                            command_id=f"cmd_{uuid.uuid4().hex[:16]}",
                                            idempotency_key=idem_key,
                                            trade_cycle_id=active_cycle.id,
                                            broker_account_id=acct.id,
                                            setup_id=active_cycle.setup_id,
                                            action="CANCEL_PENDING",
                                            symbol=active_cycle.symbol,
                                            expires_at=datetime.now(UTC) + timedelta(minutes=10),
                                            status="CREATED",
                                            comment=f"DBS STALE CANCEL: {stale.reason or 'STALE'}"[:64],
                                        )
                                    )
                                    await db.commit()
                    return

                # 2. IDLE -> Only evaluate new entry setup when the mode's entry timeframe closed
                if mode_cfg.entry_timeframe not in inserted_tfs:
                    return

                conf_bars = await _load_account_tf_candles(
                    db, account_id=acct.id, symbol=acct.active_symbol, tf_name=mode_cfg.confirmation_timeframe
                )
                htf_bars = await _load_account_tf_candles(
                    db, account_id=acct.id, symbol=acct.active_symbol, tf_name=mode_cfg.higher_timeframe
                )
                snap_res = await db.execute(
                    select(AccountSnapshot)
                    .where(AccountSnapshot.broker_account_id == acct.id)
                    .order_by(AccountSnapshot.created_at.desc())
                    .limit(1)
                )
                risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
                lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
                await run_decision_pipeline(
                    db,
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
                await db.commit()
        except Exception:
            logger.exception("Async post-market-data evaluation failed for account %s", account_id)

def clear_processed_event_keys() -> None:
    """No-op compatibility hook: EA event dedup is now persisted in PostgreSQL/SQLite (DBS-SEC-003)."""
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
    retcode: int | None = None
    message: str = ""
    remaining_open_positions: int = 0
    remaining_pending_orders: int = 0
    broker_time_utc: datetime | None = None


class EAReconcileSnapshotPayload(BaseModel):
    terminal_connected: bool = True
    pending_orders: list[dict[str, Any]] = Field(default_factory=list)
    open_positions: list[dict[str, Any]] = Field(default_factory=list)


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
    now = datetime.now(UTC)
    settings = get_settings()
    if mt5 is None or mt5.reconciliation_status != "OK" or mt5.last_reconciliation_at is None:
        raise HTTPException(
            status_code=400,
            detail="Cannot clear ERROR_LOCKED until MT5 reconciliation confirms OK with 0 exposure.",
        )

    # DBS-SEC-015: Ensure reconciliation is fresh and occurred AFTER the cycle was locked
    last_rec = (
        mt5.last_reconciliation_at
        if mt5.last_reconciliation_at.tzinfo
        else mt5.last_reconciliation_at.replace(tzinfo=UTC)
    )
    locked_at = (
        cycle.locked_at
        if cycle.locked_at.tzinfo
        else cycle.locked_at.replace(tzinfo=UTC)
    )
    if last_rec <= locked_at or (now - last_rec).total_seconds() > settings.ea_heartbeat_stale_seconds:
        raise HTTPException(
            status_code=400,
            detail="Cannot clear ERROR_LOCKED: MT5 reconciliation snapshot is stale or predates the error lock.",
        )

    open_pos_res = await db.execute(
        select(Position.id).where(
            Position.broker_account_id == acct.id,
            Position.status.in_(["OPEN", "PARTIAL"]),
        )
    )
    open_pend_res = await db.execute(
        select(PendingOrder.id).where(
            PendingOrder.broker_account_id == acct.id,
            PendingOrder.status == "PLACED",
        )
    )
    if open_pos_res.first() is not None or open_pend_res.first() is not None:
        raise HTTPException(
            status_code=400,
            detail="Cannot clear ERROR_LOCKED while active positions or pending orders exist in DB.",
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
    return {"status": "ok", "server_time_utc": now.isoformat(), "auto_trading_enabled": acct.auto_trading_enabled}


@router.post("/mt5/ea/symbol-specs")
async def ea_symbol_specs(
    payload: EASymbolSpecsPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ctx.account.symbol_specs_json = payload.model_dump()
    ctx.account.leverage = payload.leverage
    await db.commit()
    return {"status": "synced", "symbol": payload.symbol}


@router.post("/mt5/ea/market-data")
async def ea_market_data(
    payload: EAMarketDataPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    inserted = 0
    inserted_tfs: set[str] = set()
    for c in payload.candles:
        if not c.is_closed:
            continue
        ts = c.candle_time_utc if c.candle_time_utc.tzinfo else c.candle_time_utc.replace(tzinfo=UTC)
        tf_upper = c.timeframe.upper()
        exists = await db.execute(
            select(MarketData.id).where(
                MarketData.broker_account_id == ctx.account.id,
                MarketData.symbol == payload.symbol.upper(),
                MarketData.timeframe == tf_upper,
                MarketData.candle_time_utc == ts,
                MarketData.data_source == "MT5_EA",
            )
        )
        if exists.scalar_one_or_none() is None:
            db.add(
                MarketData(
                    broker_account_id=ctx.account.id,
                    symbol=payload.symbol.upper(),
                    timeframe=tf_upper,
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
            inserted += 1
            inserted_tfs.add(tf_upper)
    await db.commit()

    pipeline_status: str | None = None
    if inserted > 0:
        await ws_hub.broadcast_to_user(
            ctx.account.user_id,
            "market_update",
            {"symbol": payload.symbol.upper(), "inserted_closed_candles": inserted},
            account_id=ctx.account.id,
        )

        # Schedule async pipeline / stale-pending evaluation so EA WebRequest never blocks on AI latency
        if ctx.account.auto_trading_enabled and not ctx.account.emergency_stop_active:
            task = asyncio.create_task(_run_post_market_data_evaluation(ctx.account.id, inserted_tfs))
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)
            pipeline_status = "SCHEDULED_ASYNC"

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
    target_symbol = (symbol or acct.active_symbol).upper()
    target_tf = timeframe.upper()

    c_res = await db.execute(
        select(MarketData)
        .where(
            MarketData.broker_account_id == acct.id,
            MarketData.symbol == target_symbol,
            MarketData.timeframe == target_tf,
            MarketData.is_closed.is_(True),
        )
        .order_by(MarketData.candle_time_utc.desc())
        .limit(limit)
    )
    rows = list(reversed(c_res.scalars().all()))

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


@router.get("/mt5/ea/commands")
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
    for cmd in cmds:
        exp = cmd.expires_at if cmd.expires_at.tzinfo else cmd.expires_at.replace(tzinfo=UTC)
        if exp <= now:
            cmd.status = "EXPIRED"
            continue
        # DBS-SEC-001: Never dispatch PLACE_PENDING_LIMIT when Emergency Stop is active or Auto Trading is OFF
        if cmd.action == "PLACE_PENDING_LIMIT" and (
            ctx.account.emergency_stop_active or not ctx.account.auto_trading_enabled
        ):
            cmd.status = "CANCELLED"
            cmd.ea_message = "BLOCKED_BY_EMERGENCY_STOP_OR_AUTO_TRADING_OFF"
            continue
        # Double-guard: NEVER dispatch a market order!
        if cmd.action == "PLACE_PENDING_LIMIT" and cmd.order_type not in ("BUY_LIMIT", "SELL_LIMIT"):
            cmd.status = "REJECTED"
            cmd.ea_message = "Blocked non-limit order_type"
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

    # Idempotent ack: if already finalized, return cleanly
    if cmd.status in ("EXECUTED", "REJECTED", "EXPIRED"):
        return {"status": "deduplicated", "command_status": cmd.status}

    now = datetime.now(UTC)
    cmd.status = payload.status
    cmd.ea_retcode = payload.retcode
    cmd.ea_message = payload.message
    cmd.acknowledged_at = now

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
                )
            )
        elif payload.status == "DUPLICATE" or "DUPLICATE_COMMAND_BLOCKED_LOCALLY" in (payload.message or ""):
            # DBS-SEC-002: Duplicate command means order may already exist on MT5 -> fail-closed ERROR_LOCKED until reconciliation
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"DUPLICATE_COMMAND_ACK_AWAITING_MT5_RECONCILIATION:{payload.message}",
                cycle=cycle,
            )
        elif payload.status in ("REJECTED", "EXPIRED"):
            # DBS-SEC-002: Deterministic pre-execution rejections may release pre-broker APPROVED cycle;
            # ambiguous/unknown retcodes fail-closed to ERROR_LOCKED until MT5 reconciliation verifies 0 exposure.
            deterministic_reject_retcodes = {10013, 10014, 10015, 10016, 10017, 10018, 10019, 10022, 10027}
            if cycle.state == CycleState.APPROVED.value and (
                payload.status == "EXPIRED" or payload.retcode in deterministic_reject_retcodes
            ):
                next_st = CycleState.EXPIRED if payload.status == "EXPIRED" else CycleState.REJECTED
                await trade_cycle_manager.transition(
                    db,
                    cycle,
                    next_st,
                    reason=f"EA_{payload.status}_RETCODE_{payload.retcode}",
                    broker_verified_closed=False,
                )
            else:
                await trade_cycle_manager.fail_closed_error_lock(
                    db,
                    broker_account=ctx.account,
                    reason=f"AMBIGUOUS_REJECT_RETCODE_{payload.retcode}:{payload.message}",
                    cycle=cycle,
                )
        else:
            # Uncertain FAILED outcome -> fail-closed ERROR_LOCKED until reconciliation!
            await trade_cycle_manager.fail_closed_error_lock(
                db, broker_account=ctx.account, reason=f"COMMAND_ACK_UNCERTAIN:{payload.message}", cycle=cycle
            )
    elif cycle is not None and cmd.action in ("CLOSE_POSITION", "CANCEL_PENDING"):
        # DBS-SEC-010: If close/cancel fails, never stay stuck in CLOSING -> fail-closed ERROR_LOCKED
        if payload.status in ("FAILED", "REJECTED", "EXPIRED"):
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=ctx.account,
                reason=f"{cmd.action}_FAILED_RETCODE_{payload.retcode}:{payload.message}",
                cycle=cycle,
            )

    await db.commit()
    return {"status": "acknowledged", "command_status": cmd.status, "cycle_state": cycle.state if cycle else None}


@router.post("/mt5/ea/events")
async def ea_ingest_event(
    payload: EAEventPayload,
    ctx: EAAuthContext = Depends(verify_ea_request),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # DBS-SEC-003: Persistent DB-backed event deduplication
    evt_rec = EAProcessedEvent(
        broker_account_id=ctx.account.id,
        event_idempotency_key=payload.event_idempotency_key,
    )
    try:
        async with db.begin_nested():
            db.add(evt_rec)
            await db.flush()
    except IntegrityError:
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
        elif payload.remaining_pending_orders == 0 and cycle.state == CycleState.ORDER_PENDING.value:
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
                        profit=payload.profit,
                        deal_time_utc=now,
                        comment=payload.event_type,
                    )
                )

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
    result = await reconcile_mt5_snapshot(
        db,
        account=ctx.account,
        connection=ctx.connection,
        terminal_connected=payload.terminal_connected,
        mt5_pending_orders=payload.pending_orders,
        mt5_open_positions=payload.open_positions,
    )
    return result
