"""dkify #312 — a wave's bookkeeping `finally` must survive a SECOND SIGINT arriving
mid-flush, and a still-running worker must never merge after the wave it belongs to has
already been interrupted.

DK-OS-v3 repro: `kill -INT` reached both the `dkify distributor run` wrapper and its
`dkd run` child. The wrapper forwarded a second interrupt, which landed inside the wave's
bookkeeping `finally` — a merged task (T021) was left unticked, and an in-flight task
(T020) left an orphan registered worktree with no changes.

Fix round 1 tried to have the wave's `finally` reach into a still-running worker's
worktree from the main thread — a review with real-process evidence ruled that out: a
worker never gets its own KeyboardInterrupt (only the main thread does), so anything
still running when the wave's `finally` executes is, by definition, a LIVE thread that
could be touching that worktree at the same moment. Round 2 instead gives each worker a
`cancel` flag to check itself, right before its own merge-back, and moves orphan cleanup
to walk start (`prune_orphan_task_worktrees`, `tests/test_worktree.py`), where nothing of
this process's own is running yet.

Round 2 still set `cancel` too late to help the common case: `except KeyboardInterrupt`
sat OUTSIDE the `with ThreadPoolExecutor`, so it only ran once the pool's own
shutdown-wait had already finished waiting for every worker — by which point a
still-running one had already made its merge/no-merge decision, `cancel` or no `cancel`.
Only a SECOND Ctrl-C, landing during that wait itself, could still catch a worker in
time. Round 3 moves the `except` inside the `with`, wrapping just the `as_completed`
loop: `cancel` is now set the moment the main thread is interrupted, before the pool
starts waiting for anyone — so a SINGLE Ctrl-C is enough for every worker still running
at that point to see it by the time it checks. No network call is made.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest

import dkd.cli as cli_mod
from dkd.agent.executor import ExecuteResult
from dkd.agent.scheduler import Wave
from dkd.escalation import EscalationResult
from dkd.router import RouteDecision
from dkd.tasks import Task
from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now
from tests.dkd._roster import roster


def _task(task_id: str) -> Task:
    return Task(task_id=task_id, feature="x", kind="code", phase_label="Phase 1",  # type: ignore[arg-type]
                parallelizable=True, description="do a thing")


def _result(task_id: str, *, outcome: str, commit_sha: str | None = None) -> ExecuteResult:
    now = utc_now()
    run = Run(run_id=f"r-{task_id}", task_id=task_id, feature="x",
              model=ModelRef(alias="sonnet", id="v/sonnet", provider="openrouter"),
              started_at=now, ended_at=now, turns=1, tool_calls=[], tokens=TokenUsage(),
              files_touched=[], gates=[], outcome=outcome, commit_sha=commit_sha)
    decision = RouteDecision(task_id=task_id, alias="sonnet", predicate="kind",
                             matched_value=None, explanation="test")
    return ExecuteResult(run_id=run.run_id, run=run, outcome=outcome, commit_sha=commit_sha,
                         impl_decision=decision, reviewer_decision=decision)


def _gate_failed_result(task_id: str) -> ExecuteResult:
    """A cheap, non-`done` outcome: `_per_task` preserves and returns without any real
    git merge, so a fake `run_with_escalation` built on this never touches the network."""
    return _result(task_id, outcome="gate_failed")


def _escalation(res: ExecuteResult) -> EscalationResult:
    return EscalationResult(final=res, attempts=(), exhausted=True, stopped_reason=None)


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def _run_wave(repo: Path, task_id: str, **kw):
    wave = Wave(phase_label="Phase 1", tasks=(_task(task_id),), parallel=True)
    return cli_mod._run_wave_parallel(
        wave, repo_root=repo, config=roster(), feature="x",
        runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
        allow_self_review=False, no_commit=True, budget=None, **kw,
    )


# ---------- the wave's bookkeeping `finally` survives a second SIGINT ----------


def test_second_sigint_during_bookkeeping_flush_does_not_interrupt_it(tmp_path, monkeypatch):
    """Simulate the second Ctrl-C with a real `os.kill(os.getpid(), SIGINT)` fired from
    inside `_commit_wave_bookkeeping` itself — if the flush didn't ignore SIGINT first,
    this would raise KeyboardInterrupt right there and cut it short, exactly as #312
    describes."""
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: _escalation(_gate_failed_result(kw["task"].task_id)))

    calls: list[str] = []
    real_commit = cli_mod._commit_wave_bookkeeping

    def fake_commit(repo_root, feature, merged, *, tick=True):
        os.kill(os.getpid(), signal.SIGINT)  # the "second Ctrl-C", mid-flush
        calls.append("committed")
        return real_commit(repo_root, feature, merged, tick=tick)

    monkeypatch.setattr(cli_mod, "_commit_wave_bookkeeping", fake_commit)

    results = _run_wave(repo, "T900")

    assert calls == ["committed"]  # the flush ran to completion, no KeyboardInterrupt escaped
    assert len(results) == 1


def test_sigint_handler_restored_after_the_flush_completes(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: _escalation(_gate_failed_result(kw["task"].task_id)))

    prev_handler = signal.getsignal(signal.SIGINT)
    _run_wave(repo, "T901")

    assert signal.getsignal(signal.SIGINT) is prev_handler


def test_sigint_handler_restored_even_when_the_flush_itself_raises(tmp_path, monkeypatch):
    """The restore is in a nested `finally`, so it must run even if bookkeeping raises
    rather than merely warns."""
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: _escalation(_gate_failed_result(kw["task"].task_id)))
    monkeypatch.setattr(cli_mod, "_commit_wave_bookkeeping",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))

    prev_handler = signal.getsignal(signal.SIGINT)
    with pytest.raises(RuntimeError):
        _run_wave(repo, "T902")

    assert signal.getsignal(signal.SIGINT) is prev_handler


# ---------- the "finishing bookkeeping" message: only when an interrupt actually happened ----


def test_bookkeeping_message_is_silent_on_an_ordinary_wave(tmp_path, monkeypatch):
    """Printing "interrupt again..." after every routine wave would cry wolf; it must
    only show up once an interrupt has genuinely happened."""
    import io
    from rich.console import Console as RichConsole

    repo = _init_repo(tmp_path)
    buf = io.StringIO()
    monkeypatch.setattr(cli_mod, "console", RichConsole(file=buf, width=200))
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: _escalation(_gate_failed_result(kw["task"].task_id)))

    _run_wave(repo, "T903")

    assert "finishing bookkeeping" not in buf.getvalue()


def test_bookkeeping_message_uses_the_issues_wording_once_a_sigint_interrupts_the_wave(
    tmp_path, monkeypatch,
):
    import io
    from rich.console import Console as RichConsole

    repo = _init_repo(tmp_path)
    buf = io.StringIO()
    monkeypatch.setattr(cli_mod, "console", RichConsole(file=buf, width=200))

    def fake_run_with_escalation(**kw):
        os.kill(os.getpid(), signal.SIGINT)  # the first (and only) Ctrl-C of this test
        return _escalation(_gate_failed_result(kw["task"].task_id))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    with pytest.raises(KeyboardInterrupt):
        _run_wave(repo, "T904")

    assert "finishing bookkeeping… (Ctrl-C again after this completes)" in buf.getvalue()


# ---------- a still-running worker checks `cancel` itself, before its own merge-back ----------


def test_a_worker_skips_merge_and_preserves_its_own_worktree_once_the_wave_is_cancelled(
    tmp_path, monkeypatch,
):
    """Round-2 ruling: a worker never gets its own KeyboardInterrupt, so the wave's
    `finally` cannot safely reach into a still-running worker's worktree — the worker
    must notice the interrupt itself. Simulated here by having the fake agent set the
    SAME `cancel` event `_run_wave_parallel` was given (dependency-injected for exactly
    this), right as it finishes — standing in for "the wave was already unwinding from a
    SIGINT by the time this worker's agent call returned"."""
    repo = _init_repo(tmp_path)
    before_head = subprocess.run(["git", "rev-parse", "main"], cwd=repo,
                                 capture_output=True, text=True, check=True).stdout.strip()
    cancel = threading.Event()

    def fake_run_with_escalation(**kw):
        wt_path = kw["repo_root"]  # the task's own worktree, per `_per_task`
        (wt_path / "work.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=wt_path, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "task work"], cwd=wt_path, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt_path,
                             capture_output=True, text=True, check=True).stdout.strip()
        cancel.set()  # the wave was interrupted while this agent was "still running"
        return _escalation(_result(kw["task"].task_id, outcome="done", commit_sha=sha))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    results = _run_wave(repo, "T905", cancel=cancel)

    after_head = subprocess.run(["git", "rev-parse", "main"], cwd=repo,
                                capture_output=True, text=True, check=True).stdout.strip()
    assert after_head == before_head  # never merged after the cancel

    assert len(results) == 1
    target = repo / ".dk" / "telemetry" / "runs" / results[0].run_id / "rejected"
    assert target.exists()  # preserved instead — it had real, committed work
    status = subprocess.run(["git", "-C", str(target), "status", "--porcelain"],
                            capture_output=True, text=True)
    assert status.returncode == 0, status.stderr  # still a VALID worktree


