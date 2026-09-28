"""Escalation only moves up the chain from where the task started (DK-OS A4). [TESTE]"""

from __future__ import annotations

from pathlib import Path

import pytest

from dkd.agent.executor import ExecuteResult
from dkd.escalation import EscalationResult, run_with_escalation
from dkd.router import RouteDecision
from dkd.tasks import Task
from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now
from tests.dkd._roster import roster, roster_raw


def _task(kind: str, marker: str | None = None, reviewer_marker: str | None = None) -> Task:
    return Task(task_id="T100", feature="x", kind=kind, phase_label="Phase 3",  # type: ignore[arg-type]
                parallelizable=False, description="Implement a thing", model_marker=marker,
                reviewer_marker=reviewer_marker)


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


def test_starting_off_the_chain_climbs_to_the_lowest_entry_above_it(tmp_path, monkeypatch) -> None:
    """#414: flash (the fast lane) is not on the code chain; the lowest chain entry ranked
    above it is sonnet (mid), then opus — the engine's rule too. It used to stop here."""
    tried, _ = _attempted("flash", _task("code", marker="flash"), tmp_path, monkeypatch)
    assert tried == ["flash", "sonnet", "opus"]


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


# --- Fix round 1: duplicate chain entries, [FAMLY]-emptied queues, and CLI walk paths ---


def test_a_duplicate_earlier_in_the_chain_does_not_reappear(tmp_path, monkeypatch) -> None:
    """[flash, sonnet, flash, opus] from sonnet must not retry on the earlier flash."""
    raw = roster_raw()
    raw["escalation_chain"]["code"] = ["flash", "sonnet", "flash", "opus"]
    tried, result = _attempted("sonnet", _task("code", marker="sonnet"), tmp_path, monkeypatch,
                               config=roster(raw))
    assert tried == ["sonnet", "opus"]
    assert result.exhausted


def test_a_duplicated_chain_alias_warns_at_load() -> None:
    raw = roster_raw()
    raw["escalation_chain"]["code"] = ["flash", "sonnet", "flash", "opus"]
    warnings = roster(raw).load_warnings
    assert any("escalation_chain.code" in w and "'flash'" in w and "more than once" in w
               for w in warnings)


def test_family_filtering_that_empties_the_queue_sets_a_reason(tmp_path, monkeypatch) -> None:
    """sonnet and opus are both family:anthropic; forcing the reviewer onto that same
    family leaves nothing above flash that [FAMLY] will allow, so the queue empties
    even though escalation_targets found candidates."""
    raw = roster_raw()
    raw["escalation_chain"]["code"] = ["flash", "sonnet", "opus"]
    task = _task("code", marker="flash", reviewer_marker="opus")
    tried, result = _attempted("flash", task, tmp_path, monkeypatch, config=roster(raw))
    assert tried == ["flash"]
    assert result.exhausted
    reason = result.stopped_reason or ""
    assert "escalation_chain.code" in reason and "reviewer's family" in reason


def test_run_one_inplace_prints_the_stopped_reason(tmp_path, monkeypatch) -> None:
    """The sequential walk path (dkd run --feature, non-[P] waves) must surface
    stopped_reason too, not just the single-task `dkd run <id>` path."""
    import io

    import dkd.cli as cli_mod
    from rich.console import Console as RichConsole

    buf = io.StringIO()
    monkeypatch.setattr(cli_mod, "console", RichConsole(file=buf, width=200))

    def fake_run_with_escalation(**kwargs: object) -> EscalationResult:
        task = kwargs["task"]
        assert isinstance(task, Task)
        result = _result("opus", 1)
        return EscalationResult(
            final=result, attempts=(result,), exhausted=True,
            stopped_reason=f"'opus' is already the top of escalation_chain.{task.kind}",
        )

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    cli_mod._run_one_inplace(
        _task("code", marker="opus"),
        repo_root=tmp_path,
        config=roster(),
        feature="x",
        runs_dir=tmp_path / "runs",
        principles=tmp_path / "principles.md",
        allow_self_review=False,
        no_commit=True,
    )
    assert "top of escalation_chain.code" in buf.getvalue()


def test_run_wave_parallel_prints_the_stopped_reason(tmp_path, monkeypatch) -> None:
    """The parallel walk path ([P] waves, per-task worktrees) must surface
    stopped_reason too."""
    import io
    import subprocess

    import dkd.cli as cli_mod
    from dkd.agent.scheduler import Wave
    from rich.console import Console as RichConsole

    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)

    buf = io.StringIO()
    monkeypatch.setattr(cli_mod, "console", RichConsole(file=buf, width=200))

    def fake_run_with_escalation(**kwargs: object) -> EscalationResult:
        task = kwargs["task"]
        assert isinstance(task, Task)
        result = _result("opus", 1)
        return EscalationResult(
            final=result, attempts=(result,), exhausted=True,
            stopped_reason=f"'opus' is already the top of escalation_chain.{task.kind}",
        )

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    wave = Wave(phase_label="Phase 3", tasks=(_task("code", marker="opus"),), parallel=True)
    cli_mod._run_wave_parallel(
        wave,
        repo_root=tmp_path,
        config=roster(),
        feature="x",
        runs_dir=tmp_path / "runs",
        principles=tmp_path / "principles.md",
        allow_self_review=False,
        no_commit=True,
    )
    assert "top of escalation_chain.code" in buf.getvalue()
