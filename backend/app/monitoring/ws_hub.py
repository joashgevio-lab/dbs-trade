"""Real-time WebSocket event hub for DBS TRADE Android & Dashboard clients."""

from __future__ import annotations

from collections import defaultdict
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
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[user_id].add(websocket)

    def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        sockets = self._connections.get(user_id)
        if sockets and websocket in sockets:
            sockets.remove(websocket)
            if not sockets:
                del self._connections[user_id]

    async def broadcast_to_user(
        self,
        user_id: str,
        event: str,
        payload: dict[str, Any],
        account_id: str | None = None,
    ) -> None:
        sockets = list(self._connections.get(user_id, set()))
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
                await ws.send_json(envelope)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(user_id, ws)

    @property
    def active_connections_count(self) -> int:
        return sum(len(v) for v in self._connections.values())


ws_hub = WebSocketHub()
