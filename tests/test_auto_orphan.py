"""#349: `dkify auto run` must never die silently, leave an open record, or orphan its agent.

The reported run exited during dk-plan with nothing on stdout or stderr. Its `claude -p`
child kept writing into the feature directory for ten more minutes under ppid 1, and the
dk-plan record stayed `no_result` with `ended_at=null`. These tests use a stub `claude`
that only sleeps, so nothing here spends anything.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger
from dkify.pipeline import run_pipeline
from tests.test_auto_pipeline import FakeInvoker

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    work = tmp_path / "project"
    work.mkdir()
    subprocess.run(["git", "init", str(work)], capture_output=True)
    monkeypatch.chdir(work)
    assert runner.invoke(
        app, ["init", "auto", "--ai", "claude", "--no-git", "--profile", "dev"]
    ).exit_code == 0
    return work


def _stub_claude(tmp_path: Path) -> Path:
    """A `claude` that records its pid and sleeps, the way a long dk-plan looks from outside."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "claude"
    # `--version` is answered first, like a real CLI, and records no pid: the headless floor
    # (DKOSPLAT-83) asks before every launch, and these runs happen in a child process that
    # the conftest's in-process stand-in for that probe does not reach.
    stub.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, signal, sys, time\n"
        "if sys.argv[1:] == ['--version']:\n"
        "    print('2.1.221 (Claude Code)')\n"
        "    sys.exit(0)\n"
        "if os.environ.get('DK_TEST_IGNORE_TERM'):\n"
        "    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "with pathlib.Path(os.environ['DK_TEST_AGENT_PIDS']).open('a') as f:\n"
        "    f.write(f'{os.getpid()}\\n')\n"
        "time.sleep(120)\n"
    )
    stub.chmod(0o755)
    return bindir


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers kill(0) until its parent reaps it; it is not running.
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
    return bool(state.strip()) and not state.strip().startswith("Z")


def _wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def _agent_pid(pids: Path) -> int:
    assert _wait_until(lambda: pids.exists() and pids.read_text().strip(), 60), "the stub agent never started"
    return int(pids.read_text().split()[0])


def _records(project: Path) -> tuple[dict, list[dict]]:
    ledger = Ledger(project)
    parent = ledger.latest(command="dk-auto")
    assert parent is not None
    parent = ledger.load(parent["run_id"])
    children = [ledger.load(row["run_id"]) for row in ledger.children(parent["run_id"])]
    return parent, children


