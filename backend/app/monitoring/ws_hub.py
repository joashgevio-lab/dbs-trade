"""Real-time WebSocket event hub with per-user caps, session tracking, and send timeouts (SEC-013)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket

WS_EVENT_TYPES = {
    "account_update",
    "market_update",
    "ea_heartbeat",
    "mt5_connection",
    "ai_status",
    "ai_usage",
    "setup_detected",
    "setup_rejected",
    "trade_cycle_update",
    "pending_order_update",
    "position_update",
    "deal_update",
    "risk_alert",
    "notification",
    "system_health",
}


class WebSocketHub:
    def __init__(self, max_connections_per_user: int = 10, send_timeout_seconds: float = 5.0) -> None:
        self._connections: dict[str, dict[WebSocket, str | None]] = defaultdict(dict)
        self._max_per_user = max_connections_per_user
        self._send_timeout = send_timeout_seconds

    async def connect(
        self,
        user_id: str,
        websocket: WebSocket,
        *,
        session_id: str | None = None,
    ) -> bool:
        """Accept connection if user is below cap; returns False (and closes 4429) if cap exceeded."""
        existing = self._connections.get(user_id)
        if existing is not None and len(existing) >= self._max_per_user:
            await websocket.close(code=4429)
            return False
        await websocket.accept()
        self._connections[user_id][websocket] = session_id
        return True

    def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        sockets = self._connections.get(user_id)
        if sockets and websocket in sockets:
            del sockets[websocket]
            if not sockets:
                del self._connections[user_id]

    async def disconnect_session(self, user_id: str, session_id: str) -> int:
        """Force-close all active WebSockets tied to a revoked session."""
        return await self.disconnect_sessions(user_id, {session_id})

    async def disconnect_sessions(self, user_id: str, session_ids: set[str] | list[str]) -> int:
        if not session_ids:
            return 0
        target_set = set(session_ids)
        sockets = list(self._connections.get(user_id, {}).items())
        closed = 0
        for ws, sid in sockets:
            if sid in target_set:
                self.disconnect(user_id, ws)
                with suppress(Exception):
                    await ws.close(code=4401)
                closed += 1
        return closed

    async def broadcast_to_user(
        self,
        user_id: str,
        event: str,
        payload: dict[str, Any],
        account_id: str | None = None,
    ) -> None:
        sockets = list(self._connections.get(user_id, {}).keys())
        if not sockets:
            return
        envelope = {
            "event": event,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "account_id": account_id,
            "payload": payload,
        }
        stale: list[WebSocket] = []
        for ws in sockets:
            try:
                await asyncio.wait_for(ws.send_json(envelope), timeout=self._send_timeout)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(user_id, ws)

    @property
    def active_connections_count(self) -> int:
        return sum(len(v) for v in self._connections.values())


ws_hub = WebSocketHub()
