"""Same-model retry for transient provider failures, driven by `policy.retry`. [NOLOG]

`policy.retry` was parsed and never read. A 429 from OpenRouter therefore failed the
task outright (or, through the SDK's own two silent retries, after a pause nobody saw),
and the escalation chain then moved to a DIFFERENT model for what was a capacity blip.
This wrapper retries on the same model, with backoff, and only for the failure kinds the
policy names:

    rate_limit   HTTP 429
    network      no response (connection refused/reset, timeout) or an upstream 5xx

Anything else (400, 401, 403, 404, a bad tool schema) is not transient and is raised on
the first attempt. The last error is re-raised unchanged when attempts run out, so the
adapter records it (status and message) and escalation can take over.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from dkd.config import RetryPolicy

#: Used when distributor.yaml has no `policy.retry` block.
DEFAULT_RETRY = RetryPolicy(on=("rate_limit", "network"), max_attempts=3, backoff="exponential")
BASE_DELAY_S = 1.0
MAX_DELAY_S = 30.0


def classify_error(exc: BaseException) -> str | None:
    """`rate_limit`, `network`, or None for an error that retrying will not fix."""
    status = getattr(exc, "status_code", None)
    if status == 429:
        return "rate_limit"
    if isinstance(status, int) and status >= 500:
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
    """Seconds to wait after failed attempt number `attempt` (1-based).

    `constant` waits BASE_DELAY_S every time; any other value (the shipped config says
    `exponential`) doubles from BASE_DELAY_S, capped at MAX_DELAY_S.
    """
    if backoff == "constant":
        return BASE_DELAY_S
    return float(min(MAX_DELAY_S, BASE_DELAY_S * 2 ** (attempt - 1)))


def with_retry(
    client: Any,
    policy: RetryPolicy | None,
    *,
    sleep: Callable[[float], None] | None = None,
) -> Any:
    """Wrap `client.chat.completions.create` so transient failures retry on the same model.

    The OpenAI SDK retries 429/5xx twice on its own; that is switched off here so
    `max_attempts` means what it says rather than being multiplied by three.
    """
    active = policy or DEFAULT_RETRY
    inner = client.with_options(max_retries=0) if hasattr(client, "with_options") else client

    def create(**kwargs: Any) -> Any:
        attempt = 1
        while True:
            try:
                return inner.chat.completions.create(**kwargs)
            except Exception as exc:
                kind = classify_error(exc)
                if kind is None or kind not in active.on or attempt >= active.max_attempts:
                    raise
                (sleep or time.sleep)(delay_for(attempt, active.backoff))
                attempt += 1

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
