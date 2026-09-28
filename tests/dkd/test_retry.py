"""Item 8 — rate limits and network errors retry on the SAME model, per policy.retry."""

from __future__ import annotations

from types import SimpleNamespace

import openai
import pytest

from dkd.config import RetryPolicy
from dkd.retry import DEFAULT_RETRY, classify_error, delay_for, with_retry


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "x", *, response=None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        # duck-typed like httpx.Response: `.headers.get(...)`, as openai.APIStatusError
        # carries it.
        self.response = response


def _resp(**headers: str) -> SimpleNamespace:
    return SimpleNamespace(headers=headers)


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
        (_StatusError(408), "network"),  # request timeout: transient
        (_StatusError(409), "network"),  # conflict: usually a stale lock, transient
        (_StatusError(500), "network"),
        (_StatusError(502), "network"),
        (_StatusError(503), "network"),
        (_StatusError(504), "network"),
        (_StatusError(501), None),  # Not Implemented: permanent, not a blip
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
    # jitter=1.0 disables the random factor so the exact backoff schedule is checkable;
    # test_full_jitter_stays_within_bounds below exercises the real (random) jitter.
    client = with_retry(inner, _policy("rate_limit", "network"), sleep=slept.append,
                         jitter=lambda: 1.0)
    assert client.chat.completions.create(model="m") == "ok"
    assert len(inner.calls) == 3
    assert all(c["model"] == "m" for c in inner.calls)
    assert slept == [1.0, 2.0]


def test_full_jitter_stays_within_bounds() -> None:
    """No injected jitter: real `random.random()` output must stay in [0, delay_for(...)]."""
    inner = _Scripted(_StatusError(429), _StatusError(429), _StatusError(429), _StatusError(429))
    slept: list[float] = []
    policy = _policy("rate_limit", attempts=4)
    client = with_retry(inner, policy, sleep=slept.append)
    with pytest.raises(_StatusError):
        client.chat.completions.create(model="m")
    assert len(slept) == 3
    for attempt, s in enumerate(slept, start=1):
        assert 0.0 <= s <= delay_for(attempt, policy.backoff)


def test_injected_jitter_scales_the_backoff() -> None:
    inner = _Scripted(_StatusError(429))
    slept: list[float] = []
    client = with_retry(inner, _policy("rate_limit", attempts=2), sleep=slept.append,
                         jitter=lambda: 0.5)
    assert client.chat.completions.create(model="m") == "ok"
    assert slept == [0.5]  # delay_for(1, "exponential") == 1.0, halved by jitter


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


def test_retry_after_seconds_header_overrides_the_jittered_backoff() -> None:
    """A `Retry-After: 20` must not be shortened by jitter's random factor."""
    inner = _Scripted(_StatusError(429, response=_resp(**{"retry-after": "20"})))
    slept: list[float] = []
    # jitter=0.0 collapses the computed backoff to 0, isolating the header's effect: if
    # the header wins outright, the sleep is exactly 20 regardless of jitter's factor.
    client = with_retry(inner, _policy("rate_limit", attempts=2), sleep=slept.append,
                         jitter=lambda: 0.0)
    assert client.chat.completions.create(model="m") == "ok"
    assert slept == [20.0]


def test_retry_after_ms_header_is_read_in_milliseconds() -> None:
    inner = _Scripted(_StatusError(429, response=_resp(**{"retry-after-ms": "1500"})))
    slept: list[float] = []
    client = with_retry(inner, _policy("rate_limit", attempts=2), sleep=slept.append,
                         jitter=lambda: 0.0)
    assert client.chat.completions.create(model="m") == "ok"
    assert slept == [1.5]


def test_a_retry_after_above_max_delay_clamps() -> None:
    inner = _Scripted(_StatusError(429, response=_resp(**{"retry-after": "9999"})))
    slept: list[float] = []
    client = with_retry(inner, _policy("rate_limit", attempts=2), sleep=slept.append,
                         jitter=lambda: 0.0)
    assert client.chat.completions.create(model="m") == "ok"
    assert slept == [30.0]


def test_a_retry_after_http_date_is_parsed() -> None:
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    header = format_datetime(datetime.now(UTC) + timedelta(seconds=10))
    inner = _Scripted(_StatusError(429, response=_resp(**{"retry-after": header})))
    slept: list[float] = []
    client = with_retry(inner, _policy("rate_limit", attempts=2), sleep=slept.append,
                         jitter=lambda: 0.0)
    assert client.chat.completions.create(model="m") == "ok"
    # Generous tolerance: the delta is computed against wall-clock `now` a second time
    # inside `_retry_after_seconds`, so only the request's own execution time separates
    # the two reads.
    assert 8.0 <= slept[0] <= 10.0


