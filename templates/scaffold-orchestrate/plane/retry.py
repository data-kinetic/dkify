"""Retry/backoff policy for transient failures (discovery doc 03).

  - 429  -> wait until X-RateLimit-Reset when known, else exponential backoff.
  - 5xx  -> exponential backoff with jitter, capped attempts.
  - POST is never blind-retried: callers pass idempotent=False for creates; the
    sync engine verifies prior effect via the link table before any re-create.
"""

from __future__ import annotations

import time

from .errors import RateLimitError, ServerError, PlaneError


class RetryPolicy:
    def __init__(self, max_attempts=4, base_delay=1.0, max_delay=30.0,
                 sleep=time.sleep, now=time.time, jitter=lambda i: 0.0):
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._sleep = sleep
        self._now = now
        self._jitter = jitter  # injectable; default deterministic for tests

    def run(self, fn, *, idempotent):
        """Call fn() with retries. fn must raise RateLimitError/ServerError to retry.

        Non-idempotent calls (creates) are attempted once: a transient failure is
        re-raised so the caller can verify-before-retry rather than risk a duplicate.
        """
        attempt = 0
        while True:
            attempt += 1
            try:
                return fn()
            except RateLimitError as exc:
                if not idempotent or attempt >= self.max_attempts:
                    raise
                self._sleep(self._wait_for_reset(exc, attempt))
            except ServerError as exc:
                if not idempotent or attempt >= self.max_attempts:
                    raise
                self._sleep(self._backoff(attempt))
            except PlaneError:
                raise  # terminal (auth/bad_request/not_found/conflict) — no retry

    def _backoff(self, attempt):
        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        return delay + self._jitter(attempt)

    def _wait_for_reset(self, exc, attempt):
        reset = getattr(exc, "reset_epoch", None)
        if reset:
            wait = reset - self._now()
            if wait > 0:
                return wait
        return self._backoff(attempt)