def test_a_real_sigint_while_a_worker_is_in_flight_makes_it_abandon_instead_of_merging(
    tmp_path, monkeypatch,
):
    """I2, end to end with real signal timing (not the injected `cancel` used above): a
    SINGLE `os.kill(os.getpid(), SIGINT)`, fired while this wave's one task is still
    "running" its agent, must be enough — `cancel` needs to already be set by the time a
    still-in-flight worker checks it, which only holds if it is set INSIDE the thread
    pool's `with`, before its shutdown-wait, not after."""
    repo = _init_repo(tmp_path)
    before_head = subprocess.run(["git", "rev-parse", "main"], cwd=repo,
                                 capture_output=True, text=True, check=True).stdout.strip()
    started = threading.Event()
    release = threading.Event()

    def fake_run_with_escalation(**kw):
        wt_path = kw["repo_root"]
        (wt_path / "work.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=wt_path, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "task work"], cwd=wt_path, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt_path,
                             capture_output=True, text=True, check=True).stdout.strip()
        started.set()
        release.wait(timeout=5)  # "still running" until the single Ctrl-C below fires
        return _escalation(_result(kw["task"].task_id, outcome="done", commit_sha=sha))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    def fire_sigint() -> None:
        started.wait(timeout=5)
        time.sleep(0.2)  # make sure the main thread is genuinely blocked in as_completed
        os.kill(os.getpid(), signal.SIGINT)  # the ONE and only Ctrl-C of this test
        time.sleep(0.2)  # give the main thread time to set `cancel` before we release
        release.set()

    t = threading.Thread(target=fire_sigint)
    t.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            _run_wave(repo, "T907")
    finally:
        t.join(timeout=5)
        release.set()  # safety net if the thread above never got there

    after_head = subprocess.run(["git", "rev-parse", "main"], cwd=repo,
                                capture_output=True, text=True, check=True).stdout.strip()
    assert after_head == before_head  # never merged: one Ctrl-C was enough to stop it

    target = repo / ".dk" / "telemetry" / "runs" / "r-T907" / "rejected"
    assert target.exists()  # preserved instead — it had real, committed work
    status = subprocess.run(["git", "-C", str(target), "status", "--porcelain"],
                            capture_output=True, text=True)
    assert status.returncode == 0, status.stderr  # still a VALID worktree