def _launch(project: Path, tmp_path: Path, **extra_env) -> tuple[subprocess.Popen, Path]:
    bindir = _stub_claude(tmp_path)
    pids = tmp_path / "agent.pids"
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
           "DK_TEST_AGENT_PIDS": str(pids), "COLUMNS": "200", **extra_env}
    # Its own session, like a background launcher's child: a signal sent to the parent's
    # pid reaches the parent only, which is the #349 shape. SIGINT is reset to its default
    # so Python installs KeyboardInterrupt even under a runner that ignores it.
    parent = subprocess.Popen(
        [sys.executable, "-m", "dkify", "auto", "run", "--agent", "claude", "A brief"],
        cwd=project, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, start_new_session=True,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    return parent, pids


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_a_signalled_parent_says_so_closes_its_records_and_leaves_no_orphan(project, tmp_path, sig):
    parent, pids = _launch(project, tmp_path)
    try:
        agent = _agent_pid(pids)
        parent.send_signal(sig)
        _out, err = parent.communicate(timeout=60)
    finally:
        if parent.poll() is None:
            parent.kill()
    assert parent.returncode == 128 + sig
    assert err.strip(), "the parent exited without a word on stderr"
    assert sig.name in err or "interrupt" in err.lower()
    assert _wait_until(lambda: not _alive(agent), 15), "the agent outlived its pipeline"

    record, children = _records(project)
    assert record["ended_at"] is not None
    assert record["outcome"] == "interrupted"
    assert record["error"]
    [child] = children
    assert child["command"] == "dk-specify"
    assert child["ended_at"] is not None
    assert child["outcome"] == "interrupted"
    assert child["error"]


def test_an_agent_that_ignores_sigterm_is_killed_after_the_grace_period(project, tmp_path):
    parent, pids = _launch(project, tmp_path, DK_TEST_IGNORE_TERM="1")
    try:
        agent = _agent_pid(pids)
        parent.send_signal(signal.SIGTERM)
        parent.communicate(timeout=60)
    finally:
        if parent.poll() is None:
            parent.kill()
    assert parent.returncode == 128 + signal.SIGTERM
    assert _wait_until(lambda: not _alive(agent), 5)


def test_a_second_ctrl_c_skips_the_grace_period(project, tmp_path):
    """#312/#324: a deliberate double interrupt still means "now"."""
    parent, pids = _launch(project, tmp_path, DK_TEST_IGNORE_TERM="1")
    try:
        agent = _agent_pid(pids)
        parent.send_signal(signal.SIGINT)
        time.sleep(0.5)
        started = time.monotonic()
        parent.send_signal(signal.SIGINT)
        _out, err = parent.communicate(timeout=60)
        took = time.monotonic() - started
    finally:
        if parent.poll() is None:
            parent.kill()
    assert took < 3, f"the second Ctrl-C waited out the grace period ({took:.1f}s)"
    assert parent.returncode == 128 + signal.SIGINT
    assert "SIGINT" in err
    assert _wait_until(lambda: not _alive(agent), 5)
    _record, [child] = _records(project)
    assert child["outcome"] == "interrupted" and child["ended_at"] is not None


def test_a_killed_parent_still_takes_its_agent_down(project, tmp_path):
    """SIGKILL runs no handler at all, so a watchdog outside the parent has to do it."""
    parent, pids = _launch(project, tmp_path)
    try:
        agent = _agent_pid(pids)
        parent.kill()
        parent.wait(timeout=30)
    finally:
        if parent.poll() is None:
            parent.kill()
    assert _wait_until(lambda: not _alive(agent), 20), "the agent outlived a SIGKILLed pipeline"


def test_an_exception_mid_phase_is_reported_recorded_and_reaps_the_agent(project, tmp_path, monkeypatch):
    bindir = _stub_claude(tmp_path)
    pids = tmp_path / "agent.pids"
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("DK_TEST_AGENT_PIDS", str(pids))
    real = subprocess.Popen.communicate
    seen: list[int] = []

    def failing(self, *args, **kwargs):
        if Path(str(self.args[0])).name == "claude":
            seen.append(_agent_pid(pids))
            raise RuntimeError("wait failed: boom")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", failing)
    # With an idle limit armed (#373) the wait is `_watch_idle`, not `communicate`.
    from dkify.runtime import agent_process

    def failing_watch(proc, *args, **kwargs):
        seen.append(_agent_pid(pids))
        raise RuntimeError("wait failed: boom")

    monkeypatch.setattr(agent_process, "_watch_idle", failing_watch)
    result = runner.invoke(app, ["auto", "run", "--agent", "claude", "A brief"])

    assert result.exit_code == 1
    assert "boom" in result.stderr
    assert seen and _wait_until(lambda: not _alive(seen[0]), 15)
    record, children = _records(project)
    assert record["ended_at"] is not None and record["outcome"] != "no_result"
    [child] = children
    assert child["ended_at"] is not None
    assert child["outcome"] == "model_error"
    assert "boom" in child["error"]


def test_an_escaping_error_closes_the_pipeline_and_prints_a_line(project, monkeypatch):
    """An error outside any invocation (here, the checkpoint commit's caller) still ends
    in a terminal parent record and a stderr line, not a bare exit."""
    def broken(*args, **kwargs):
        raise OSError("ledger disk vanished")
    monkeypatch.setattr("dkify.pipeline.auto.project_memory", broken)
    monkeypatch.setattr("dkify.auto_cli.run_pipeline",
                        lambda *a, **k: run_pipeline(*a, **{**k, "invoke": FakeInvoker()}))
    result = runner.invoke(app, ["auto", "run", "--agent", "claude", "A brief"])
    assert result.exit_code == 1
    assert "ledger disk vanished" in result.stderr
    record, _children = _records(project)
    assert record["ended_at"] is not None
    assert record["outcome"] == "failed"
    assert "ledger disk vanished" in record["error"]


def test_an_invocation_that_raises_is_a_failed_attempt_and_retry_honours_it(project):
    """dk-plan declares `on_fail: retry`. A raising attempt is a failed attempt, recorded
    as such, and the retry runs; the pipeline does not die with it."""
    class RaisesOnce(FakeInvoker):
        raised = False

        def __call__(self, agent, command, **kwargs):
            if command == "dk-plan" and not self.raised:
                self.raised = True
                self.calls.append((command, kwargs.get("arguments", "")))
                raise RuntimeError("agent pipe broke")
            return super().__call__(agent, command, **kwargs)

    inv = RaisesOnce()
    _rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    plan = [o for o in outcomes if o.phase.command == "dk-plan"][0]
    assert [c for c, _ in inv.calls].count("dk-plan") == 2
    assert plan.status == "done"
    _parent, children = _records(project)
    attempts = [c for c in children if c["command"] == "dk-plan"]
    assert len(attempts) == 2
    assert attempts[0]["outcome"] == "model_error"
    assert attempts[0]["ended_at"] is not None
    assert "agent pipe broke" in attempts[0]["error"]


def test_an_interrupted_pipeline_closes_its_parent_record(project):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b.md", invoke=interrupted)
    record, _children = _records(project)
    assert record["ended_at"] is not None
    assert record["outcome"] == "interrupted"


# ---------- fix round 1: agents in worker threads (dkd waves, swarm lanes) ----------
#
# Only the main thread gets KeyboardInterrupt, and an agent in its own session no longer
# gets the terminal's SIGINT. So the main thread's interrupt path has to stop every live
# agent itself, or a pool's shutdown-wait blocks until each one finishes on its own.

_SWARM = r"""
import os, sys
from pathlib import Path
from dkify.pipeline.swarm import run_swarm
root = Path(sys.argv[1])
os.chdir(root)
run_swarm(root, agent="claude", feature="001-x", max_workers=2, no_review=True)
"""


def _swarm_project(project: Path) -> None:
    from tests.test_implement_engine import _gates
    feature = project / ".dk" / "specs" / "001-x"
    feature.mkdir(parents=True, exist_ok=True)
    (feature / "tasks.md").write_text("- [ ] T001 One — `src/a.txt`\n- [ ] T002 Two — `src/b.txt`\n")
    (feature / "spec.md").write_text("# Feature\n## Clarifications\nAccepted.\n")
    (feature / "plan.md").write_text("# Plan\nWrite both files.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _gates(project, "true")
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=project, capture_output=True)
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=project, capture_output=True)


