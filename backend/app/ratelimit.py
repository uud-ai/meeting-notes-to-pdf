from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable

from fastapi import Request

from app.errors import AppError


class SlidingWindowLimiter:
    """Thread-safe in-memory sliding-window rate limiter.

    Counters are per process. For multi-instance deployments put rate limiting
    into the API gateway or a shared store (e.g. Redis).
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> tuple[bool, int]:
        """Registers a hit for ``key``. Returns ``(allowed, retry_after_seconds)``."""
        if limit <= 0:
            return True, 0

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits.get(key)
            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(bucket[0] + window_seconds - now))
                return False, retry_after

            bucket.append(now)
            if len(self._hits) > 4096:
                self._evict(cutoff)
            return True, 0

    def _evict(self, cutoff: float) -> None:
        stale = [key for key, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff]
        for key in stale:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def rate_limit_dependency(bucket: str) -> Callable[[Request], Awaitable[None]]:
    """Builds a FastAPI dependency enforcing the per-IP limit for a route bucket."""

    async def dependency(request: Request) -> None:
        settings = request.app.state.settings
        if bucket == "analyze":
            limit = settings.rate_limit_analyze_per_minute
        elif bucket == "extract":
            limit = settings.rate_limit_extract_per_minute
        else:
            limit = settings.rate_limit_export_per_minute
        if limit <= 0:
            return

        client_host = request.client.host if request.client else "unknown"
        limiter: SlidingWindowLimiter = request.app.state.limiter
        allowed, retry_after = limiter.check(f"{bucket}:{client_host}", limit)
        if not allowed:
            raise AppError(
                429,
                "rate_limited",
                "Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    return dependency