def test_a_worker_merges_normally_when_the_wave_was_never_cancelled(tmp_path, monkeypatch):
    """Sanity check for the same seam: with `cancel` never set, the existing merge path
    is unaffected."""
    repo = _init_repo(tmp_path)

    def fake_run_with_escalation(**kw):
        wt_path = kw["repo_root"]
        (wt_path / "work.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=wt_path, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "task work"], cwd=wt_path, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt_path,
                             capture_output=True, text=True, check=True).stdout.strip()
        return _escalation(_result(kw["task"].task_id, outcome="done", commit_sha=sha))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    results = _run_wave(repo, "T906")

    assert results[0].outcome == "done"
    assert (repo / "work.py").exists()  # landed on main


# ---------- round 4, Minor 1: a raising task is recorded under its REAL run id ----------


def test_a_task_that_raises_is_preserved_under_the_executors_real_run_id(tmp_path, monkeypatch):
    """`_per_task`'s `except` used to preserve under the branch's placeholder id, which no
    ledger row carries — `record_retained` found nothing and `recover` never saw it. The
    executor records its real run id in the worktree's admin dir as soon as it has one."""
    import dkd.agent.executor as executor
    from dkd.git.worktree import record_worktree_run_id

    repo = _init_repo(tmp_path)
    recorded: list[tuple] = []
    monkeypatch.setattr(executor, "record_retained",
                        lambda root, rid, *, worktree, branch, task_id=None:
                        recorded.append((rid, task_id)))

    def explode(**kw):
        wt = kw["repo_root"]
        record_worktree_run_id(wt, "REAL-EXEC-RUN")
        (wt / "half.py").write_text("x = 1\n")
        raise RuntimeError("agent crashed")

    monkeypatch.setattr("dkd.escalation.run_with_escalation", explode)

    with pytest.raises(RuntimeError, match="agent crashed"):
        _run_wave(repo, "T950")

    assert recorded == [("REAL-EXEC-RUN", "T950")]
    assert (repo / ".dk" / "telemetry" / "runs" / "REAL-EXEC-RUN" / "rejected" / "half.py").exists()