def test_one_sigint_stops_agents_running_in_swarm_worker_threads(project, tmp_path):
    _swarm_project(project)
    bindir = _stub_claude(tmp_path)
    pids = tmp_path / "agent.pids"
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
           "DK_TEST_AGENT_PIDS": str(pids)}
    parent = subprocess.Popen(
        [sys.executable, "-c", _SWARM, str(project)], cwd=project, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=True, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    try:
        assert _wait_until(lambda: pids.exists() and len(pids.read_text().split()) == 2, 60), \
            "both lanes' agents never started"
        agents = [int(p) for p in pids.read_text().split()]
        started = time.monotonic()
        parent.send_signal(signal.SIGINT)
        parent.communicate(timeout=60)
        took = time.monotonic() - started
    finally:
        if parent.poll() is None:
            parent.kill()
    assert took < 10, f"one Ctrl-C took {took:.1f}s: the pool waited for its agents"
    assert all(_wait_until(lambda p=p: not _alive(p), 5) for p in agents)
    # Each lane's records live in its own worktree's ledger, not the project's, so the
    # project index alone would make these assertions pass vacuously: read every
    # dk-implement task record written anywhere under the project.
    import json as _json
    records = []
    for path in project.rglob("run.json"):
        try:
            record = _json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if record.get("command") in ("dk-implement", "dk.implement") and record.get("kind") == "task":
            records.append(record)
    assert len(records) >= 2, f"expected both lanes' task records, found {len(records)}"
    for record in records:
        assert record.get("ended_at") is not None
        assert record.get("outcome") == "interrupted"


def test_terminate_all_stops_every_live_agent_and_refuses_new_ones_until_released(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from dkify.runtime import agent_process

    script = [sys.executable, "-c", "import time; time.sleep(60)"]
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(agent_process.run, script) for _ in range(2)]
        assert _wait_until(lambda: len(agent_process.live()) == 2, 10)
        started = time.monotonic()
        agent_process.terminate_all()
        results = [f.result(timeout=10) for f in futures]
        assert time.monotonic() - started < 3
    assert all(r.cancelled and r.returncode != 0 for r in results)
    try:
        refused = agent_process.run(script)
        assert refused.cancelled and not agent_process.live()
    finally:
        agent_process.release()
    assert not agent_process.run([sys.executable, "-c", "pass"]).cancelled


def test_the_closing_record_survives_a_second_signal(project, monkeypatch):
    """A second SIGTERM while the stopped pipeline writes its closing record must not leave
    the record open: the write runs with TERM, HUP and INT ignored, then restores them."""
    from dkify.ledger.store import Ledger as StoreLedger
    real_save = StoreLedger.save
    seen = []

    def save(self, run, *args, **kwargs):
        if getattr(run, "ended_at", None) is not None and run.command == "dk-auto":
            seen.append({s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)})
            os.kill(os.getpid(), signal.SIGTERM)
        return real_save(self, run, *args, **kwargs)

    monkeypatch.setattr(StoreLedger, "save", save)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt()
    before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b.md", invoke=interrupted)
    assert seen and all(h is signal.SIG_IGN for h in seen[0].values())
    assert {s: signal.getsignal(s) for s in before} == before
    record, _children = _records(project)
    assert record["ended_at"] is not None and record["outcome"] == "interrupted"


