"""Rate limiting, anti-replay nonce guard, single-use WS tickets, and per-account analysis locks.

Uses a single shared pooled Redis client with exponential retry cooldown when reachable
(preventing FD leaks and repeated blocking pings — SEC-003), atomic Lua scripts for
INCR+EXPIRE, and strictly bounded in-memory fallbacks for local dev / test suites.
"""

from __future__ import annotations

import logging
import secrets
import time
from collections import defaultdict, deque
from contextlib import suppress
from threading import Lock
from typing import Any

from app.core.config import get_settings

_log = logging.getLogger("dbs_trade.rate_limit")

_REDIS_LOCK = Lock()
_REDIS_CLIENT: Any = None
_REDIS_URL_CACHED: str = ""
_REDIS_BACKOFF_UNTIL: float = 0.0
_REDIS_RETRY_COOLDOWN_SEC: float = 30.0

# Atomic INCR + EXPIRE Lua script prevents orphaned no-TTL lockout keys (SEC-003 / MED-11)
_ATOMIC_INCR_EXPIRE_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
else
    local ttl = redis.call('TTL', KEYS[1])
    if ttl < 0 then
        redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    end
end
return current
"""


def _get_shared_redis_client() -> Any:
    """Return a singleton pooled Redis client if configured & healthy, else None."""
    global _REDIS_CLIENT, _REDIS_URL_CACHED, _REDIS_BACKOFF_UNTIL

    settings = get_settings()
    if settings.env == "test" or not settings.redis_url:
        return None

    now = time.monotonic()
    with _REDIS_LOCK:
        if _REDIS_CLIENT is not None and _REDIS_URL_CACHED == settings.redis_url:
            return _REDIS_CLIENT
        if now < _REDIS_BACKOFF_UNTIL:
            return None
        try:
            import redis

            if _REDIS_CLIENT is not None:
                with suppress(Exception):
                    _REDIS_CLIENT.close()
                _REDIS_CLIENT = None

            client = redis.Redis.from_url(
                settings.redis_url,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
                max_connections=20,
                health_check_interval=30,
                decode_responses=True,
            )
            client.ping()
            _REDIS_CLIENT = client
            _REDIS_URL_CACHED = settings.redis_url
            _REDIS_BACKOFF_UNTIL = 0.0
            return _REDIS_CLIENT
        except Exception as exc:
            _log.debug("Redis unavailable, using bounded local fallback for %ss: %s", _REDIS_RETRY_COOLDOWN_SEC, exc)
            _REDIS_BACKOFF_UNTIL = now + _REDIS_RETRY_COOLDOWN_SEC
            return None


def _invalidate_redis_client() -> None:
    global _REDIS_CLIENT, _REDIS_BACKOFF_UNTIL
    with _REDIS_LOCK:
        if _REDIS_CLIENT is not None:
            with suppress(Exception):
                _REDIS_CLIENT.close()
            _REDIS_CLIENT = None
        _REDIS_BACKOFF_UNTIL = time.monotonic() + _REDIS_RETRY_COOLDOWN_SEC


def close_redis_client() -> None:
    """Cleanly close shared Redis connection pool on application shutdown."""
    global _REDIS_CLIENT, _REDIS_URL_CACHED, _REDIS_BACKOFF_UNTIL
    with _REDIS_LOCK:
        if _REDIS_CLIENT is not None:
            with suppress(Exception):
                _REDIS_CLIENT.close()
            _REDIS_CLIENT = None
        _REDIS_URL_CACHED = ""
        _REDIS_BACKOFF_UNTIL = 0.0


class InMemoryRateLimiter:
    """Bounded sliding-window rate limiter with optional pooled Redis backing."""

    def __init__(self, max_buckets: int = 50_000) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._max_buckets = max_buckets
        self._lock = Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        rclient = _get_shared_redis_client()
        if rclient is not None:
            try:
                rkey = f"dbs:rl:{key}"
                count = int(rclient.eval(_ATOMIC_INCR_EXPIRE_LUA, 1, rkey, int(window_seconds)))
                if count > limit:
                    return False, 0
                return True, max(0, limit - count)
            except Exception as exc:
                _log.debug("Redis rate_limit fallback: %s", exc)
                _invalidate_redis_client()

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            # Prune expired buckets opportunistically when approaching cap
            if len(self._buckets) >= self._max_buckets:
                stale_keys = [
                    k for k, dq in self._buckets.items() if not dq or dq[-1] < cutoff
                ]
                for k in stale_keys:
                    del self._buckets[k]
                while len(self._buckets) >= self._max_buckets:
                    oldest_k = next(iter(self._buckets))
                    del self._buckets[oldest_k]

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
        rclient = _get_shared_redis_client()
        if rclient is not None:
            try:
                was_set = rclient.set(f"dbs:nonce:{composite}", "1", nx=True, ex=self._ttl_seconds)
                return bool(was_set)
            except Exception as exc:
                _log.debug("Redis nonce fallback: %s", exc)
                _invalidate_redis_client()

        now = time.monotonic()
        with self._lock:
            expired = [k for k, exp in self._seen.items() if exp <= now]
            for k in expired:
                del self._seen[k]
            if composite in self._seen:
                return False
            if len(self._seen) >= self._max_entries:
                oldest_key = next(iter(self._seen))
                del self._seen[oldest_key]
            self._seen[composite] = now + self._ttl_seconds
            return True

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


class WSTicketStore:
    """Short-lived single-use tickets for WebSocket auth (bounded memory + pooled Redis)."""

    def __init__(self, ttl_seconds: int = 30, max_entries: int = 20_000) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._tickets: dict[str, tuple[str, str, float]] = {}
        self._lock = Lock()

    def issue(self, *, user_id: str, session_id: str) -> str:
        ticket = f"wst_{secrets.token_urlsafe(32)}"
        rclient = _get_shared_redis_client()
        if rclient is not None:
            try:
                rclient.set(f"dbs:wst:{ticket}", f"{user_id}:{session_id}", ex=self._ttl_seconds)
                return ticket
            except Exception as exc:
                _log.debug("Redis ws-ticket fallback: %s", exc)
                _invalidate_redis_client()

        now = time.monotonic()
        with self._lock:
            expired = [k for k, (_, _, exp) in self._tickets.items() if exp <= now]
            for k in expired:
                del self._tickets[k]
            while len(self._tickets) >= self._max_entries:
                oldest_k = next(iter(self._tickets))
                del self._tickets[oldest_k]
            self._tickets[ticket] = (user_id, session_id, now + self._ttl_seconds)
        return ticket

    def consume(self, ticket: str) -> tuple[str, str] | None:
        if not ticket:
            return None
        rclient = _get_shared_redis_client()
        if rclient is not None:
            try:
                rkey = f"dbs:wst:{ticket}"
                val = rclient.getdel(rkey)
                if val and ":" in val:
                    uid, sid = val.split(":", 1)
                    return uid, sid
                return None
            except Exception as exc:
                _log.debug("Redis ws-ticket fallback: %s", exc)
                _invalidate_redis_client()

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


class InFlightAnalysisLock:
    """Prevents concurrent duplicate AI/Dual-AI LLM invocations for the same account (AI-009)."""

    def __init__(self, default_ttl_seconds: int = 180) -> None:
        self._default_ttl = default_ttl_seconds
        self._locks: dict[str, tuple[str, float]] = {}
        self._mutex = Lock()

    def acquire(self, account_id: str, ttl_seconds: int | None = None) -> str | None:
        """Return a unique lock token if acquired, else None if an analysis is already in flight."""
        ttl = ttl_seconds or self._default_ttl
        token = secrets.token_hex(12)
        rclient = _get_shared_redis_client()
        if rclient is not None:
            try:
                ok = rclient.set(f"dbs:ai_lock:{account_id}", token, nx=True, ex=ttl)
                return token if ok else None
            except Exception as exc:
                _log.debug("Redis ai_lock fallback: %s", exc)
                _invalidate_redis_client()

        now = time.monotonic()
        with self._mutex:
            expired = [k for k, (_, exp) in self._locks.items() if exp <= now]
            for k in expired:
                del self._locks[k]
            if account_id in self._locks:
                return None
            self._locks[account_id] = (token, now + ttl)
            return token

    def release(self, account_id: str, token: str) -> None:
        if not token:
            return
        rclient = _get_shared_redis_client()
        if rclient is not None:
            try:
                rkey = f"dbs:ai_lock:{account_id}"
                if rclient.get(rkey) == token:
                    rclient.delete(rkey)
                return
            except Exception as exc:
                _log.debug("Redis ai_lock release fallback: %s", exc)
                _invalidate_redis_client()

        with self._mutex:
            existing = self._locks.get(account_id)
            if existing and existing[0] == token:
                del self._locks[account_id]

    def clear(self) -> None:
        with self._mutex:
            self._locks.clear()


rate_limiter = InMemoryRateLimiter()
nonce_guard = NonceReplayGuard(ttl_seconds=120)
ws_ticket_store = WSTicketStore(ttl_seconds=30)
ai_analysis_lock = InFlightAnalysisLock(default_ttl_seconds=180)
