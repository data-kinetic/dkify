"""Native DK-OS ingest: post execution events and the result over HTTP. [NOLOG]

The worker's stdout carries `dk.execution.event.v2` rows and one `dk.execution.result.v2`.
Inside a DK-OS sandbox the same rows must also reach the run's ingest routes, which DK-OS
names in three environment variables:

- `DK_EVENTS_URL`   — POST `{"events": [...]}`, 1-100 events per batch (DK-OS
  `apps/api/src/runs/ingest.controller.ts`, `EVENT_BATCH`; api-v1.md "max 100 per batch").
- `DK_RESULT_URL`   — POST the result document itself, once.
- `DK_EVENTS_TOKEN` — sent as `Authorization: Bearer <token>` on both. Never logged.

With neither URL set, nothing here runs and the worker behaves exactly as before. A URL
without a non-blank token is treated the same way (#487): nothing is posted, and one
stderr line per process names `DK_EVENTS_TOKEN`. Delivery that never started is not a
delivery failure, so the result carries no `deliveryError` and the outcome is untouched.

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
#: After a signal: the result post's budget, and how long close() still waits for an
#: in-flight event request.
INTERRUPTED_RESULT_SECONDS = 5.0
INTERRUPT_GRACE = 1.0
#: The shortest timeout the always-made first attempt of a post gets.
MIN_TIMEOUT = 1.0

_STOP = object()


class _Refused(Exception):
    """A post that will not be retried: a 4xx other than 429, or out of time/attempts."""


def _where(url: str) -> str:
    """The URL without query or credentials, so a diagnostic cannot carry a secret."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"


_warned_no_token = False
_warn_lock = threading.Lock()


