"""Rate limiting and anti-replay nonce store (Redis with safe in-memory fallback)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock


class InMemoryRateLimiter:
    """Sliding-window rate limiter used in local/test mode or when Redis is unavailable."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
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

    def __init__(self, ttl_seconds: int = 120) -> None:
        self._ttl_seconds = ttl_seconds
        self._seen: dict[str, float] = {}
        self._lock = Lock()

    def check_and_record(self, client_id: str, nonce: str) -> bool:
        """Return True if nonce is fresh and recorded; False if replayed."""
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

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


rate_limiter = InMemoryRateLimiter()
nonce_guard = NonceReplayGuard(ttl_seconds=120)
