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
    stub.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, signal, time\n"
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
