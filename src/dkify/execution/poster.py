"""Native DK-OS ingest: post execution events and the result over HTTP. [NOLOG]

The worker's stdout carries `dk.execution.event.v2` rows and one `dk.execution.result.v2`.
Inside a DK-OS sandbox the same rows must also reach the run's ingest routes, which DK-OS
names in three environment variables:

- `DK_EVENTS_URL`   — POST `{"events": [...]}`, 1-100 events per batch (DK-OS
  `apps/api/src/runs/ingest.controller.ts`, `EVENT_BATCH`; api-v1.md "max 100 per batch").
- `DK_RESULT_URL`   — POST the result document itself, once.
- `DK_EVENTS_TOKEN` — sent as `Authorization: Bearer <token>` on both. Never logged.

With neither URL set, nothing here runs and the worker behaves exactly as before.

Delivery is best effort and bounded. 5xx and connection errors are retried with
exponential backoff; 429 waits for `Retry-After`; any other 4xx is reported and not
retried. A failed post never changes the run's outcome: the worker reports it on stderr
and records it in `deliveryError` on the stdout copy of the result — never the posted one,
which stays the schema DK-OS pins until a receiver advertises support for the field. Every request has a timeout, and the drain at
exit has a total deadline, so a hanging endpoint cannot hold the worker open.
"""

from __future__ import annotations

import email.utils
import json
import queue
import sys
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

#: The ingest route's own ceiling (DK-OS MAX_EVENTS_PER_BATCH).
BATCH_SIZE = 100
#: A partial batch waits at most this long before it is sent.
FLUSH_INTERVAL = 2.0
#: Per-request socket timeout.
REQUEST_TIMEOUT = 10.0
#: Attempts per post, the first included.
MAX_ATTEMPTS = 5
BACKOFF_BASE = 0.5
BACKOFF_CAP = 8.0
#: The longest a 429's Retry-After is honoured for, per wait.
RETRY_AFTER_CAP = 60.0
#: Total time the exit drain may spend delivering queued events.
DRAIN_SECONDS = 30.0
#: Total time the result post may spend, retries included.
RESULT_SECONDS = 30.0

_STOP = object()


class _Refused(Exception):
    """A post that will not be retried: a 4xx other than 429, or out of time/attempts."""


