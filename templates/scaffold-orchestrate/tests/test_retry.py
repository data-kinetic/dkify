"""RetryPolicy — retries transient idempotent calls, never retries POST."""

import pytest

from plane.retry import RetryPolicy
from plane.errors import RateLimitError, ServerError, BadRequestError


def _policy():
    return RetryPolicy(max_attempts=3, base_delay=0.0, max_delay=0.0,
                       sleep=lambda s: None, now=lambda: 0.0)


def test_retries_then_succeeds_idempotent():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ServerError("503", http_status=503)
        return "ok"

    assert _policy().run(fn, idempotent=True) == "ok"
    assert calls["n"] == 3


def test_rate_limit_retried_idempotent():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RateLimitError("429", http_status=429)
        return "ok"

    assert _policy().run(fn, idempotent=True) == "ok"


def test_non_idempotent_not_retried():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        raise ServerError("500", http_status=500)

    with pytest.raises(ServerError):
        _policy().run(fn, idempotent=False)
    assert calls["n"] == 1  # POST attempted exactly once


def test_terminal_error_not_retried():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        raise BadRequestError("400", http_status=400)

    with pytest.raises(BadRequestError):
        _policy().run(fn, idempotent=True)
    assert calls["n"] == 1


def test_gives_up_after_max_attempts():
    def fn():
        raise ServerError("500", http_status=500)

    with pytest.raises(ServerError):
        _policy().run(fn, idempotent=True)
