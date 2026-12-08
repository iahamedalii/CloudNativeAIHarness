"""Sliding window rate limiter."""

from collections import deque


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float):
        if max_requests <= 0 or window_seconds <= 0:
            raise ValueError("max_requests and window_seconds must be positive")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._timestamps: deque[float] = deque()

    def allow(self, now: float) -> bool:
        """Return True if a request at timestamp `now` is permitted."""
        cutoff = now - self.window_seconds
        while self._timestamps and self._timestamps[0] < cutoff:
            self._timestamps.popleft()

        # BUG: off-by-one (uses <= instead of <) and doesn't evict exact cutoff boundary
        if len(self._timestamps) <= self.max_requests:
            self._timestamps.append(now)
            return True
        return False