def test_failed_phase_details_stay_on_stdout_and_stderr_names_the_reason(monkeypatch):
    from dkify.pipeline.auto import Phase, PhaseOutcome
    monkeypatch.setattr("dkify.auto_cli._root", lambda: Path.cwd())
    monkeypatch.setattr("dkify.auto_cli.run_pipeline", lambda *a, **k: (
        "pid", [PhaseOutcome(Phase("dk-plan"), "rid", "failed", "the plan detail")]))
    result = runner.invoke(app, ["auto", "run", "--agent", "claude", "b"])
    assert result.exit_code == 1
    assert "dk-plan: the plan detail" in result.stdout
    # stderr carries only the one-line reason, not the table or its detail lines.
    assert result.stderr.strip().splitlines() == ["dkify auto: failed: dk-plan: the plan detail"]


# ---------- fix round 2 (Bugbot on PR #363) ----------

def test_an_interrupt_right_after_the_parent_is_written_still_closes_it(project, monkeypatch):
    """The parent is on disk before the input snapshot, the git probe and the atomic
    write; a signal in that window must still close it, not leave it resumable-looking."""
    from dkify.pipeline import gitops

    def interrupted_probe(*_a, **_k):
        raise KeyboardInterrupt()
    monkeypatch.setattr(gitops, "current_branch", interrupted_probe)
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b.md", invoke=FakeInvoker())
    record, children = _records(project)
    assert children == []
    assert record["ended_at"] is not None
    assert record["outcome"] == "interrupted"


def test_a_stopped_resume_records_its_own_stop_on_the_parent(project):
    """A first run that closed its parent must not make a later resume's stop invisible."""
    first = FakeInvoker(outcomes={"dk-plan": ["failed", "failed"]})
    rid, _ = run_pipeline(project, agent="claude", brief="b.md", invoke=first)
    closed = Ledger(project).load(rid)
    assert closed["ended_at"] is not None

    seen_open = []

    class StopsInPlan(FakeInvoker):
        def __call__(self, agent, command, **kwargs):
            if command == "dk-plan":
                seen_open.append(Ledger(kwargs["project_root"]).load(rid)["ended_at"])
                raise KeyboardInterrupt()
            return super().__call__(agent, command, **kwargs)

    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", resume_run_id=rid, invoke=StopsInPlan())
    assert seen_open == [None], "a running resume must not read as ended"
    record = Ledger(project).load(rid)
    assert record["ended_at"] is not None and record["ended_at"] > closed["ended_at"]
    assert record["outcome"] == "interrupted"
    assert record["error"] == "interrupted by SIGINT"
    assert any(b.startswith("dk-plan: interrupted by SIGINT") for b in record["blockers"])


