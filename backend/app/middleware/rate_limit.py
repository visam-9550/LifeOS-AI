"""In-memory sliding-window rate limiter.

Limits are per process. For multi-instance deployments swap `RateLimiter` for a Redis-backed
implementation with the same `check()` signature.
"""
import time
from collections import defaultdict, deque

from app.core.errors import RateLimitError


class RateLimiter:
    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] >= window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            retry_after = max(1, int(window_seconds - (now - hits[0])))
            raise RateLimitError(headers={"Retry-After": str(retry_after)})
        hits.append(now)
        if len(self._hits) > 10_000:  # opportunistic cleanup of idle keys
            for stale in [k for k, v in self._hits.items() if not v or now - v[-1] >= window_seconds]:
                self._hits.pop(stale, None)
