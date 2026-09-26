"""Item 8 fold-in (fix round 1): the LLM planner's own client also retries transient
failures on the same model, with the SDK's hidden retries switched off — the same
guarantee `dkd/pipeline_adapter.py` gives worker/reviewer calls. [NOLOG]
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.dkd._roster import SAMPLE_TASKS_PATH, roster, roster_raw


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "x") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def test_llm_assign_retries_a_rate_limit_on_the_same_model(monkeypatch) -> None:
    from dkd.budget import Budget
    from dkd.planner import _llm_assign

    raw = roster_raw()
    raw["routes"]["planner"] = "sonnet"
    cfg = roster(raw)

    models = []

    def create(**kwargs):
        models.append(kwargs["model"])
        if len(models) < 2:
            raise _StatusError(429, "slow down")
        content = '{"assignments": []}'
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: fake)
    monkeypatch.setattr("dkd.retry.time.sleep", lambda s: None)

    _llm_assign(SAMPLE_TASKS_PATH, cfg, feature="sample", alias="sonnet",
               budget=Budget(None, {}))

    assert len(models) == 2
    assert len(set(models)) == 1  # same model both times: no escalation


def test_llm_assign_does_not_disable_retries_below_what_policy_allows(monkeypatch) -> None:
    """The SDK's hidden retries are off, but 429s still exhaust policy.retry.max_attempts
    and raise, rather than hanging or silently succeeding on a client that never yields."""
    from dkd.budget import Budget
    from dkd.config import RetryPolicy
    from dkd.planner import _llm_assign

    raw = roster_raw()
    raw["routes"]["planner"] = "sonnet"
    raw["policy"]["retry"] = {"on": ["rate_limit"], "max_attempts": 2, "backoff": "constant"}
    cfg = roster(raw)
    assert cfg.policy.retry == RetryPolicy(on=("rate_limit",), max_attempts=2, backoff="constant")

    calls = []

    def create(**kwargs):
        calls.append(kwargs["model"])
        raise _StatusError(429, "still limited")

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: fake)
    monkeypatch.setattr("dkd.retry.time.sleep", lambda s: None)

    with pytest.raises(_StatusError):
        _llm_assign(SAMPLE_TASKS_PATH, cfg, feature="sample", alias="sonnet",
                   budget=Budget(None, {}))
    assert len(calls) == 2  # policy.retry.max_attempts, not the SDK's own hidden retries
