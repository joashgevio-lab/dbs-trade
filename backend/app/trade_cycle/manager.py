"""Single Active Trade Cycle Manager with Persistent Database Lock & Fail-Closed Reconciliation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import create_notification, record_audit
from app.models.entities import BrokerAccount, RiskSetting, TradeCommand, TradeCycle


class CycleState(StrEnum):
    IDLE = "IDLE"
    CANDIDATE_DETECTED = "CANDIDATE_DETECTED"
    AI_PENDING = "AI_PENDING"
    APPROVED = "APPROVED"
    ORDER_PENDING = "ORDER_PENDING"
    POSITION_ACTIVE = "POSITION_ACTIVE"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"
    ERROR_LOCKED = "ERROR_LOCKED"


TERMINAL_STATES = {
    CycleState.CLOSED,
    CycleState.CANCELLED,
    CycleState.EXPIRED,
    CycleState.REJECTED,
}

ALLOWED_TRANSITIONS: dict[CycleState, set[CycleState]] = {
    CycleState.CANDIDATE_DETECTED: {CycleState.AI_PENDING, CycleState.REJECTED, CycleState.EXPIRED, CycleState.ERROR_LOCKED},
    CycleState.AI_PENDING: {CycleState.APPROVED, CycleState.REJECTED, CycleState.EXPIRED, CycleState.ERROR_LOCKED},
    CycleState.APPROVED: {
        CycleState.ORDER_PENDING,
        CycleState.POSITION_ACTIVE,
        CycleState.CANCELLED,
        CycleState.REJECTED,
        CycleState.EXPIRED,
        CycleState.ERROR_LOCKED,
    },
    CycleState.ORDER_PENDING: {
        CycleState.POSITION_ACTIVE,
        CycleState.APPROVED,
        CycleState.CANCELLED,
        CycleState.EXPIRED,
        CycleState.ERROR_LOCKED,
    },
    CycleState.POSITION_ACTIVE: {CycleState.CLOSING, CycleState.CLOSED, CycleState.ERROR_LOCKED},
    CycleState.CLOSING: {CycleState.CLOSED, CycleState.POSITION_ACTIVE, CycleState.ERROR_LOCKED},
    CycleState.ERROR_LOCKED: {CycleState.ORDER_PENDING, CycleState.POSITION_ACTIVE, CycleState.CLOSED, CycleState.CANCELLED},
}


class SingleActiveTradeCycleManager:
    """Enforces at most ONE active trade cycle per broker account at all times."""

    async def get_active_cycle(self, db: AsyncSession, broker_account_id: str) -> TradeCycle | None:
        res = await db.execute(
            select(TradeCycle).where(
                TradeCycle.broker_account_id == broker_account_id,
                TradeCycle.is_active_lock.is_(True),
            )
        )
        return res.scalar_one_or_none()

    async def acquire_lock(
        self,
        db: AsyncSession,
        *,
        broker_account: BrokerAccount,
        setup_id: str,
        symbol: str,
        direction: str,
        locked_params: dict[str, Any] | None = None,
        strategy_id: str | None = None,
        risk_mode_locked: str = "PROTECTED",
    ) -> TradeCycle | None:
        """Atomically acquire the persistent Single Active Trade Cycle Lock.

        Returns None if a cycle is already active (or on DB partial unique index conflict).
        """
        existing = await self.get_active_cycle(db, broker_account.id)
        if existing is not None:
            return None

        cycle = TradeCycle(
            broker_account_id=broker_account.id,
            setup_id=setup_id,
            trading_mode_locked=broker_account.active_mode,
            symbol=symbol,
            direction=direction,
            state=CycleState.CANDIDATE_DETECTED.value,
            is_active_lock=True,
            locked_at=datetime.now(UTC),
            lock_reason="CANDIDATE_SETUP_LOCKED",
            broker_verified_closed=False,
            locked_params_json=locked_params or {},
            strategy_id=strategy_id,
            risk_mode_locked=risk_mode_locked,
        )
        try:
            async with db.begin_nested():
                db.add(cycle)
                await db.flush()
        except IntegrityError:
            # Partial unique index `uq_trade_cycles_active_account` prevented concurrent double-lock!
            return None

        await record_audit(
            db,
            event_type="TRADE_CYCLE_LOCK_ACQUIRED",
            resource_type="trade_cycle",
            actor_type="SYSTEM",
            user_id=broker_account.user_id,
            broker_account_id=broker_account.id,
            resource_id=cycle.id,
            details={"setup_id": setup_id, "mode": cycle.trading_mode_locked},
        )
        return cycle

    async def transition(
        self,
        db: AsyncSession,
        cycle: TradeCycle,
        next_state: CycleState,
        *,
        reason: str | None = None,
        broker_verified_closed: bool = False,
        error_message: str | None = None,
    ) -> TradeCycle:
        current = CycleState(cycle.state)
        if next_state != current and next_state not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ValueError(f"Illegal TradeCycle transition: {current.value} -> {next_state.value}")

        # Safety invariant: Cannot release lock from ORDER_PENDING / POSITION_ACTIVE / CLOSING / ERROR_LOCKED
        # without explicit MT5 broker verification!
        needs_mt5_verification = current in {
            CycleState.ORDER_PENDING,
            CycleState.POSITION_ACTIVE,
            CycleState.CLOSING,
            CycleState.ERROR_LOCKED,
        }
        if next_state in TERMINAL_STATES and needs_mt5_verification and not broker_verified_closed:
            raise ValueError(
                f"Cannot transition {current.value} -> {next_state.value} without MT5 broker verification"
            )

        cycle.state = next_state.value
        if reason:
            cycle.lock_reason = reason
        if error_message is not None:
            cycle.error_message = error_message

        if next_state == CycleState.ERROR_LOCKED:
            now_err = datetime.now(UTC)
            cycle.is_active_lock = True
            cycle.broker_verified_closed = False
            params = dict(cycle.locked_params_json or {})
            params["error_locked_at"] = now_err.isoformat()
            cycle.locked_params_json = params
            cycle.updated_at = now_err
        elif next_state in TERMINAL_STATES:
            cycle.is_active_lock = False
            cycle.broker_verified_closed = broker_verified_closed or not needs_mt5_verification
            cycle.released_at = datetime.now(UTC)
            # Apply queued trading mode & risk mode changes ONLY now that the cycle is verifiably finished
            acct = await db.get(BrokerAccount, cycle.broker_account_id)
            if acct and acct.pending_next_mode:
                acct.active_mode = acct.pending_next_mode
                acct.pending_next_mode = None
            rs_res = await db.execute(
                select(RiskSetting).where(RiskSetting.broker_account_id == cycle.broker_account_id)
            )
            rs = rs_res.scalar_one_or_none()
            if rs is not None and rs.pending_risk_mode:
                prev_rm = rs.risk_mode
                rs.risk_mode = rs.pending_risk_mode
                rs.pending_risk_mode = None
                rs.mode_updated_at = datetime.now(UTC)
                await record_audit(
                    db,
                    event_type="RISK_MODE_CHANGED",
                    resource_type="risk_settings",
                    actor_type="SYSTEM",
                    broker_account_id=cycle.broker_account_id,
                    resource_id=rs.id,
                    severity="WARNING" if rs.risk_mode in ("AGGRESSIVE", "OFF") else "INFO",
                    details={
                        "previous_mode": prev_rm,
                        "new_mode": rs.risk_mode,
                        "applied_at_cycle_boundary": cycle.id,
                    },
                )

        await record_audit(
            db,
            event_type="TRADE_CYCLE_STATE_CHANGED",
            resource_type="trade_cycle",
            actor_type="SYSTEM",
            broker_account_id=cycle.broker_account_id,
            resource_id=cycle.id,
            severity="CRITICAL" if next_state == CycleState.ERROR_LOCKED else "INFO",
            details={
                "from": current.value,
                "to": next_state.value,
                "is_active_lock": cycle.is_active_lock,
                "broker_verified_closed": cycle.broker_verified_closed,
                "reason": reason,
            },
        )
        await db.flush()
        return cycle

    async def create_idempotent_pending_limit_command(
        self,
        db: AsyncSession,
        *,
        cycle: TradeCycle,
        order_type: str,
        volume: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        expiry_minutes: int,
        deviation_points: int = 20,
        idempotency_suffix: str | None = None,
        authorized_by_actor: str = "SYSTEM",
    ) -> TradeCommand:
        """Create at most ONE pending limit command (BUY_LIMIT or SELL_LIMIT) per trade cycle (or per verified replacement)."""
        if order_type not in ("BUY_LIMIT", "SELL_LIMIT"):
            raise ValueError(f"Market orders are permanently disabled. Forbidden order_type: {order_type}")

        prefix = "place_limit_usr" if authorized_by_actor.upper() == "USER" else "place_limit"
        idem_key = (
            f"{prefix}:{cycle.id}:{cycle.setup_id}:{idempotency_suffix}"
            if idempotency_suffix
            else f"{prefix}:{cycle.id}:{cycle.setup_id}"
        )
        existing_res = await db.execute(
            select(TradeCommand).where(TradeCommand.idempotency_key == idem_key)
        )
        existing = existing_res.scalar_one_or_none()
        if existing is not None:
            return existing

        cmd_id = f"cmd_{uuid.uuid4().hex[:16]}"
        cmd = TradeCommand(
            command_id=cmd_id,
            idempotency_key=idem_key,
            trade_cycle_id=cycle.id,
            broker_account_id=cycle.broker_account_id,
            setup_id=cycle.setup_id,
            action="PLACE_PENDING_LIMIT",
            symbol=cycle.symbol,
            order_type=order_type,
            volume=volume,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            deviation_points=deviation_points,
            comment=f"DBS:{cycle.setup_id[:16]}",
            expires_at=datetime.now(UTC) + timedelta(minutes=expiry_minutes),
            status="CREATED",
        )
        db.add(cmd)
        cycle.active_command_id = cmd_id
        await db.flush()
        return cmd

    async def create_idempotent_market_command(
        self,
        db: AsyncSession,
        *,
        cycle: TradeCycle,
        order_type: str,
        volume: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        deviation_points: int = 25,
        expiry_minutes: int = 2,
        idempotency_suffix: str | None = None,
        authorized_by_actor: str = "SYSTEM",
    ) -> TradeCommand:
        """Create an idempotent opt-in market execution command (BUY_NOW / SELL_NOW) for FULL AI / DUAL AI MODE."""
        if order_type not in ("BUY_NOW", "SELL_NOW"):
            raise ValueError(f"Market command requires BUY_NOW or SELL_NOW, got: {order_type}")

        prefix = "place_market_usr" if authorized_by_actor.upper() == "USER" else "place_market"
        idem_key = (
            f"{prefix}:{cycle.id}:{cycle.setup_id}:{idempotency_suffix}"
            if idempotency_suffix
            else f"{prefix}:{cycle.id}:{cycle.setup_id}"
        )
        existing_res = await db.execute(
            select(TradeCommand).where(TradeCommand.idempotency_key == idem_key)
        )
        existing = existing_res.scalar_one_or_none()
        if existing is not None:
            return existing

        cmd_id = f"cmd_{uuid.uuid4().hex[:16]}"
        cmd = TradeCommand(
            command_id=cmd_id,
            idempotency_key=idem_key,
            trade_cycle_id=cycle.id,
            broker_account_id=cycle.broker_account_id,
            setup_id=cycle.setup_id,
            action="PLACE_MARKET_ORDER",
            symbol=cycle.symbol,
            order_type=order_type,
            volume=volume,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            deviation_points=deviation_points,
            comment=f"DBS:MKT:{cycle.setup_id[:12]}",
            expires_at=datetime.now(UTC) + timedelta(minutes=expiry_minutes),
            status="CREATED",
        )
        db.add(cmd)
        cycle.active_command_id = cmd_id
        await db.flush()
        return cmd

    async def create_idempotent_modify_pending_command(
        self,
        db: AsyncSession,
        *,
        cycle: TradeCycle,
        order_type: str,
        volume: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        modification_seq: int,
        expiry_minutes: int = 60,
    ) -> TradeCommand:
        """Create an idempotent MODIFY_PENDING command for an untouched pending order."""
        idem_key = f"modify_pending:{cycle.id}:seq_{modification_seq}"
        existing_res = await db.execute(
            select(TradeCommand).where(TradeCommand.idempotency_key == idem_key)
        )
        existing = existing_res.scalar_one_or_none()
        if existing is not None:
            return existing

        cmd_id = f"cmd_{uuid.uuid4().hex[:16]}"
        cmd = TradeCommand(
            command_id=cmd_id,
            idempotency_key=idem_key,
            trade_cycle_id=cycle.id,
            broker_account_id=cycle.broker_account_id,
            setup_id=cycle.setup_id,
            action="MODIFY_PENDING",
            symbol=cycle.symbol,
            order_type=order_type,
            volume=volume,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            comment=f"DBS:MOD:{modification_seq}",
            expires_at=datetime.now(UTC) + timedelta(minutes=expiry_minutes),
            status="CREATED",
        )
        db.add(cmd)
        cycle.active_command_id = cmd_id
        await db.flush()
        return cmd

    async def create_idempotent_cancel_pending_command(
        self,
        db: AsyncSession,
        *,
        cycle: TradeCycle,
        reason_tag: str = "AI_INVALIDATED",
    ) -> TradeCommand:
        """Create an idempotent CANCEL_PENDING command for an active pending order."""
        idem_key = f"cancel_pending:{cycle.id}:{reason_tag}:{uuid.uuid4().hex[:8]}"
        cmd_id = f"cmd_{uuid.uuid4().hex[:16]}"
        cmd = TradeCommand(
            command_id=cmd_id,
            idempotency_key=idem_key,
            trade_cycle_id=cycle.id,
            broker_account_id=cycle.broker_account_id,
            setup_id=cycle.setup_id,
            action="CANCEL_PENDING",
            symbol=cycle.symbol,
            comment=f"DBS:CXL:{reason_tag[:12]}",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
            status="CREATED",
        )
        db.add(cmd)
        cycle.active_command_id = cmd_id
        await db.flush()
        return cmd

    async def fail_closed_error_lock(
        self,
        db: AsyncSession,
        *,
        broker_account: BrokerAccount,
        reason: str,
        cycle: TradeCycle | None = None,
    ) -> TradeCycle:
        """Fail-closed: keep or create an ERROR_LOCKED cycle when broker state is uncertain."""
        target = cycle or await self.get_active_cycle(db, broker_account.id)
        if target is None:
            now_err = datetime.now(UTC)
            new_cycle = TradeCycle(
                broker_account_id=broker_account.id,
                setup_id=f"err_{uuid.uuid4().hex[:16]}",
                trading_mode_locked=broker_account.active_mode,
                symbol=broker_account.active_symbol,
                direction=None,
                state=CycleState.ERROR_LOCKED.value,
                is_active_lock=True,
                locked_at=now_err,
                lock_reason=reason,
                error_message=reason,
                broker_verified_closed=False,
                locked_params_json={"error_locked_at": now_err.isoformat()},
            )
            try:
                async with db.begin_nested():
                    db.add(new_cycle)
                    await db.flush()
                target = new_cycle
            except IntegrityError:
                # Concurrent active cycle won the partial unique index -> transition it fail-closed (TRD-006)
                target = await self.get_active_cycle(db, broker_account.id)
                if target is None:
                    raise
                await self.transition(
                    db,
                    target,
                    CycleState.ERROR_LOCKED,
                    reason=reason,
                    error_message=reason,
                )
        else:
            await self.transition(
                db,
                target,
                CycleState.ERROR_LOCKED,
                reason=reason,
                error_message=reason,
            )

        await create_notification(
            db,
            user_id=broker_account.user_id,
            broker_account_id=broker_account.id,
            category="RECONCILIATION_MISMATCH",
            severity="CRITICAL",
            title="DBS TRADE Fail-Closed: ERROR_LOCKED",
            message=f"Siklus dikunci (fail-closed) karena status broker tidak pasti: {reason}",
            metadata={"cycle_id": target.id},
        )
        return target


trade_cycle_manager = SingleActiveTradeCycleManager()
