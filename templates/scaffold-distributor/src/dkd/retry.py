"""Same-model retry for transient provider failures, driven by `policy.retry`. [NOLOG]

`policy.retry` was parsed and never read. A 429 from OpenRouter therefore failed the
task outright (or, through the SDK's own two silent retries, after a pause nobody saw),
and the escalation chain then moved to a DIFFERENT model for what was a capacity blip.
This wrapper retries on the same model, with backoff, and only for the failure kinds the
policy names:

    rate_limit   HTTP 429
    network      408/409 (transient: request timeout, a stale conflict), any 5xx except
                 501 (Not Implemented — a permanent "this route doesn't exist", not a
                 blip), and no response at all (connection refused/reset, timeout)

Anything else (400, 401, 403, 404, 501, a bad tool schema) is not transient and is raised
on the first attempt. The last error is re-raised unchanged when attempts run out, so the
adapter records it (status and message) and escalation can take over.

Backoff is full-jittered (a uniform random fraction of the computed delay — see
`_sleep_seconds`) so concurrent tasks retrying the same provider don't all wake up on the
same tick and re-trigger the rate limit together. When the provider's response carries a
`Retry-After` (seconds, or an HTTP date) or `Retry-After-Ms` header, that floor wins over
the jittered backoff: the provider said how long to wait, and jitter must not shorten
that below what it asked for. Either way the sleep is capped at MAX_DELAY_S so a
misbehaving header can't stall a task for an hour.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from types import SimpleNamespace
from typing import Any

from dkd.config import RetryPolicy
from dkd.errors import describe_error

#: Used when distributor.yaml has no `policy.retry` block.
DEFAULT_RETRY = RetryPolicy(on=("rate_limit", "network"), max_attempts=3, backoff="exponential")
BASE_DELAY_S = 1.0
MAX_DELAY_S = 30.0

#: HTTP statuses that get a "network" classification alongside every 5xx except 501:
#: 408 Request Timeout and 409 Conflict are usually a lock or a stale precondition that
#: clears on its own, not a permanent rejection of the request.
_TRANSIENT_CLIENT_STATUSES = (408, 409)
#: 501 Not Implemented means the route doesn't exist; retrying it wastes attempts on a
#: call that will never succeed.
_PERMANENT_SERVER_STATUS = 501


def classify_error(exc: BaseException) -> str | None:
    """`rate_limit`, `network`, or None for an error that retrying will not fix."""
    status = getattr(exc, "status_code", None)
    if status == 429:
        return "rate_limit"
    if status in _TRANSIENT_CLIENT_STATUSES:
        return "network"
    if isinstance(status, int) and status >= 500 and status != _PERMANENT_SERVER_STATUS:
        return "network"
    try:
        import openai
    except ImportError:  # pragma: no cover - openai is a hard dependency of dkd
        return None
    # APITimeoutError subclasses APIConnectionError.
    if isinstance(exc, openai.APIConnectionError):
        return "network"
    return None


def delay_for(attempt: int, backoff: str) -> float:
    """Seconds to wait after failed attempt number `attempt` (1-based), before jitter.

    `constant` waits BASE_DELAY_S every time; any other value (the shipped config says
    `exponential`) doubles from BASE_DELAY_S, capped at MAX_DELAY_S.
    """
    if backoff == "constant":
        return BASE_DELAY_S
    return float(min(MAX_DELAY_S, BASE_DELAY_S * 2 ** (attempt - 1)))


def _retry_after_seconds(exc: BaseException) -> float | None:
    """Seconds the provider asked us to wait, from a `Retry-After`/`Retry-After-Ms`
    response header. None when the exception carries no response, no headers, or
    neither key — callers then fall back to the computed backoff alone."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    get = getattr(headers, "get", None)
    if get is None:
        return None
    ms = get("retry-after-ms") or get("Retry-After-Ms")
    if ms is not None:
        try:
            return max(0.0, float(ms) / 1000.0)
        except (TypeError, ValueError):
            return None
    raw = get("retry-after") or get("Retry-After")
    if raw is None:
        return None
    raw = str(raw).strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return max(0.0, (dt - datetime.now(UTC)).total_seconds())


def _sleep_seconds(
    attempt: int, policy: RetryPolicy, exc: BaseException, jitter: Callable[[], float]
) -> float:
    """The full-jittered backoff, floored by any Retry-After the provider sent.

    Jitter is applied to the computed backoff BEFORE it is compared against
    Retry-After, so a header always wins outright (the provider's own number is never
    shortened by our randomness) while an unheadered retry still spreads out.
    """
    jittered = delay_for(attempt, policy.backoff) * jitter()
    retry_after = _retry_after_seconds(exc)
    if retry_after is None:
        return jittered
    return max(jittered, min(retry_after, MAX_DELAY_S))


def with_retry(
    client: Any,
    policy: RetryPolicy | None,
    *,
    sleep: Callable[[float], None] | None = None,
    jitter: Callable[[], float] | None = None,
    on_retry: Callable[[str, int, str], None] | None = None,
) -> Any:
    """Wrap `client.chat.completions.create` so transient failures retry on the same model.

    The OpenAI SDK retries 429/5xx twice on its own; that is switched off here so
    `max_attempts` means what it says rather than being multiplied by three.

    `jitter` returns a fraction in [0, 1); default `random.random`, overridable for
    deterministic tests. `on_retry(kind, attempt, error_text)`, when given, fires once
    per retried attempt (not on the final, re-raised failure) with `error_text` built by
    `dkd.errors.describe_error` — the same redacted, status-carrying text the adapter
    records elsewhere, so a caller can log it without re-deriving it.
    """
    active = policy or DEFAULT_RETRY
    inner = client.with_options(max_retries=0) if hasattr(client, "with_options") else client
    rand = jitter or random.random

    def create(**kwargs: Any) -> Any:
        attempt = 1
        while True:
            try:
                return inner.chat.completions.create(**kwargs)
            except Exception as exc:
                kind = classify_error(exc)
                if kind is None or kind not in active.on or attempt >= active.max_attempts:
                    raise
                if on_retry is not None:
                    on_retry(kind, attempt, describe_error(exc))
                (sleep or time.sleep)(_sleep_seconds(attempt, active, exc, rand))
                attempt += 1

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