def test_a_task_that_raises_before_any_run_exists_is_recorded_under_its_task_id(
    tmp_path, monkeypatch
):
    import dkd.agent.executor as executor

    repo = _init_repo(tmp_path)
    recorded: list[tuple] = []
    monkeypatch.setattr(executor, "record_retained",
                        lambda root, rid, *, worktree, branch, task_id=None:
                        recorded.append((rid, task_id)))

    def explode(**kw):
        (kw["repo_root"] / "half.py").write_text("x = 1\n")
        raise RuntimeError("died before the executor ran")

    monkeypatch.setattr("dkd.escalation.run_with_escalation", explode)

    with pytest.raises(RuntimeError):
        _run_wave(repo, "T951")

    assert recorded == [("T951", "T951")]


def test_one_sigint_stops_a_workers_agent_instead_of_waiting_for_it(tmp_path, monkeypatch):
    """dkify #349 fix round 1. An agent runs in its own session, so the terminal's Ctrl-C
    no longer reaches it, and a worker thread never gets KeyboardInterrupt. The main
    thread's interrupt path must stop it, or the pool's shutdown-wait blocks until the
    agent finishes on its own — minutes for a real wave."""
    import sys

    agent_process = pytest.importorskip("dkify.runtime.agent_process")
    repo = _init_repo(tmp_path)
    started = threading.Event()
    exits = []

    def fake_run_with_escalation(**kw):
        def spawned():
            while not agent_process.live():
                time.sleep(0.01)
            started.set()
        threading.Thread(target=spawned, daemon=True).start()
        exits.append(agent_process.run([sys.executable, "-c", "import time; time.sleep(60)"]))
        return _escalation(_result(kw["task"].task_id, outcome="interrupted"))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_run_with_escalation)

    def fire_sigint() -> None:
        started.wait(timeout=10)
        time.sleep(0.2)
        os.kill(os.getpid(), signal.SIGINT)  # ONE Ctrl-C

    t = threading.Thread(target=fire_sigint)
    t.start()
    begun = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            _run_wave(repo, "T908")
    finally:
        t.join(timeout=10)
    took = time.monotonic() - begun
    assert took < 10, f"the wave waited {took:.1f}s for its agent"
    assert exits and exits[0].cancelled
    assert not agent_process.live()
    # Nothing is refused after the wave has unwound.
    assert not agent_process.run([sys.executable, "-c", "pass"]).cancelled


# ---------- the start-block is lifted only once the pool has drained (#349, Bugbot) ----------


def _count_allow(monkeypatch) -> list[int]:
    calls: list[int] = []
    monkeypatch.setattr(cli_mod, "_allow_agents", lambda: calls.append(1))
    monkeypatch.setattr(cli_mod, "_stop_agents", lambda: None)
    return calls


def test_a_second_ctrl_c_during_the_pool_drain_keeps_new_agents_refused(tmp_path, monkeypatch):
    """A second Ctrl-C that aborts the pool's shutdown-wait must not lift the start-block
    while workers may still be queued or escalating — they would start an agent the stop
    was meant to refuse, and the process would wait on it again."""
    import concurrent.futures as cf
    import pytest

    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: _escalation(_gate_failed_result(kw["task"].task_id)))
    allowed = _count_allow(monkeypatch)

    class _AbortedDrain(cf.ThreadPoolExecutor):
        def shutdown(self, wait=True, **kw):
            super().shutdown(wait=True, **kw)
            raise KeyboardInterrupt  # the second Ctrl-C, landing in the drain

    monkeypatch.setattr(cli_mod, "ThreadPoolExecutor", _AbortedDrain)
    with pytest.raises(KeyboardInterrupt):
        _run_wave(repo, "T001")
    assert allowed == []


def test_an_ordinary_wave_lifts_the_start_block(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.run_with_escalation",
                        lambda **kw: _escalation(_gate_failed_result(kw["task"].task_id)))
    allowed = _count_allow(monkeypatch)
    _run_wave(repo, "T001")
    assert allowed == [1]
