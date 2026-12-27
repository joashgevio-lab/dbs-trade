"""Rate limiting, anti-replay nonce store, and single-use WS ticket store.

Uses Redis when available in staging/production, with safe persistent DB fallback
for EA nonces and in-memory fallback for local development/tests (DBS-SEC-003, 014, 019).
"""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings


def _get_redis_client() -> Any | None:
    """Return a sync Redis client if configured and reachable (skipped in test mode)."""
    settings = get_settings()
    if settings.env == "test" or not settings.redis_url:
        return None
    try:
        import redis

        client = redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5)
        client.ping()
        return client
    except Exception:
        return None


class InMemoryRateLimiter:
    """Sliding-window rate limiter with Redis primary backend and in-memory fallback."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._redis_checked = False
        self._redis: Any | None = None

    def _redis_client(self) -> Any | None:
        if not self._redis_checked:
            self._redis = _get_redis_client()
            self._redis_checked = True
        return self._redis

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """Check and record one hit against the rate limit window."""
        r = self._redis_client()
        if r is not None:
            try:
                rkey = f"dbs:rl:{key}"
                pipe = r.pipeline()
                pipe.incr(rkey)
                pipe.expire(rkey, window_seconds, nx=True)
                count, _ = pipe.execute()
                if int(count) > limit:
                    return False, 0
                return True, max(0, limit - int(count))
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False, 0
            bucket.append(now)
            return True, limit - len(bucket)

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


class NonceReplayGuard:
    """Tracks EA nonces for replay protection via Redis or persistent DB table."""

    def __init__(self, ttl_seconds: int = 120) -> None:
        self._ttl_seconds = ttl_seconds
        self._seen: dict[str, float] = {}
        self._lock = Lock()
        self._redis_checked = False
        self._redis: Any | None = None

    def _redis_client(self) -> Any | None:
        if not self._redis_checked:
            self._redis = _get_redis_client()
            self._redis_checked = True
        return self._redis

    def check_and_record(self, client_id: str, nonce: str) -> bool:
        """Synchronous check-and-record (Redis or in-memory fallback)."""
        r = self._redis_client()
        if r is not None:
            try:
                rkey = f"dbs:ea:nonce:{client_id}:{nonce}"
                return bool(r.set(rkey, "1", nx=True, ex=self._ttl_seconds))
            except Exception:
                pass

        now = time.monotonic()
        composite = f"{client_id}:{nonce}"
        with self._lock:
            expired = [k for k, exp in self._seen.items() if exp <= now]
            for k in expired:
                del self._seen[k]
            if composite in self._seen:
                return False
            self._seen[composite] = now + self._ttl_seconds
            return True

    async def check_and_record_persistent(
        self,
        db: AsyncSession,
        *,
        client_id: str,
        nonce: str,
    ) -> bool:
        """Persistently check and record EA nonce using Redis or DB unique constraint."""
        r = self._redis_client()
        if r is not None:
            try:
                rkey = f"dbs:ea:nonce:{client_id}:{nonce}"
                return bool(r.set(rkey, "1", nx=True, ex=self._ttl_seconds))
            except Exception:
                pass

        from app.models.entities import EANonce

        now = datetime.now(UTC)
        # Periodically purge expired nonces for this client_id
        await db.execute(
            delete(EANonce).where(
                EANonce.client_id == client_id,
                EANonce.expires_at <= now,
            )
        )
        rec = EANonce(
            client_id=client_id,
            nonce=nonce,
            expires_at=now + timedelta(seconds=self._ttl_seconds),
        )
        try:
            async with db.begin_nested():
                db.add(rec)
                await db.flush()
            return True
        except IntegrityError:
            return False

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


class WsTicketStore:
    """Short-lived single-use WebSocket authentication ticket store (DBS-SEC-014)."""

    def __init__(self, ttl_seconds: int = 30) -> None:
        self._ttl_seconds = ttl_seconds
        self._tickets: dict[str, tuple[str, str, float]] = {}
        self._lock = Lock()
        self._redis_checked = False
        self._redis: Any | None = None

    def _redis_client(self) -> Any | None:
        if not self._redis_checked:
            self._redis = _get_redis_client()
            self._redis_checked = True
        return self._redis

    def issue(self, *, user_id: str, session_id: str) -> str:
        """Issue a cryptographically random single-use ticket bound to user_id and session_id."""
        ticket = f"wst_{secrets.token_urlsafe(32)}"
        r = self._redis_client()
        if r is not None:
            try:
                r.set(f"dbs:wst:{ticket}", f"{user_id}|{session_id}", ex=self._ttl_seconds)
                return ticket
            except Exception:
                pass

        now = time.monotonic()
        with self._lock:
            expired = [k for k, (_, _, exp) in self._tickets.items() if exp <= now]
            for k in expired:
                del self._tickets[k]
            self._tickets[ticket] = (user_id, session_id, now + self._ttl_seconds)
        return ticket

    def consume(self, ticket: str) -> tuple[str, str] | None:
        """Consume a ticket once; returns (user_id, session_id) or None if invalid/expired."""
        if not ticket:
            return None
        r = self._redis_client()
        if r is not None:
            try:
                rkey = f"dbs:wst:{ticket}"
                val = r.getdel(rkey)
                if not val or "|" not in val:
                    return None
                uid, sid = val.split("|", 1)
                return uid, sid
            except Exception:
                pass

        now = time.monotonic()
        with self._lock:
            item = self._tickets.pop(ticket, None)
            if item is None:
                return None
            uid, sid, exp = item
            if exp <= now:
                return None
            return uid, sid

    def clear(self) -> None:
        with self._lock:
            self._tickets.clear()


rate_limiter = InMemoryRateLimiter()
nonce_guard = NonceReplayGuard(ttl_seconds=120)
ws_ticket_store = WsTicketStore(ttl_seconds=30)
