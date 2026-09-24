"""dkify #312 — a wave's bookkeeping `finally` (ticks + blockers commit, plus in-flight
worktree cleanup) must survive a SECOND SIGINT arriving mid-flush, and clean up whatever
in-flight worktree an interrupted wave leaves behind.

DK-OS-v3 repro: `kill -INT` reached both the `dkify distributor run` wrapper and its
`dkd run` child. The wrapper forwarded a second interrupt, which landed inside the wave's
bookkeeping `finally` — a merged task (T021) was left unticked, and an in-flight task
(T020) left an orphan registered worktree with no changes. No network call is made.
"""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

import pytest

import dkd.cli as cli_mod
from dkd.agent.executor import ExecuteResult
from dkd.agent.scheduler import Wave
from dkd.escalation import EscalationResult
from dkd.git.worktree import create_worktree
from dkd.router import RouteDecision
from dkd.tasks import Task
from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now
from tests._roster import roster


def _task(task_id: str) -> Task:
    return Task(task_id=task_id, feature="x", kind="code", phase_label="Phase 1",  # type: ignore[arg-type]
                parallelizable=True, description="do a thing")


def _gate_failed_result(task_id: str) -> ExecuteResult:
    """A cheap, non-`done` outcome: `_per_task` preserves and returns without any real
    git merge, so the fake `run_with_escalation` below never touches the network."""
    now = utc_now()
    run = Run(run_id=f"r-{task_id}", task_id=task_id, feature="x",
              model=ModelRef(alias="sonnet", id="v/sonnet", provider="openrouter"),
              started_at=now, ended_at=now, turns=1, tool_calls=[], tokens=TokenUsage(),
              files_touched=[], gates=[], outcome="gate_failed")
    decision = RouteDecision(task_id=task_id, alias="sonnet", predicate="kind",
                             matched_value=None, explanation="test")
    return ExecuteResult(run_id=run.run_id, run=run, outcome="gate_failed", commit_sha=None,
                         impl_decision=decision, reviewer_decision=decision)


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


# ---------- the wave's bookkeeping `finally` survives a second SIGINT ----------


def test_second_sigint_during_bookkeeping_flush_does_not_interrupt_it(tmp_path, monkeypatch):
    """Simulate the second Ctrl-C with a real `os.kill(os.getpid(), SIGINT)` fired from
    inside `_commit_wave_bookkeeping` itself — if the flush didn't ignore SIGINT first,
    this would raise KeyboardInterrupt right there and cut it short, exactly as #312
    describes."""
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: EscalationResult(final=_gate_failed_result(kw["task"].task_id),
                                                       attempts=(), exhausted=True,
                                                       stopped_reason=None))

    calls: list[str] = []
    real_commit = cli_mod._commit_wave_bookkeeping

    def fake_commit(repo_root, feature, merged, *, tick=True):
        os.kill(os.getpid(), signal.SIGINT)  # the "second Ctrl-C", mid-flush
        calls.append("committed")
        return real_commit(repo_root, feature, merged, tick=tick)

    monkeypatch.setattr(cli_mod, "_commit_wave_bookkeeping", fake_commit)

    wave = Wave(phase_label="Phase 1", tasks=(_task("T900"),), parallel=True)
    results = cli_mod._run_wave_parallel(
        wave, repo_root=repo, config=roster(), feature="x",
        runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
        allow_self_review=False, no_commit=True, budget=None,
    )

    assert calls == ["committed"]  # the flush ran to completion, no KeyboardInterrupt escaped
    assert len(results) == 1


def test_sigint_handler_restored_after_the_flush_completes(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: EscalationResult(final=_gate_failed_result(kw["task"].task_id),
                                                       attempts=(), exhausted=True,
                                                       stopped_reason=None))

    prev_handler = signal.getsignal(signal.SIGINT)
    wave = Wave(phase_label="Phase 1", tasks=(_task("T901"),), parallel=True)
    cli_mod._run_wave_parallel(
        wave, repo_root=repo, config=roster(), feature="x",
        runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
        allow_self_review=False, no_commit=True, budget=None,
    )

    assert signal.getsignal(signal.SIGINT) is prev_handler


def test_sigint_handler_restored_even_when_the_flush_itself_raises(tmp_path, monkeypatch):
    """The restore is in a nested `finally`, so it must run even if bookkeeping (or the
    in-flight cleanup) raises rather than merely warns."""
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: EscalationResult(final=_gate_failed_result(kw["task"].task_id),
                                                       attempts=(), exhausted=True,
                                                       stopped_reason=None))
    monkeypatch.setattr(cli_mod, "_commit_wave_bookkeeping",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))

    prev_handler = signal.getsignal(signal.SIGINT)
    wave = Wave(phase_label="Phase 1", tasks=(_task("T902"),), parallel=True)
    with pytest.raises(RuntimeError):
        cli_mod._run_wave_parallel(
            wave, repo_root=repo, config=roster(), feature="x",
            runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
            allow_self_review=False, no_commit=True, budget=None,
        )

    assert signal.getsignal(signal.SIGINT) is prev_handler


# ---------- an in-flight task's worktree, abandoned by an interrupted wave ----------


def test_cleanup_inflight_worktree_discards_it_when_there_are_no_changes(tmp_path):
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-inflight-1")

    preserved: list[str] = []
    cli_mod._cleanup_inflight_worktree(repo, "rid-inflight-1", wt,
                                       preserve=lambda w, rid: preserved.append(rid))

    assert preserved == []  # never called: nothing was worth preserving
    assert not wt.path.exists()
    branches = subprocess.run(["git", "branch", "--list", wt.branch], cwd=repo,
                              capture_output=True, text=True, check=True).stdout
    assert branches.strip() == ""


def test_cleanup_inflight_worktree_preserves_it_and_keeps_it_valid_when_there_are_changes(
    tmp_path,
) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-inflight-2")
    (wt.path / "work.py").write_text("x = 1\n", encoding="utf-8")

    from dkd.git.worktree import preserve_rejected

    preserved: list[str] = []

    def preserve(w, run_id: str) -> None:
        preserved.append(run_id)
        preserve_rejected(repo, w, run_id)

    cli_mod._cleanup_inflight_worktree(repo, "rid-inflight-2", wt, preserve=preserve)

    assert preserved == ["rid-inflight-2"]
    target = repo / ".dk" / "telemetry" / "runs" / "rid-inflight-2" / "rejected"
    assert target.exists()
    status = subprocess.run(["git", "-C", str(target), "status", "--porcelain"],
                            capture_output=True, text=True)
    assert status.returncode == 0, status.stderr  # still a VALID worktree
    names = subprocess.run(["git", "-C", str(target), "show", "--name-only", "--format=",
                            wt.branch], capture_output=True, text=True, check=True).stdout
    assert "work.py" in names.split()


def test_cleanup_inflight_worktree_never_raises_when_cleanup_fails(tmp_path):
    """This runs from the wave's bookkeeping `finally`, possibly with a second interrupt
    already pending — it must warn, not crash, even if the underlying git op fails."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-inflight-3")

    def boom(w, run_id: str) -> None:
        raise RuntimeError("preserve blew up")

    (wt.path / "work.py").write_text("x = 1\n", encoding="utf-8")  # has_changes -> preserve()
    cli_mod._cleanup_inflight_worktree(repo, "rid-inflight-3", wt, preserve=boom)  # must not raise