@pytest.mark.parametrize("second", [signal.SIGINT, signal.SIGTERM])
def test_a_second_signal_during_the_whole_close_cannot_skip_it(project, monkeypatch, second):
    """Load, rebuild and save are one shielded close; a second signal anywhere in it is
    ignored, and the handlers are restored afterwards."""
    from dkify.ledger.store import Ledger as StoreLedger
    real_load = StoreLedger.load
    stopping = []

    def load(self, run_id):
        if stopping and stopping[0] == run_id:
            stopping.clear()
            os.kill(os.getpid(), second)
        return real_load(self, run_id)

    monkeypatch.setattr(StoreLedger, "load", load)

    def interrupted(agent, command, *, project_root, parent_run_id=None, **kwargs):
        stopping.append(parent_run_id)
        raise KeyboardInterrupt()
    before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b.md", invoke=interrupted)
    assert not stopping, "the close never reloaded the parent"
    assert {s: signal.getsignal(s) for s in before} == before
    record, _children = _records(project)
    assert record["ended_at"] is not None and record["outcome"] == "interrupted"


def test_a_cancelled_agent_is_interrupted_even_when_its_output_cannot_be_parsed(project, monkeypatch):
    from dkify.agents import INTEGRATIONS
    from dkify.runtime import agent_process, invoke

    monkeypatch.setattr(agent_process, "run", lambda *a, **k: agent_process.AgentExit(
        "not json {", "", -signal.SIGTERM, True))

    def unparseable(self, *args, **kwargs):
        raise ValueError("envelope is garbage")
    monkeypatch.setattr(INTEGRATIONS["claude"], "parse_envelope", unparseable)
    monkeypatch.setattr(invoke, "read_result", lambda *a, **k: (_ for _ in ()).throw(OSError("unreadable")))

    done = invoke.run_headless("claude", "dk-plan", project_root=project)
    assert done.run.outcome == "interrupted"
    stored = Ledger(project).load(done.run.run_id)
    assert stored["outcome"] == "interrupted" and stored["ended_at"] is not None
    assert "interrupted" in stored["error"]


# ---------- fix round 3: a refused resume leaves the parent exactly as it was ----------

def _parent_in_state(project: Path, state: str, scenario: str) -> str:
    """A dk-auto parent already closed as `state`, set up for a resume `scenario` refuses."""
    import json
    from datetime import timedelta
    from dkify.ledger import Run, make_run_id, utc_now

    ledger = Ledger(project)
    rid = make_run_id("dk-auto", "claude")
    ended = utc_now() - timedelta(hours=1)
    ledger.save(Run(run_id=rid, command="dk-auto", agent="claude", started_at=ended - timedelta(minutes=5),
                    ended_at=ended, outcome=state,
                    error=None if state == "done" else f"earlier stop: {state}",
                    blockers=[] if state == "done" else [f"dk-plan: {state}"]))
    if scenario == "unacknowledged_specify":
        ledger.save(Run(run_id=make_run_id("dk-specify", "claude"), command="dk-specify", agent="claude",
                        parent_run_id=rid, started_at=ended, ended_at=ended, outcome="failed",
                        error="scripted failure"))
        (ledger.run_dir(rid) / "pipeline-input.json").write_text(json.dumps({
            "schema": "dk.auto.input.v1", "brief": "b.md",
            "before_specify": {"branch": "somewhere-else", "features": ["gone"]}}))
    elif scenario == "bad_answer":
        (ledger.run_dir(rid) / "pipeline-input.json").write_text(json.dumps({
            "schema": "dk.auto.input.v1", "brief": "b.md", "before_specify": None}))
    return rid