def _where(url: str) -> str:
    """The URL without query or credentials, so a diagnostic cannot carry a secret."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


class IngestPoster:
    """Posts event batches from a background thread and the result synchronously."""

    def __init__(
        self,
        events_url: str | None,
        result_url: str | None,
        token: str | None,
        *,
        log: Callable[[str], None] | None = None,
    ):
        self.events_url = events_url or None
        self.result_url = result_url or None
        self._token = token or ""
        self._log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        self._queue: queue.Queue = queue.Queue()
        self._deadline: float | None = None
        self._abort = threading.Event()
        self._lock = threading.Lock()
        self.submitted = 0
        self.delivered = 0
        self._reason: str | None = None
        self._thread: threading.Thread | None = None
        self._closed = False

    def __repr__(self) -> str:  # never the token
        return f"IngestPoster(events={self.events_url!r}, result={self.result_url!r})"

    @classmethod
    def from_env(cls, env: Mapping[str, str], **kwargs) -> IngestPoster | None:
        events, result = env.get("DK_EVENTS_URL"), env.get("DK_RESULT_URL")
        if not events and not result:
            return None
        return cls(events, result, env.get("DK_EVENTS_TOKEN"), **kwargs)

    # -- events -----------------------------------------------------------------

    def start(self) -> None:
        if self.events_url and self._thread is None:
            self._thread = threading.Thread(
                target=self._run, name="dk-ingest-events", daemon=True
            )
            self._thread.start()

    def submit(self, row: dict) -> None:
        """Queue one event row; never blocks on the network."""
        if not self.events_url or self._closed:
            return
        with self._lock:
            self.submitted += 1
        self._queue.put(row)

    def close(self) -> str | None:
        """Flush queued events within the drain bound; return a failure summary or None."""
        if self._closed:
            return self.events_failure()
        self._closed = True
        if self._thread is None:
            return None
        self._deadline = time.monotonic() + DRAIN_SECONDS
        self._queue.put(_STOP)
        self._thread.join(DRAIN_SECONDS + REQUEST_TIMEOUT)
        if self._thread.is_alive():
            # The daemon thread is abandoned; the process may exit around it.
            self._abort.set()
            self._fail("drain deadline exceeded")
        return self.events_failure()

    def events_failure(self) -> str | None:
        with self._lock:
            lost = self.submitted - self.delivered
            if not lost:
                return None
            return (
                f"{lost} of {self.submitted} events not delivered to DK_EVENTS_URL "
                f"({self._reason or 'undelivered'})"
            )

    def _fail(self, reason: str) -> None:
        with self._lock:
            if self._reason is None:
                self._reason = reason

    def _run(self) -> None:
        buffer: list[dict] = []
        first_at = 0.0
        while True:
            timeout = (
                max(0.0, first_at + FLUSH_INTERVAL - time.monotonic()) if buffer else None
            )
            try:
                item = self._queue.get(timeout=timeout)
            except queue.Empty:
                item = None
            if item is _STOP:
                if buffer:
                    self._send(buffer)
                return
            if item is not None:
                if not buffer:
                    first_at = time.monotonic()
                buffer.append(item)
            if buffer and (len(buffer) >= BATCH_SIZE or item is None):
                self._send(buffer)
                buffer = []

    def _send(self, batch: list[dict]) -> None:
        try:
            self._post(self.events_url, {"events": batch}, self._deadline_for_events)
        except _Refused as exc:
            self._fail(str(exc))
            self._log(
                f"dkify.execution: {len(batch)} events not delivered to "
                f"{_where(self.events_url)}: {exc}"
            )
            return
        with self._lock:
            self.delivered += len(batch)

    def _deadline_for_events(self) -> float | None:
        return self._deadline

    # -- result -----------------------------------------------------------------

    def post_result(self, result: dict) -> str | None:
        """POST the result once (retrying only transient failures); a failure summary or None."""
        if not self.result_url:
            return None
        deadline = time.monotonic() + RESULT_SECONDS
        try:
            self._post(self.result_url, result, lambda: deadline)
        except _Refused as exc:
            self._log(
                f"dkify.execution: result not delivered to {_where(self.result_url)}: {exc}"
            )
            return f"result not delivered to DK_RESULT_URL ({exc})"
        return None

    # -- transport --------------------------------------------------------------

    def _post(self, url: str, body: dict, deadline: Callable[[], float | None]) -> None:
        data = json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        last = "no attempt"
        for attempt in range(MAX_ATTEMPTS):
            if self._abort.is_set():
                raise _Refused("abandoned at drain deadline")
            end = deadline()
            timeout = REQUEST_TIMEOUT
            if end is not None:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise _Refused(f"deadline exceeded after {last}")
                timeout = min(timeout, remaining)
            wait = None
            try:
                with urlopen(
                    Request(url, data=data, headers=headers, method="POST"), timeout=timeout
                ) as response:
                    response.read()
                return
            except HTTPError as exc:
                code = exc.code
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                exc.close()
                last = f"HTTP {code}"
                if code == 429:
                    wait = _retry_after(retry_after)
                elif code < 500:
                    raise _Refused(f"HTTP {code}; not retried") from None
            except (URLError, OSError, ValueError) as exc:
                reason = getattr(exc, "reason", exc)
                last = f"connection error: {type(reason).__name__}"
            if attempt + 1 >= MAX_ATTEMPTS:
                break
            if wait is None:
                wait = BACKOFF_BASE * (2**attempt)
                wait = min(wait, BACKOFF_CAP)
            else:
                wait = min(wait, RETRY_AFTER_CAP)
            end = deadline()
            if end is not None and time.monotonic() + wait >= end:
                raise _Refused(f"deadline exceeded after {last}")
            if self._abort.wait(wait):
                raise _Refused("abandoned at drain deadline")
        raise _Refused(f"{last} after {MAX_ATTEMPTS} attempts")
