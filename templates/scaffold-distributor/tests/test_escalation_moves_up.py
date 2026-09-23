"""Escalation only moves up the chain from where the task started (DK-OS A4). [TESTE]"""

from __future__ import annotations

from pathlib import Path

import pytest

from dkd.agent.executor import ExecuteResult
from dkd.escalation import run_with_escalation
from dkd.router import RouteDecision
from dkd.tasks import Task
from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now
from tests._roster import roster, roster_raw


def _task(kind: str, marker: str | None = None) -> Task:
    return Task(task_id="T100", feature="x", kind=kind, phase_label="Phase 3",  # type: ignore[arg-type]
                parallelizable=False, description="Implement a thing", model_marker=marker)


def _result(alias: str, n: int) -> ExecuteResult:
    now = utc_now()
    rid = f"r{n}-{alias}"
    run = Run(run_id=rid, task_id="T100", feature="x",
              model=ModelRef(alias=alias, id=f"v/{alias}", provider="openrouter"),
              started_at=now, ended_at=now, turns=1, tool_calls=[], tokens=TokenUsage(),
              files_touched=[], gates=[], outcome="gate_failed")
    decision = RouteDecision(task_id="T100", alias=alias, predicate="kind",
                             matched_value=None, explanation="test")
    return ExecuteResult(run_id=rid, run=run, outcome="gate_failed", commit_sha=None,
                         impl_decision=decision, reviewer_decision=decision)


def _attempted(start: str, task: Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
               config=None):
    """Run escalation where every attempt fails; return (aliases tried, result)."""
    tried: list[str] = []

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        t = kwargs["task"]
        assert isinstance(t, Task)
        alias = start if not tried else t.model_marker
        assert alias is not None
        tried.append(alias)
        return _result(alias, len(tried))

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)
    result = run_with_escalation(task=task, config=config or roster(), repo_root=tmp_path,
                                 runs_dir=tmp_path / "runs", feature="x")
    return tried, result


def test_starting_at_the_chain_head_walks_the_rest(tmp_path, monkeypatch) -> None:
    tried, result = _attempted("sonnet", _task("code"), tmp_path, monkeypatch)
    assert tried == ["sonnet", "opus"]
    assert result.exhausted


def test_starting_at_the_top_never_steps_down(tmp_path, monkeypatch) -> None:
    """A code task allocate sent to opus used to retry on sonnet, the chain head."""
    tried, result = _attempted("opus", _task("code", marker="opus"), tmp_path, monkeypatch)
    assert tried == ["opus"]
    assert result.exhausted
    assert "top of escalation_chain.code" in (result.stopped_reason or "")


def test_starting_off_the_chain_does_not_escalate(tmp_path, monkeypatch) -> None:
    """flash is not on the code chain, so nothing on it is known to be above flash."""
    tried, result = _attempted("flash", _task("code", marker="flash"), tmp_path, monkeypatch)
    assert tried == ["flash"]
    assert "not in escalation_chain.code" in (result.stopped_reason or "")


def test_the_middle_of_a_longer_chain_only_goes_up(tmp_path, monkeypatch) -> None:
    raw = roster_raw()
    raw["escalation_chain"]["code"] = ["flash", "sonnet", "opus"]
    tried, _ = _attempted("sonnet", _task("code", marker="sonnet"), tmp_path, monkeypatch,
                          config=roster(raw))
    assert tried == ["sonnet", "opus"]


def test_a_kind_route_missing_from_its_chain_warns_at_load() -> None:
    raw = roster_raw()
    raw["escalation_chain"]["code"] = ["opus"]
    warnings = roster(raw).load_warnings
    assert any("by_task_kind['code'] = sonnet" in w and "escalation_chain.code" in w
               for w in warnings)