@pytest.mark.parametrize("state", ["done", "blocked", "interrupted"])
@pytest.mark.parametrize("scenario", ["bad_answer", "unacknowledged_specify", "missing_brief"])
def test_a_refused_resume_leaves_the_parent_exactly_as_it_was(project, state, scenario):
    from dkify.pipeline import PipelineError
    rid = _parent_in_state(project, state, scenario)
    before = Ledger(project).load(rid)
    never = FakeInvoker()
    with pytest.raises(PipelineError):
        run_pipeline(project, agent="claude", resume_run_id=rid, invoke=never,
                     answer="an answer nobody asked for" if scenario == "bad_answer" else "")
    assert never.calls == []
    after = Ledger(project).load(rid)
    for key in ("outcome", "ended_at", "error", "blockers"):
        assert after[key] == before[key], key


def test_a_resume_that_stops_after_running_a_phase_records_its_own_stop(project, monkeypatch):
    """Once this resume has run a phase, it owns the parent: a later escaping error is
    its stop, recorded over the earlier run's."""
    first = FakeInvoker(outcomes={"dk-plan": ["failed", "failed"]})
    rid, _ = run_pipeline(project, agent="claude", brief="b.md", invoke=first)
    closed = Ledger(project).load(rid)

    def broken(*args, **kwargs):
        raise OSError("memory write failed after dk-plan ran")
    monkeypatch.setattr("dkify.pipeline.auto.project_memory", broken)
    resumed = FakeInvoker()
    with pytest.raises(OSError):
        run_pipeline(project, agent="claude", resume_run_id=rid, invoke=resumed)
    assert [c for c, _ in resumed.calls] == ["dk-plan"]
    record = Ledger(project).load(rid)
    assert record["ended_at"] > closed["ended_at"]
    assert record["outcome"] == "failed" and "memory write failed" in record["error"]


# ---------- fix round 4 (Bugbot on PR #363): three signal-timing windows ----------

@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
@pytest.mark.parametrize("scripted", ["finishes", "blocks"])
def test_a_signal_right_after_the_normal_close_leaves_the_finished_outcome(project, monkeypatch, sig, scripted):
    """The pipeline's own terminal write and its `closed` mark are one step: a signal that
    lands right after the write must not let the stop path turn a finished `done` or
    `blocked` parent into `interrupted`, which `auto status` would offer to resume."""
    from dkify.ledger.store import Ledger as StoreLedger
    real_save = StoreLedger.save
    written = []

    def save(self, run, *args, **kwargs):
        result = real_save(self, run, *args, **kwargs)
        if (run.command == "dk-auto" and run.ended_at is not None
                and run.outcome not in ("interrupted", "failed") and not written):
            written.append(run.outcome)
            os.kill(os.getpid(), sig)
        return result

    monkeypatch.setattr(StoreLedger, "save", save)
    invoker = FakeInvoker(outcomes={"dk-plan": ["failed", "failed"]} if scripted == "blocks" else None)
    before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    rid, _outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=invoker)
    assert written, "the normal close never wrote a terminal record"
    assert {s: signal.getsignal(s) for s in before} == before
    record = Ledger(project).load(rid)
    assert written[0] == "blocked" if scripted == "blocks" else written[0] in ("done", "done_with_findings")
    assert record["outcome"] == written[0]
    assert record["ended_at"] is not None and not (record.get("error") or "").startswith("interrupted")


def _leaves_a_term_handling_group_member(tmp_path: Path) -> tuple[list[str], Path]:
    """An agent that exits at once, leaving behind a group member (an MCP server, say)
    that handles SIGTERM by finishing up for 0.3 s and then exiting."""
    log = tmp_path / "member.log"
    member = tmp_path / "member.py"
    member.write_text(
        "import pathlib, signal, sys, time\n"
        f"log = pathlib.Path({str(log)!r})\n"
        "def on_term(*_):\n"
        "    log.write_text(log.read_text() + 'term\\n')\n"
        "    time.sleep(0.3)\n"
        "    log.write_text(log.read_text() + 'exited\\n')\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, on_term)\n"
        "log.write_text('ready\\n')\n"
        "time.sleep(60)\n"
    )
    leader = (
        "import pathlib, subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, {str(member)!r}], stdin=subprocess.DEVNULL,\n"
        "                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"log = pathlib.Path({str(log)!r})\n"
        "deadline = time.monotonic() + 30\n"
        "while not (log.exists() and log.read_text().startswith('ready')) and time.monotonic() < deadline:\n"
        "    time.sleep(0.02)\n"
    )
    return [sys.executable, "-c", leader], log