def _warn_no_token(names: list[str], log: Callable[[str], None] | None) -> None:
    """Report, once per process, that ingest is off for want of DK_EVENTS_TOKEN.

    Names the variables only: their values (URLs with possible query-string
    credentials, and the token) are never printed. [NOLOG]
    """
    global _warned_no_token
    with _warn_lock:
        if _warned_no_token:
            return
        _warned_no_token = True
    message = (
        f"dkify.execution: {' and '.join(names)} set but DK_EVENTS_TOKEN is missing or "
        "empty; ingest delivery is disabled and nothing is posted"
    )
    (log or (lambda text: print(text, file=sys.stderr, flush=True)))(message)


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
        # Set by close() or interrupt(): wakes a sender sleeping on backoff or Retry-After
        # so it re-reads the (now set) drain deadline.
        self._draining = threading.Event()
        # Set by interrupt(): wakes EVERY in-progress wait, the event sender's and the
        # result post's alike.
        self._interrupted = threading.Event()
        # Set when the event sender must stop at once. It never touches the result post.
        self._abort = threading.Event()
        self._interrupted_at: float | None = None
        self.result_posted = False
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
        """The poster the environment asks for, or None when nothing may be sent.

        A URL without a non-blank `DK_EVENTS_TOKEN` is a misconfiguration (#487): every
        post would be refused 401. No poster is made, so nothing is sent unauthenticated,
        and one diagnostic per process names the missing variable — never a value.
        """
        events, result = env.get("DK_EVENTS_URL"), env.get("DK_RESULT_URL")
        if not events and not result:
            return None
        token = (env.get("DK_EVENTS_TOKEN") or "").strip()
        if not token:
            _warn_no_token(
                [name for name, url in (("DK_EVENTS_URL", events), ("DK_RESULT_URL", result)) if url],
                kwargs.get("log"),
            )
            return None
        return cls(events, result, token, **kwargs)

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
        now = time.monotonic()
        if self._deadline is None:
            self._deadline = now + DRAIN_SECONDS
        self._draining.set()
        self._queue.put(_STOP)
        join_until = self._deadline + REQUEST_TIMEOUT
        # Joined in slices, so an interrupt() arriving mid-drain shortens the wait.
        while self._thread.is_alive():
            if self._interrupted_at is not None:
                join_until = min(join_until, self._interrupted_at + INTERRUPT_GRACE)
            remaining = join_until - time.monotonic()
            if remaining <= 0:
                break
            self._thread.join(min(remaining, 0.1))
        if self._thread.is_alive():
            # The daemon thread is abandoned; the process may exit around it.
            self._abort.set()
            self._fail("drain deadline exceeded")
        return self.events_failure()

    def interrupt(self) -> None:
        """A signal arrived: send no more event batches; keep the result post short.

        Safe to call from a signal handler: it takes no lock and does no I/O.
        """
        now = time.monotonic()
        self._interrupted_at = now
        if self._deadline is None or self._deadline > now:
            self._deadline = now
        self._draining.set()
        self._abort.set()
        self._interrupted.set()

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
            self._post(
                self.events_url, {"events": batch}, lambda: self._deadline, self._abort
            )
        except _Refused as exc:
            self._fail(str(exc))
            self._log(
                f"dkify.execution: {len(batch)} events not delivered to "
                f"{_where(self.events_url)}: {exc}"
            )
            return
        with self._lock:
            self.delivered += len(batch)

    # -- result -----------------------------------------------------------------

    def post_result(self, result: dict) -> str | None:
        """POST the result once (retrying only transient failures); a failure summary or None.

        Independent of the event sender: its own budget, starting now, and no abort flag,
        so it is always attempted. After interrupt() its budget shrinks to
        INTERRUPTED_RESULT_SECONDS, but the first attempt is still made.
        """
        if not self.result_url:
            return None
        self.result_posted = True
        started = time.monotonic()
        budget = RESULT_SECONDS if self._interrupted_at is None else INTERRUPTED_RESULT_SECONDS
        end = started + budget

        def deadline() -> float:
            at = self._interrupted_at
            if at is not None and at > started:
                return min(end, at + INTERRUPTED_RESULT_SECONDS)
            return end

        try:
            self._post(self.result_url, result, deadline, threading.Event())
        except _Refused as exc:
            self._log(
                f"dkify.execution: result not delivered to {_where(self.result_url)}: {exc}"
            )
            return f"result not delivered to DK_RESULT_URL ({exc})"
        return None

    # -- transport --------------------------------------------------------------

    def _post(
        self,
        url: str,
        body: dict,
        deadline: Callable[[], float | None],
        abort: threading.Event,
    ) -> None:
        data = json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        last = "no attempt"
        for attempt in range(MAX_ATTEMPTS):
            if abort.is_set():
                raise _Refused(f"abandoned after {last}")
            end = deadline()
            timeout = REQUEST_TIMEOUT
            if end is not None:
                remaining = end - time.monotonic()
                if remaining <= 0 and attempt:
                    raise _Refused(f"deadline exceeded after {last}")
                # The first attempt is always made, with at least a short timeout.
                timeout = min(timeout, max(remaining, MIN_TIMEOUT))
            wait = None
            started = time.monotonic()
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
            # After a signal: one more immediate attempt, never a wait, then give up.
            interrupted_at = self._interrupted_at
            if interrupted_at is not None:
                if started >= interrupted_at:
                    raise _Refused(f"interrupted after {last}")
                continue
            if wait is None:
                wait = min(BACKOFF_BASE * (2**attempt), BACKOFF_CAP)
            else:
                wait = min(wait, RETRY_AFTER_CAP)
            if not self._sleep(wait, deadline, abort):
                raise _Refused(f"deadline exceeded after {last}")
        raise _Refused(f"{last} after {MAX_ATTEMPTS} attempts")

    def _sleep(
        self, seconds: float, deadline: Callable[[], float | None], abort: threading.Event
    ) -> bool:
        """Wait before a retry; True to retry now, False to give up.

        With no deadline yet (mid-run), the wait is on `_draining`, so close() wakes it
        and the deadline it sets is applied to what is left: a Retry-After that no longer
        fits the drain budget gives up instead of sleeping. Once a deadline is set, the
        wait is on `_interrupted`, which interrupt() sets, so a signal wakes every wait,
        the result post's included.
        """
        until = time.monotonic() + seconds
        while True:
            if abort.is_set():
                return False
            if self._interrupted.is_set():
                return True  # _post allows exactly one more attempt
            end = deadline()
            if end is not None and until >= end:
                return False
            remaining = until - time.monotonic()
            if remaining <= 0:
                return True
            (self._draining if end is None else self._interrupted).wait(remaining)
