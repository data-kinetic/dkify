"""A gate's whole process tree ends with it: finish, timeout, cancel, crash (DKOSPLAT-102).

`run_gate` used `subprocess.run(shell=True, timeout=...)`. On a timeout that kills the
shell and nothing else, and the gate shared dkify's process group, so nothing tied the
rest of the tree to dkify. On 2026-10-06 a dk-os test worker from an attempt rolled back
the day before was still running under init, and after a dkify run was killed its
`sh -c vitest run` group survived with a worker at 93% CPU.

Every test here uses a gate whose GRANDCHILD ignores SIGTERM, which is the case that a
kill of the shell alone, or a polite SIGTERM alone, does not cover. Each waits for a
condition (a pid file written, a process gone) rather than for time to pass.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from dkify.ledger import Ledger
from dkify.pipeline import gates
from dkify.pipeline.gates import GateSpec, run_gate
from dkify.runtime import agent_process
from tests.test_implement_engine import FakeAgent, project  # noqa: F401 — the fixture


@pytest.fixture(autouse=True)
def _short_grace(monkeypatch):
    """SIGTERM to SIGKILL in half a second, so the TERM-ignoring grandchild costs little."""
    monkeypatch.setattr(agent_process, "GRACE_S", 0.5)


def _wait_for(condition, what: str, limit: float = 60.0):
    deadline = time.monotonic() + limit
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


def _stubborn(tmp: Path, then: str = "wait") -> str:
    """The gate's shell records its pid (its process group, since it leads a session),
    starts a grandchild that ignores SIGTERM and records its own, then runs `then`."""
    return (f"echo $$ > {tmp}/leader; "
            f"sh -c 'trap \"\" TERM; echo $$ > {tmp}/grandchild; while :; do sleep 0.05; done' "
            f"</dev/null >/dev/null 2>&1 & "
            f"while [ ! -s {tmp}/grandchild ]; do sleep 0.02; done; {then}")


def _pids(tmp: Path) -> tuple[int, int]:
    return int((tmp / "leader").read_text()), int((tmp / "grandchild").read_text())


def _live_members(pgid: int) -> list[int]:
    """Members of `pgid` that are not zombies, as `ps` lists them."""
    out = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,stat="], capture_output=True, text=True,
                         check=True).stdout
    rows = (line.split() for line in out.splitlines())
    return [int(row[0]) for row in rows if len(row) >= 3 and int(row[1]) == pgid
            and not row[2].startswith("Z")]


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return True  # macOS: a zombie answers EPERM
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return out.stdout.strip().startswith("Z") or not out.stdout.strip()


@pytest.fixture
def cleanup():
    """SIGKILL anything a failing test leaves behind, so a red run leaks nothing either."""
    groups: list[int] = []
    yield groups
    for pgid in groups:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


# ---------- the gate runner ----------

def test_a_timed_out_gate_takes_its_whole_group_with_it(tmp_path, cleanup):
    result = run_gate(GateSpec("pytest", _stubborn(tmp_path), timeout_s=1), tmp_path)
    leader, grandchild = _pids(tmp_path)
    cleanup.append(leader)
    assert gates.timed_out(result)
    assert leader != os.getpgid(0), "the gate must not share dkify's process group"
    assert _live_members(leader) == []
    assert _gone(grandchild), "the TERM-ignoring grandchild outlived the timeout"


def test_a_cancelled_gate_takes_its_whole_group_with_it(tmp_path, cleanup):
    """A stop reaching a worker thread (a swarm lane, a dkd wave): `terminate_all`."""
    results: list = []
    lane = threading.Thread(target=lambda: results.append(
        run_gate(GateSpec("vitest", _stubborn(tmp_path), timeout_s=120), tmp_path)))
    lane.start()
    try:
        _wait_for(lambda: (tmp_path / "grandchild").exists() and (tmp_path / "grandchild").read_text(),
                  "the gate's grandchild to start")
        leader, grandchild = _pids(tmp_path)
        cleanup.append(leader)
        agent_process.terminate_all()
        lane.join(timeout=60)
    finally:
        agent_process.release()
    (result,) = results
    assert gates.cancelled(result) and result.exit_code == gates.EXIT_CANCELLED
    assert result.stderr_tail.splitlines()[-1] == gates.CANCELLED_TAIL
    assert gates.failure_reason(result) == "vitest was stopped: the pipeline was interrupted while it ran"
    assert _live_members(leader) == []
    assert _gone(grandchild)


def test_no_gate_starts_while_a_stop_is_in_progress(tmp_path):
    agent_process.terminate_all()
    try:
        result = run_gate(GateSpec("pytest", f"touch {tmp_path}/ran"), tmp_path)
    finally:
        agent_process.release()
    assert gates.cancelled(result)
    assert not (tmp_path / "ran").exists()


def test_whatever_a_passing_gate_leaves_running_goes_with_it(tmp_path, cleanup):
    result = run_gate(GateSpec("lint", _stubborn(tmp_path, then="exit 0"), timeout_s=60), tmp_path)
    leader, grandchild = _pids(tmp_path)
    cleanup.append(leader)
    assert result.exit_code == 0 and gates.passed([GateSpec("lint", "x")], [result])
    assert _live_members(leader) == []
    assert _gone(grandchild)


def test_a_failing_gate_keeps_its_exit_code_and_output(tmp_path):
    result = run_gate(GateSpec("pytest", "echo out; echo err >&2; exit 3"), tmp_path)
    assert (result.exit_code, result.stdout_tail.strip(), result.stderr_tail.strip()) == (3, "out", "err")


#: dkify running one gate in its main thread, the way a serial `implement run` does.
OWNER = textwrap.dedent(r"""
    import sys
    from pathlib import Path
    from dkify.pipeline.gates import GateSpec, run_gate
    from dkify.runtime import agent_process
    agent_process.GRACE_S = 0.5
    run_gate(GateSpec("pytest", sys.argv[2], timeout_s=300), Path(sys.argv[1]))
