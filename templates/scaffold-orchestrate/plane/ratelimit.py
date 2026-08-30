"""Process-local rate limiter for the 60 req/min/key hard ceiling (discovery doc 03).

Proactively throttles so background sync stays under the limit instead of relying on
429s. Also consumes the X-RateLimit-Remaining / X-RateLimit-Reset headers so the
limiter tracks the server's view, not just our local count.
"""

from __future__ import annotations

import time
import threading


class RateLimiter:
    def __init__(self, per_min=60, sleep=time.sleep, now=time.time):
        self.per_min = max(1, int(per_min))
        self._sleep = sleep
        self._now = now
        self._lock = threading.Lock()
        # timestamps of recent requests within the trailing 60s window
        self._stamps = []
        # server-reported state
        self._remaining = None
        self._reset_epoch = None

    def acquire(self):
        """Block until it is safe to issue another request."""
        with self._lock:
            now = self._now()
            # If the server told us 0 remaining, wait for the reset.
            if self._remaining == 0 and self._reset_epoch:
                wait = self._reset_epoch - now
                if wait > 0:
                    self._sleep(wait)
                    now = self._now()
                self._remaining = None
                self._reset_epoch = None

            # Local trailing-window guard (defence in depth).
            window_start = now - 60
            self._stamps = [t for t in self._stamps if t >= window_start]
            if len(self._stamps) >= self.per_min:
                wait = self._stamps[0] + 60 - now
                if wait > 0:
                    self._sleep(wait)
                    now = self._now()
                    self._stamps = [t for t in self._stamps if t >= now - 60]
            self._stamps.append(now)

    def observe(self, headers):
        """Update state from response headers (case-insensitive)."""
        if not headers:
            return
        lower = {str(k).lower(): v for k, v in headers.items()}
        rem = lower.get("x-ratelimit-remaining")
        rst = lower.get("x-ratelimit-reset")
        with self._lock:
            if rem is not None:
                try:
                    self._remaining = int(rem)
                except (TypeError, ValueError):
                    pass
            if rst is not None:
                try:
                    self._reset_epoch = float(rst)
                except (TypeError, ValueError):
                    pass

    def snapshot(self):
        with self._lock:
            return {"remaining": self._remaining, "reset": self._reset_epoch}