def test_a_missing_or_unparseable_header_falls_back_to_the_jittered_backoff() -> None:
    inner = _Scripted(_StatusError(429, response=_resp(**{"retry-after": "not-a-number"})))
    slept: list[float] = []
    client = with_retry(inner, _policy("rate_limit", attempts=2), sleep=slept.append,
                         jitter=lambda: 1.0)
    assert client.chat.completions.create(model="m") == "ok"
    assert slept == [1.0]  # delay_for(1, "exponential"), unjittered by jitter=1.0


def test_on_retry_fires_once_per_retried_attempt_with_describe_error_text() -> None:
    inner = _Scripted(_StatusError(429, "slow down"), _StatusError(429, "slow down"))
    events: list[tuple[str, int, str]] = []
    client = with_retry(inner, _policy("rate_limit", attempts=3), sleep=lambda s: None,
                         jitter=lambda: 0.0,
                         on_retry=lambda kind, attempt, text: events.append((kind, attempt, text)))
    assert client.chat.completions.create(model="m") == "ok"
    assert [e[:2] for e in events] == [("rate_limit", 1), ("rate_limit", 2)]
    assert all("HTTP 429" in text and "slow down" in text for _, _, text in events)


def test_on_retry_does_not_fire_for_the_final_unretried_failure() -> None:
    inner = _Scripted(_StatusError(400))
    events: list[tuple[str, int, str]] = []
    client = with_retry(inner, _policy("rate_limit", "network"), sleep=lambda s: None,
                         on_retry=lambda kind, attempt, text: events.append((kind, attempt, text)))
    with pytest.raises(_StatusError):
        client.chat.completions.create(model="m")
    assert events == []


def test_the_shipped_retry_kinds_survive_yaml_loading() -> None:
    """`on:` is YAML 1.1's boolean True; the loader used to read it as absent."""
    from dkd.config import DistributorConfig
    from tests.dkd._config import CONFIG_PATH

    retry = DistributorConfig.load(CONFIG_PATH).policy.retry
    assert retry is not None
    assert "rate_limit" in retry.on
    assert "network" in retry.on


def test_max_attempts_is_clamped_to_1_through_10_with_a_warning() -> None:
    from tests.dkd._roster import roster, roster_raw

    raw = roster_raw()
    raw["policy"]["retry"] = {"on": ["rate_limit"], "max_attempts": 99, "backoff": "constant"}
    cfg = roster(raw)
    assert cfg.policy.retry.max_attempts == 10
    assert any("max_attempts=99" in w and "clamped to 10" in w for w in cfg.load_warnings)


def test_a_zero_or_negative_max_attempts_is_clamped_up_to_1() -> None:
    from tests.dkd._roster import roster, roster_raw

    raw = roster_raw()
    raw["policy"]["retry"] = {"on": ["rate_limit"], "max_attempts": 0, "backoff": "constant"}
    cfg = roster(raw)
    assert cfg.policy.retry.max_attempts == 1
    assert any("max_attempts=0" in w and "clamped to 1" in w for w in cfg.load_warnings)


def test_max_attempts_within_range_is_not_clamped_and_does_not_warn() -> None:
    from tests.dkd._roster import roster, roster_raw

    raw = roster_raw()
    raw["policy"]["retry"] = {"on": ["rate_limit"], "max_attempts": 5, "backoff": "constant"}
    cfg = roster(raw)
    assert cfg.policy.retry.max_attempts == 5
    assert cfg.load_warnings == ()


def test_an_unknown_backoff_value_warns_but_loads() -> None:
    from tests.dkd._roster import roster, roster_raw

    raw = roster_raw()
    raw["policy"]["retry"] = {"on": ["rate_limit"], "max_attempts": 3, "backoff": "fibonacci"}
    cfg = roster(raw)
    assert cfg.policy.retry.backoff == "fibonacci"
    assert any("backoff='fibonacci'" in w for w in cfg.load_warnings)


def test_an_unknown_on_kind_warns_but_loads() -> None:
    from tests.dkd._roster import roster, roster_raw

    raw = roster_raw()
    raw["policy"]["retry"] = {"on": ["rate_limit", "server_on_fire"], "max_attempts": 3,
                              "backoff": "exponential"}
    cfg = roster(raw)
    assert cfg.policy.retry.on == ("rate_limit", "server_on_fire")
    assert any("server_on_fire" in w for w in cfg.load_warnings)


def test_all_known_kinds_and_backoff_produce_no_warnings() -> None:
    from tests.dkd._roster import roster, roster_raw

    raw = roster_raw()
    raw["policy"]["retry"] = {"on": ["rate_limit", "network", "empty_response"],
                              "max_attempts": 3, "backoff": "exponential"}
    cfg = roster(raw)
    assert cfg.load_warnings == ()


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