""")


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGKILL], ids=["interrupt", "sigkill"])
def test_the_gate_dies_with_the_dkify_process_that_owns_it(tmp_path, cleanup, sig):
    """SIGINT unwinds through `terminate`; SIGKILL runs no Python at all, and the watchdog
    (`agent_process._watch`) takes the group down instead."""
    owner = subprocess.Popen([sys.executable, "-c", OWNER, str(tmp_path), _stubborn(tmp_path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _wait_for(lambda: (tmp_path / "grandchild").exists() and (tmp_path / "grandchild").read_text(),
                  "the gate's grandchild to start")
        leader, grandchild = _pids(tmp_path)
        cleanup.append(leader)
        assert _live_members(leader), "the gate should be running"
        owner.send_signal(sig)
        owner.wait(timeout=60)
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait()
    _wait_for(lambda: not _live_members(leader), "the gate's group to empty", limit=30)
    assert _gone(grandchild)


# ---------- confirming the group is empty ----------

def test_confirming_an_empty_group_does_not_wait_on_a_zombie():
    zombie = subprocess.Popen(["true"], start_new_session=True)
    try:
        _wait_for(lambda: not _live_members(zombie.pid), "the leader to exit")
        started = time.monotonic()
        assert agent_process.confirm_empty(zombie.pid, limit=5)
        assert time.monotonic() - started < 1  # dead, only not yet reaped
    finally:
        zombie.wait()


def test_a_group_that_will_not_empty_is_reported_not_assumed_gone(monkeypatch, capsys):
    monkeypatch.setattr(agent_process, "_alive", lambda pgid: True)
    monkeypatch.setattr(agent_process, "group_sample", lambda pgid: (0.0, frozenset({41, 42})))
    assert agent_process.confirm_empty(4242, limit=0.1) is False
    assert "dkify: process group 4242 still has members [41, 42] 0.1s after SIGKILL" in capsys.readouterr().err


# ---------- an agent's shell tool ----------

def test_a_timed_out_run_bash_takes_its_whole_group_with_it(tmp_path, cleanup):
    """dkd's `run_bash` (the direct-provider agent's shell): same owned child."""
    from dkd.agent.tools import ToolContext
    from dkd.config import Sandbox

    ctx = ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=()))
    with pytest.raises(subprocess.TimeoutExpired):
        ctx.run_bash(_stubborn(tmp_path), timeout_s=1)
    leader, grandchild = _pids(tmp_path)
    cleanup.append(leader)
    assert _live_members(leader) == []
    assert _gone(grandchild)


# ---------- the engine ----------

def test_the_engine_records_a_stopped_gate_as_interrupted_and_keeps_the_work(project, tmp_path_factory,
                                                                             cleanup):
    """Not a verdict: no rollback, no tick, and the attempt reads as interrupted."""
    import yaml

    from dkify.pipeline.implement import implement_feature

    marks = tmp_path_factory.mktemp("marks")
    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump({"gates": [
        {"name": "pytest", "command": _stubborn(marks), "must_exit": 0, "timeout_s": 120}]}))
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "gates"], cwd=project, check=True, capture_output=True)
    outcomes: list = []
    lane = threading.Thread(target=lambda: outcomes.extend(implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(writes={"src/a.txt": "unjudged\n"}))[1]))
    lane.start()
    try:
        _wait_for(lambda: (marks / "grandchild").exists() and (marks / "grandchild").read_text(),
                  "the gate to start")
        leader, grandchild = _pids(marks)
        cleanup.append(leader)
        agent_process.terminate_all()
        lane.join(timeout=120)
    finally:
        agent_process.release()
    (outcome,) = outcomes
    assert (outcome.status, outcome.cause) == ("failed", "interrupted")
    assert outcome.detail.startswith("pytest was stopped: the pipeline was interrupted while it ran")
    record = Ledger(project).load(outcome.run_id)
    assert record["outcome"] == "interrupted"
    assert Path(record["worktree"]).joinpath("src/a.txt").read_text() == "unjudged\n"
    assert "- [ ] T001" in (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()
    assert _live_members(leader) == []
    assert _gone(grandchild)
