"""Item 8 — rate limits and network errors retry on the SAME model, per policy.retry."""

from __future__ import annotations

from types import SimpleNamespace

import openai
import pytest

from dkd.config import RetryPolicy
from dkd.retry import DEFAULT_RETRY, classify_error, delay_for, with_retry


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "x") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class _Scripted:
    """A chat client whose create() raises each queued exception, then returns `result`."""

    def __init__(self, *failures: BaseException, result: object = "ok") -> None:
        self.failures = list(failures)
        self.result = result
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.failures:
            raise self.failures.pop(0)
        return self.result


def _policy(*on: str, attempts: int = 3, backoff: str = "exponential") -> RetryPolicy:
    return RetryPolicy(on=on, max_attempts=attempts, backoff=backoff)


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (_StatusError(429), "rate_limit"),
        (_StatusError(502), "network"),
        (_StatusError(503), "network"),
        (openai.APIConnectionError(request=None), "network"),
        (openai.APITimeoutError(request=None), "network"),
        (_StatusError(400), None),
        (_StatusError(401), None),
        (ValueError("bad"), None),
    ],
)
def test_classify_error(exc: BaseException, kind: str | None) -> None:
    assert classify_error(exc) == kind


def test_exponential_and_constant_delays() -> None:
    assert [delay_for(n, "exponential") for n in (1, 2, 3, 10)] == [1.0, 2.0, 4.0, 30.0]
    assert [delay_for(n, "constant") for n in (1, 2, 3)] == [1.0, 1.0, 1.0]


def test_rate_limit_is_retried_with_backoff_then_succeeds() -> None:
    inner = _Scripted(_StatusError(429), _StatusError(429))
    slept: list[float] = []
    client = with_retry(inner, _policy("rate_limit", "network"), sleep=slept.append)
    assert client.chat.completions.create(model="m") == "ok"
    assert len(inner.calls) == 3
    assert all(c["model"] == "m" for c in inner.calls)
    assert slept == [1.0, 2.0]


def test_network_error_is_retried() -> None:
    inner = _Scripted(openai.APIConnectionError(request=None))
    client = with_retry(inner, _policy("network"), sleep=lambda s: None)
    assert client.chat.completions.create(model="m") == "ok"
    assert len(inner.calls) == 2


def test_gives_up_after_max_attempts_and_raises_the_last_error() -> None:
    last = _StatusError(429, "still limited")
    inner = _Scripted(_StatusError(429), _StatusError(429), last, _StatusError(429))
    client = with_retry(inner, _policy("rate_limit", attempts=3), sleep=lambda s: None)
    with pytest.raises(_StatusError) as exc:
        client.chat.completions.create(model="m")
    assert exc.value is last
    assert len(inner.calls) == 3


def test_a_client_error_is_not_retried() -> None:
    inner = _Scripted(_StatusError(400))
    client = with_retry(inner, _policy("rate_limit", "network"), sleep=lambda s: None)
    with pytest.raises(_StatusError):
        client.chat.completions.create(model="m")
    assert len(inner.calls) == 1


def test_a_kind_missing_from_policy_on_is_not_retried() -> None:
    inner = _Scripted(_StatusError(429))
    client = with_retry(inner, _policy("network"), sleep=lambda s: None)
    with pytest.raises(_StatusError):
        client.chat.completions.create(model="m")
    assert len(inner.calls) == 1


def test_no_policy_means_the_default_policy() -> None:
    assert DEFAULT_RETRY == RetryPolicy(on=("rate_limit", "network"), max_attempts=3,
                                        backoff="exponential")
    inner = _Scripted(_StatusError(429), _StatusError(429))
    client = with_retry(inner, None, sleep=lambda s: None)
    assert client.chat.completions.create(model="m") == "ok"
    assert len(inner.calls) == 3


def test_the_sdk_own_retries_are_switched_off() -> None:
    """openai.OpenAI retries 429/5xx twice by itself; left on, 3 dkd attempts become 9."""
    seen: dict = {}
    inner = _Scripted()

    class _Sdk:
        chat = None

        def with_options(self, **kw):
            seen.update(kw)
            return inner

    client = with_retry(_Sdk(), None, sleep=lambda s: None)
    assert client.chat.completions.create(model="m") == "ok"
    assert seen == {"max_retries": 0}


def test_the_shipped_retry_kinds_survive_yaml_loading() -> None:
    """`on:` is YAML 1.1's boolean True; the loader used to read it as absent."""
    from dkd.config import DistributorConfig
    from tests._config import CONFIG_PATH

    retry = DistributorConfig.load(CONFIG_PATH).policy.retry
    assert retry is not None
    assert "rate_limit" in retry.on
    assert "network" in retry.on


def test_a_retried_call_reserves_and_spends_once() -> None:
    """Retry sits inside the budget wrapper: two 429s then a success is ONE priced call."""
    from datetime import date

    from dkd.budget import Budget
    from dkd.registry import ModelAlias
    from dkd.telemetry.report import PriceRow

    usage = SimpleNamespace(prompt_tokens=1_000, completion_tokens=1_000)
    inner = _Scripted(_StatusError(429), _StatusError(429), result=SimpleNamespace(usage=usage))
    budget = Budget(1.0, {"m": PriceRow(1, 1, 1, date.today())})
    model = ModelAlias("m", "openrouter", "vendor/m", False, 100_000, ("family:x",))
    client = budget.client(with_retry(inner, None, sleep=lambda s: None), model)
    client.chat.completions.create(messages=[{"role": "user", "content": "hi"}], max_tokens=100)
    assert len(inner.calls) == 3
    assert budget.reserved == 0
    assert budget.spent == pytest.approx(0.002)
