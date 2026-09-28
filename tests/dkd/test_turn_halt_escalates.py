"""A max_turns halt (`turn_halt`) escalates like `stuck_loop`; `budget_halt` does not.

Live on dkify 9f08d41: T024 hit max_turns=30 on the first link of its chain and died
there — `turn_halt` was in neither `executor._ESCALATING_CAUSES` nor
`escalation._RETRYABLE_OUTCOMES`. Ruling: running out of turns is the model's failure,
so a stronger model deserves a shot. Running out of MONEY (`budget_halt`) is not.

Drives the real chain end to end (`run_with_escalation` -> `execute_task` -> the real
adapter -> the real `run_loop`), with only `dkify.pipeline.implement.implement_task`
faked, as in `test_escalation_config_auth_errors.py`.
"""

from __future__ import annotations

import pytest

from dkd import escalation
from dkd.agent import executor
from dkd.budget import Budget
from dkd.escalation import run_with_escalation
from tests.dkd._mock_openai import tool_call_chunk, usage_chunk
from tests.dkd._roster import roster
from tests.dkd.test_escalation_config_auth_errors import (
    _OPUS_ID,
    _SONNET_ID,
    _done_stream,
    _fake_implement_task_factory,
    _init_repo,
    _ScriptedClient,
    _task,
)

pytest.importorskip("dkify")


def test_turn_halt_and_budget_halt_are_classified_consistently() -> None:
    assert "turn_halt" in executor._ESCALATING_CAUSES
    assert "turn_halt" in escalation._RETRYABLE_OUTCOMES
    assert "budget_halt" not in executor._ESCALATING_CAUSES
    assert "budget_halt" not in escalation._RETRYABLE_OUTCOMES
    # Every cause the executor promotes to a status must be one escalation retries.
    assert executor._ESCALATING_CAUSES <= escalation._RETRYABLE_OUTCOMES


def test_a_task_that_hits_max_turns_on_link_1_is_retried_on_link_2(
    tmp_path, monkeypatch
) -> None:
    repo = _init_repo(tmp_path)
    # Sonnet never finishes: every turn is a successful tool call (so the stuck-loop
    # detector, which only counts failures, never fires) until max_turns runs out.
    endless = [tool_call_chunk(index=0, id="tc", name="list_dir", args='{"path":"."}'),
               usage_chunk(10, 5)]
    calls: list[str] = []
    client = _ScriptedClient({_SONNET_ID: endless, _OPUS_ID: _done_stream("r-opus")})
    real_create = client.chat.completions.create

    def _tracking_create(**kwargs):
        calls.append(kwargs["model"])
        return real_create(**kwargs)

    client.chat.completions.create = _tracking_create
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda cfg, provider: client)
    monkeypatch.setattr(
        "dkify.pipeline.implement.implement_task", _fake_implement_task_factory([0])
    )

    result = run_with_escalation(
        task=_task(), config=roster(), repo_root=repo, runs_dir=repo / "runs", feature="x",
        budget=Budget(limit=None, prices={}),
    )

    assert [a.impl_decision.alias for a in result.attempts] == ["sonnet", "opus"]
    assert result.attempts[0].outcome == "turn_halt"
    assert result.final.outcome == "done"
    assert calls.count(_SONNET_ID) == 30  # LoopConfig.max_turns default
    assert calls.count(_OPUS_ID) == 1
