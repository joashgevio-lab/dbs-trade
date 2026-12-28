"""MT5 Broker State Reconciliation Engine (Fail-Closed)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import create_notification, record_audit
from app.models.entities import BrokerAccount, MT5Connection, PendingOrder, Position, TradeCommand
from app.trade_cycle.manager import CycleState, trade_cycle_manager


async def reconcile_mt5_snapshot(
    db: AsyncSession,
    *,
    account: BrokerAccount,
    connection: MT5Connection,
    terminal_connected: bool,
    mt5_pending_orders: list[dict[str, Any]],
    mt5_open_positions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Reconcile actual MT5 pending orders and open positions with PostgreSQL TradeCycle state.

    Fail-closed rules:
    - If terminal_connected is False -> state is UNKNOWN -> ERROR_LOCKED if active cycle exists.
    - Never release an active cycle lock unless MT5 confirms 0 pending orders AND 0 open positions.
    - If MT5 has an unmanaged pending order or open position while DB is IDLE -> create ERROR_LOCKED!
    """
    now = datetime.now(UTC)
    active_cycle = await trade_cycle_manager.get_active_cycle(db, account.id)

    if not terminal_connected:
        connection.reconciliation_status = "UNKNOWN"
        connection.connection_status = "DEGRADED"
        if active_cycle is not None and active_cycle.state != CycleState.ERROR_LOCKED.value:
            await trade_cycle_manager.fail_closed_error_lock(
                db,
                broker_account=account,
                reason="MT5_TERMINAL_DISCONNECTED_DURING_RECONCILIATION",
                cycle=active_cycle,
            )
        await db.commit()
        return {
            "reconciliation_status": "UNKNOWN",
            "action_taken": "FAIL_CLOSED_LOCK_PRESERVED",
            "cycle_state": active_cycle.state if active_cycle else "IDLE",
        }

    # Safety check: broker has >1 order/position simultaneously -> anomaly -> ERROR_LOCKED
    total_mt5_items = len(mt5_pending_orders) + len(mt5_open_positions)
    if total_mt5_items > 1:
        connection.reconciliation_status = "MISMATCH"
        connection.last_reconciliation_at = now
        locked = await trade_cycle_manager.fail_closed_error_lock(
            db,
            broker_account=account,
            reason=f"MULTIPLE_MT5_ORDERS_OR_POSITIONS_DETECTED (pending={len(mt5_pending_orders)}, open={len(mt5_open_positions)})",
            cycle=active_cycle,
        )
        await db.commit()
        return {
            "reconciliation_status": "MISMATCH",
            "action_taken": "ERROR_LOCKED_MULTIPLE_EXPOSURE",
            "cycle_state": locked.state,
        }

    # Case A: DB has NO active cycle
    if active_cycle is None:
        if total_mt5_items == 0:
            connection.reconciliation_status = "OK"
            connection.last_reconciliation_at = now
            await db.commit()
            return {"reconciliation_status": "OK", "action_taken": "CLEAN_IDLE", "cycle_state": "IDLE"}
        # Unmanaged order/position on MT5 -> Fail-closed ERROR_LOCKED!
        connection.reconciliation_status = "MISMATCH"
        connection.last_reconciliation_at = now
        locked = await trade_cycle_manager.fail_closed_error_lock(
            db,
            broker_account=account,
            reason="UNMANAGED_MT5_ORDER_OR_POSITION_FOUND_WHILE_DB_IDLE",
            cycle=None,
        )
        await db.commit()
        return {
            "reconciliation_status": "MISMATCH",
            "action_taken": "ERROR_LOCKED_UNMANAGED_BROKER_STATE",
            "cycle_state": locked.state,
        }

    # Case B: DB HAS an active cycle
    cur_state = CycleState(active_cycle.state)

    if len(mt5_open_positions) == 1:
        pos_data = mt5_open_positions[0]
        ticket = int(pos_data["ticket"])
        active_cycle.broker_position_ticket = ticket
        if cur_state != CycleState.POSITION_ACTIVE and cur_state != CycleState.CLOSING:
            if cur_state in (CycleState.ORDER_PENDING, CycleState.ERROR_LOCKED):
                await trade_cycle_manager.transition(
                    db, active_cycle, CycleState.POSITION_ACTIVE, reason="RECONCILED_OPEN_POSITION"
                )
            else:
                active_cycle.state = CycleState.POSITION_ACTIVE.value
                active_cycle.is_active_lock = True
        # Ensure Position row is synced
        pos_res = await db.execute(
            select(Position).where(
                Position.broker_account_id == account.id,
                Position.broker_position_ticket == ticket,
            )
        )
        pos_row = pos_res.scalar_one_or_none()
        if pos_row is None:
            db.add(
                Position(
                    trade_cycle_id=active_cycle.id,
                    broker_account_id=account.id,
                    broker_position_ticket=ticket,
                    symbol=str(pos_data.get("symbol", active_cycle.symbol)),
                    direction=str(pos_data.get("direction", active_cycle.direction or "BUY")),
                    volume_initial=float(pos_data.get("volume", 0.0)),
                    volume_current=float(pos_data.get("volume", 0.0)),
                    price_open=float(pos_data.get("price_open", 0.0)),
                    sl=float(pos_data.get("sl", 0.0)),
                    tp=float(pos_data.get("tp", 0.0)),
                    floating_profit=float(pos_data.get("floating_profit", 0.0)),
                    status="OPEN",
                )
            )
        else:
            pos_row.volume_current = float(pos_data.get("volume", pos_row.volume_current))
            pos_row.floating_profit = float(pos_data.get("floating_profit", pos_row.floating_profit))
            pos_row.status = "OPEN"

        connection.reconciliation_status = "OK"
        connection.last_reconciliation_at = now
        await db.commit()
        return {
            "reconciliation_status": "OK",
            "action_taken": "RECONCILED_POSITION_ACTIVE",
            "cycle_state": active_cycle.state,
        }

    if len(mt5_pending_orders) == 1:
        ord_data = mt5_pending_orders[0]
        ticket = int(ord_data["ticket"])
        active_cycle.broker_order_ticket = ticket
        if cur_state in (CycleState.APPROVED, CycleState.ERROR_LOCKED):
            await trade_cycle_manager.transition(
                db, active_cycle, CycleState.ORDER_PENDING, reason="RECONCILED_PENDING_ORDER"
            )
        connection.reconciliation_status = "OK"
        connection.last_reconciliation_at = now
        await db.commit()
        return {
            "reconciliation_status": "OK",
            "action_taken": "RECONCILED_ORDER_PENDING",
            "cycle_state": active_cycle.state,
        }

    # total_mt5_items == 0 while DB has active cycle
    if cur_state in (CycleState.ORDER_PENDING, CycleState.POSITION_ACTIVE, CycleState.CLOSING):
        # Close any stale open Position/PendingOrder rows in DB
        open_pos = await db.execute(
            select(Position).where(
                Position.trade_cycle_id == active_cycle.id,
                Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
            )
        )
        for p in open_pos.scalars().all():
            p.status = "CLOSED"
            p.closed_at_utc = now
            p.close_reason = p.close_reason or "RECONCILED_MT5_CLOSED"

        open_pend = await db.execute(
            select(PendingOrder).where(
                PendingOrder.trade_cycle_id == active_cycle.id,
                PendingOrder.status == "PLACED",
            )
        )
        for o in open_pend.scalars().all():
            o.status = "CANCELLED"

        final_state = CycleState.CANCELLED if cur_state == CycleState.ORDER_PENDING else CycleState.CLOSED
        await trade_cycle_manager.transition(
            db,
            active_cycle,
            final_state,
            reason="MT5_RECONCILIATION_VERIFIED_ZERO_EXPOSURE",
            broker_verified_closed=True,
        )
        connection.reconciliation_status = "OK"
        connection.last_reconciliation_at = now
        await create_notification(
            db,
            user_id=account.user_id,
            broker_account_id=account.id,
            category="CYCLE_CLOSED_VERIFIED",
            severity="INFO",
            title="Siklus Trading Selesai & Terverifikasi MT5",
            message=f"Siklus {active_cycle.setup_id} ditutup ({final_state.value}) dan lock dilepas kembali ke IDLE.",
        )
        await db.commit()
        return {
            "reconciliation_status": "OK",
            "action_taken": f"VERIFIED_RELEASED_TO_IDLE ({final_state.value})",
            "cycle_state": "IDLE",
        }

    if cur_state == CycleState.ERROR_LOCKED:
        # MT5 confirmed 0 pending & 0 open positions -> reconcile stale DB exposure rows while keeping ERROR_LOCKED
        stale_pos = await db.execute(
            select(Position).where(
                Position.broker_account_id == account.id,
                Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
            )
        )
        for p in stale_pos.scalars().all():
            p.status = "CLOSED"
            p.closed_at_utc = now
            p.close_reason = p.close_reason or "RECONCILED_ZERO_EXPOSURE_WHILE_ERROR_LOCKED"

        stale_pend = await db.execute(
            select(PendingOrder).where(
                PendingOrder.broker_account_id == account.id,
                PendingOrder.status == "PLACED",
            )
        )
        for o in stale_pend.scalars().all():
            o.status = "CANCELLED"

        # Keep ERROR_LOCKED until operator explicitly resolves (fail-closed)
        connection.reconciliation_status = "OK"
        connection.last_reconciliation_at = now
        await record_audit(
            db,
            event_type="RECONCILIATION_CLEAN_WHILE_ERROR_LOCKED",
            resource_type="trade_cycle",
            actor_type="EA",
            broker_account_id=account.id,
            resource_id=active_cycle.id,
            details={"note": "MT5 reports 0 orders/positions; awaiting operator clear of ERROR_LOCKED"},
        )
        await db.commit()
        return {
            "reconciliation_status": "OK",
            "action_taken": "ZERO_EXPOSURE_CONFIRMED_AWAITING_ERROR_LOCK_CLEAR",
            "cycle_state": CycleState.ERROR_LOCKED.value,
        }

    # Active cycle in APPROVED where command already expired/cancelled/rejected and MT5 has 0 exposure -> release lock!
    if cur_state == CycleState.APPROVED:
        should_expire = False
        if active_cycle.active_command_id:
            cmd_res = await db.execute(
                select(TradeCommand).where(TradeCommand.command_id == active_cycle.active_command_id)
            )
            cmd = cmd_res.scalar_one_or_none()
            if cmd is None:
                should_expire = True
            else:
                exp = cmd.expires_at if cmd.expires_at.tzinfo else cmd.expires_at.replace(tzinfo=UTC)
                if cmd.status in ("EXPIRED", "CANCELLED", "REJECTED"):
                    should_expire = True
                elif exp <= now:
                    cmd.status = "EXPIRED"
                    should_expire = True
        else:
            # No command attached for >5 minutes while MT5 confirms zero exposure
            updated = active_cycle.updated_at if active_cycle.updated_at.tzinfo else active_cycle.updated_at.replace(tzinfo=UTC)
            if (now - updated).total_seconds() > 300:
                should_expire = True

        if should_expire:
            await trade_cycle_manager.transition(
                db,
                active_cycle,
                CycleState.EXPIRED,
                reason="RECONCILED_APPROVED_COMMAND_EXPIRED_ZERO_EXPOSURE",
                broker_verified_closed=True,
            )
            connection.reconciliation_status = "OK"
            connection.last_reconciliation_at = now
            await db.commit()
            return {
                "reconciliation_status": "OK",
                "action_taken": "VERIFIED_RELEASED_EXPIRED_APPROVED_TO_IDLE",
                "cycle_state": "IDLE",
            }

    # Active cycle in CANDIDATE_DETECTED / AI_PENDING / APPROVED (in-flight before placement)
    connection.reconciliation_status = "OK"
    connection.last_reconciliation_at = now
    await db.commit()
    return {
        "reconciliation_status": "OK",
        "action_taken": "IN_FLIGHT_CYCLE_PRESERVED",
        "cycle_state": active_cycle.state,
    }