def test_a_leftover_group_member_gets_its_grace_period_after_the_leader_exits(tmp_path):
    """After the agent itself exits, what it left in its group gets SIGTERM and the grace
    period to go, and SIGKILL only if it outstays it. A member that exits within the
    grace period must see SIGTERM and finish, not be killed straight after it."""
    from dkify.runtime import agent_process

    argv, log = _leaves_a_term_handling_group_member(tmp_path)
    started = time.monotonic()
    result = agent_process.run(argv)
    elapsed = time.monotonic() - started
    assert result.returncode == 0 and not result.cancelled
    assert log.read_text().splitlines() == ["ready", "term", "exited"], "the member was SIGKILLed without its grace"
    assert elapsed < 10
    assert not agent_process.live()


def test_terminate_waits_on_the_group_once_the_leader_is_reaped(tmp_path):
    """`terminate` on an agent whose leader was already reaped waits on the group itself."""
    from dkify.runtime import agent_process

    argv, log = _leaves_a_term_handling_group_member(tmp_path)
    proc = subprocess.Popen(argv, start_new_session=True)
    proc.wait(timeout=30)
    agent_process.terminate(proc, grace=2.0)
    assert log.read_text().splitlines() == ["ready", "term", "exited"]
    assert not agent_process._signal_group(proc.pid, 0)


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
@pytest.mark.parametrize("window", ["right_after_spawn", "before_the_watchdog"])
def test_a_signal_between_spawn_and_ownership_still_reaps_the_agent(tmp_path, monkeypatch, sig, window):
    """No interruptible point sits between starting the agent and owning it: a signal that
    arrives while it is being spawned, registered and watched is held until the agent is
    owned, then raised there, so the agent is terminated and unregistered like any other."""
    from dkify.runtime import agent_process

    spawned: list[int] = []
    real_popen = subprocess.Popen
    real_watch = agent_process._watch

    class SignalledPopen(real_popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if not spawned:
                spawned.append(self.pid)
                if window == "right_after_spawn":
                    os.kill(os.getpid(), sig)

    def signalled_watch(pgid):
        if window == "before_the_watchdog":
            os.kill(os.getpid(), sig)
        return real_watch(pgid)

    monkeypatch.setattr(agent_process.subprocess, "Popen", SignalledPopen)
    monkeypatch.setattr(agent_process, "_watch", signalled_watch)
    before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    expected = agent_process.Interrupted if sig == signal.SIGTERM else KeyboardInterrupt
    try:
        with agent_process.interrupts():
            with pytest.raises(expected):
                agent_process.run([sys.executable, "-c", "import time; time.sleep(60)"])
    finally:
        agent_process.release()
    assert spawned, "the agent was never spawned"
    assert _wait_until(lambda: not _alive(spawned[0]), 10), "the agent outlived the interrupted run()"
    assert not agent_process._signal_group(spawned[0], 0)
    assert not agent_process.live()
    assert {s: signal.getsignal(s) for s in before} == before


def test_a_timed_out_agent_stays_timeout_when_its_output_cannot_be_parsed(project, monkeypatch):
    """#363 (Bugbot): a timeout's partial output is still read, but a parse failure must
    not turn the timeout into `model_error` via the early-exit handler."""
    import subprocess as sp

    from dkify.agents import INTEGRATIONS
    from dkify.runtime import agent_process, invoke

    def times_out(*a, **k):
        raise sp.TimeoutExpired(cmd="claude", timeout=5, output="partial {", stderr="")
    monkeypatch.setattr(agent_process, "run", times_out)

    def unparseable(self, *args, **kwargs):
        raise ValueError("envelope is garbage")
    monkeypatch.setattr(INTEGRATIONS["claude"], "parse_envelope", unparseable)

    done = invoke.run_headless("claude", "dk-plan", project_root=project)
    assert done.run.outcome == "timeout"
    stored = Ledger(project).load(done.run.run_id)
    assert stored["outcome"] == "timeout" and stored["ended_at"] is not None
