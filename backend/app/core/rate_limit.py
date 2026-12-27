"""Rate limiting, anti-replay nonce guard, and single-use WebSocket tickets.

Uses Redis when reachable (multi-worker & restart safe), with bounded in-memory fallback
for local development and automated test suites.
"""

from __future__ import annotations

import logging
import secrets
import time
from collections import defaultdict, deque
from threading import Lock

from app.core.config import get_settings

_log = logging.getLogger("dbs_trade.rate_limit")


def _get_sync_redis_client():
    """Return a short-timeout Redis client if configured in non-test environments, else None."""
    settings = get_settings()
    if settings.env == "test" or not settings.redis_url:
        return None
    try:
        import redis

        client = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
            decode_responses=True,
        )
        client.ping()
        return client
    except Exception:
        return None


class InMemoryRateLimiter:
    """Sliding-window rate limiter with optional Redis backing."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        rclient = _get_sync_redis_client()
        if rclient is not None:
            try:
                rkey = f"dbs:rl:{key}"
                count = int(rclient.incr(rkey))
                if count == 1:
                    rclient.expire(rkey, window_seconds)
                if count > limit:
                    return False, 0
                return True, max(0, limit - count)
            except Exception as exc:
                _log.debug("Redis rate_limit fallback: %s", exc)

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
    """Tracks EA nonces for replay protection within the allowed timestamp window."""

    def __init__(self, ttl_seconds: int = 120, max_entries: int = 50_000) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._seen: dict[str, float] = {}
        self._lock = Lock()

    def check_and_record(self, client_id: str, nonce: str) -> bool:
        """Return True if nonce is fresh and recorded; False if replayed."""
        composite = f"{client_id}:{nonce}"
        rclient = _get_sync_redis_client()
        if rclient is not None:
            try:
                was_set = rclient.set(f"dbs:nonce:{composite}", "1", nx=True, ex=self._ttl_seconds)
                return bool(was_set)
            except Exception as exc:
                _log.debug("Redis rate_limit fallback: %s", exc)

        now = time.monotonic()
        with self._lock:
            expired = [k for k, exp in self._seen.items() if exp <= now]
            for k in expired:
                del self._seen[k]
            if composite in self._seen:
                return False
            if len(self._seen) >= self._max_entries:
                # Bound memory strictly
                oldest_key = next(iter(self._seen))
                del self._seen[oldest_key]
            self._seen[composite] = now + self._ttl_seconds
            return True

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


class WSTicketStore:
    """Short-lived single-use tickets for WebSocket auth (prevents JWT leakage in URL query strings)."""

    def __init__(self, ttl_seconds: int = 30) -> None:
        self._ttl_seconds = ttl_seconds
        self._tickets: dict[str, tuple[str, str, float]] = {}
        self._lock = Lock()

    def issue(self, *, user_id: str, session_id: str) -> str:
        ticket = f"wst_{secrets.token_urlsafe(32)}"
        rclient = _get_sync_redis_client()
        if rclient is not None:
            try:
                rclient.set(f"dbs:wst:{ticket}", f"{user_id}:{session_id}", ex=self._ttl_seconds)
                return ticket
            except Exception as exc:
                _log.debug("Redis rate_limit fallback: %s", exc)

        now = time.monotonic()
        with self._lock:
            expired = [k for k, (_, _, exp) in self._tickets.items() if exp <= now]
            for k in expired:
                del self._tickets[k]
            self._tickets[ticket] = (user_id, session_id, now + self._ttl_seconds)
        return ticket

    def consume(self, ticket: str) -> tuple[str, str] | None:
        if not ticket:
            return None
        rclient = _get_sync_redis_client()
        if rclient is not None:
            try:
                rkey = f"dbs:wst:{ticket}"
                val = rclient.getdel(rkey)
                if val and ":" in val:
                    uid, sid = val.split(":", 1)
                    return uid, sid
                return None
            except Exception as exc:
                _log.debug("Redis rate_limit fallback: %s", exc)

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
ws_ticket_store = WSTicketStore(ttl_seconds=30)
