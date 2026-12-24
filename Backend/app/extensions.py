"""Shared extensions, rate limiters, and error types."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any


class APIError(Exception):
    """Structured API error rendered using the SRS §11.9 common error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter.

    Keyed by an opaque bucket key (not persisted to the research database).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)


login_rate_limiter = SlidingWindowRateLimiter()
submit_rate_limiter = SlidingWindowRateLimiter()
