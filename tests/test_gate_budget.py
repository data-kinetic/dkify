"""One machine-wide CPU budget for gates (DKOSPLAT-101). [NOLOG]

2026-10-06: a 14-core Mac reached load 36 while one task's `pytest -n auto` (fourteen
workers) ran beside two Vitest gates from other sessions. Every runner sized itself to
the whole machine. These tests pin the budget that replaces that: slots shared through
`~/.dk/gate-budget/` by every dkify process, at least one per gate, never more than its
request, released however the holder ends.

No test depends on timing luck. Each waits for a condition (a file a process wrote, a
line it printed) and only then acts; the only timeouts are the budget's own, set where a
test asserts that a wait fails.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger
from dkify.pipeline import gate_budget, gates
from dkify.pipeline.gate_budget import Budget, GateBudgetUnavailable
from dkify.runtime import agent_process
from tests.test_implement_engine import FakeAgent, project  # noqa: F401 — the fixture

runner = CliRunner()


def _wait_for(condition, what: str, limit: float = 60.0):
    deadline = time.monotonic() + limit
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


def _quiet(size: int, **kwargs) -> tuple[Budget, list[str]]:
    """A budget whose waiting lines go to a list instead of stderr."""
    lines: list[str] = []
    kwargs.setdefault("poll_s", 0.02)
    return Budget(size=size, say=lines.append, **kwargs), lines


#: A separate process that takes slots from the same machine budget (HOME is inherited)
#: and holds them until it is killed. With a fourth argument it first leaves a
#: grandchild behind, which must not keep the slots once the holder is gone.
HOLDER = textwrap.dedent(r"""
    import subprocess, sys, time
    from pathlib import Path
    from dkify.pipeline.gate_budget import Budget
    size, request, ready = int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    grant = Budget(size=size, holder={"task": "child"}).acquire("holder", request)
    if len(sys.argv) > 4:
        grandchild = subprocess.Popen(["sleep", "60"])
        Path(sys.argv[4]).write_text(str(grandchild.pid))
    ready.write_text(str(grant.workers))
    time.sleep(60)
""")


def _holder(tmp_path: Path, size: int, request: int, *extra: str) -> tuple[subprocess.Popen, Path]:
    ready = tmp_path / f"holder-{size}-{request}.ready"
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(size), str(request), str(ready),
                             *extra])
    _wait_for(ready.exists, "the holder to take its slots")
    return proc, ready


def _stop(proc: subprocess.Popen) -> None:
    proc.kill()
    proc.wait(timeout=10)


# ---------- the size ----------

@pytest.mark.parametrize("cpus,size", [(14, 7), (15, 7), (2, 1), (1, 1), (0, 1), (None, 1)])
def test_the_default_is_half_the_cores_rounded_down_and_at_least_one(monkeypatch, cpus, size):
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    assert gate_budget.default_size() == size
    assert gate_budget.settings({}).size == size


def test_the_budget_and_its_timeout_come_from_config_yaml_and_bad_values_get_the_default(monkeypatch):
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    configured = gate_budget.settings({"execution": {"gate_budget": 3, "gate_budget_timeout_s": 9}})
    assert (configured.size, configured.timeout_s) == (3, 9)
    lenient = gate_budget.settings({"execution": {"gate_budget": 0, "gate_budget_timeout_s": "x"}})
    assert (lenient.size, lenient.timeout_s) == (4, gate_budget.DEFAULT_GATE_BUDGET_TIMEOUT_S)


def test_the_keys_are_declared_so_config_set_validates_them(project):
    assert runner.invoke(app, ["config", "set", "execution.gate_budget", "3"]).exit_code == 0
    assert runner.invoke(app, ["config", "set", "execution.gate_budget_timeout_s", "60"]).exit_code == 0
    assert gate_budget.settings(project) == gate_budget.Settings(3, 60)
    refused = runner.invoke(app, ["config", "set", "execution.gate_budget", "0"])
    assert refused.exit_code != 0
    assert gate_budget.settings(project).size == 3


def test_a_gate_declares_its_request_and_zero_is_refused(project):
    path = project / ".dk" / "gates.yaml"
    path.write_text(yaml.safe_dump({"gates": [{"name": "pytest", "command": "true", "workers": 2}]}))
    assert gates.load_gates(project)[0].workers == 2
    path.write_text(yaml.safe_dump({"gates": [{"name": "pytest", "command": "true"}]}))
    assert gates.load_gates(project)[0].workers is None
    path.write_text(yaml.safe_dump({"gates": [{"name": "pytest", "command": "true", "workers": 0}]}))
    with pytest.raises(gates.GateConfigError):
        gates.load_gates(project)


# ---------- what a gate gets ----------

def test_a_gate_gets_at_least_one_slot_and_never_more_than_it_asked_for():
    budget, lines = _quiet(4)
    first = budget.acquire("pytest", 3)
    second = budget.acquire("vitest", 3)
    assert (first.workers, second.workers) == (3, 1)
    first.release()
    second.release()
    whole = budget.acquire("pytest")  # no request: the whole budget
    assert whole.workers == 4
    whole.release()
    assert budget.acquire("big", 99).workers == 4  # a request is capped at the budget
    assert lines == []  # nobody waited


def test_the_grant_reaches_the_runners_and_never_raises_a_smaller_inherited_value():
    budget, _ = _quiet(4)
    with budget.hold("pytest") as grant:
        env = grant.env({"PATH": "/bin"})
        assert env["DK_GATE_WORKERS"] == env["PYTEST_XDIST_AUTO_NUM_WORKERS"] == "4"
        assert env["PATH"] == "/bin"
        assert grant.env({"PYTEST_XDIST_AUTO_NUM_WORKERS": "2"})["PYTEST_XDIST_AUTO_NUM_WORKERS"] == "2"
        assert grant.env({"PYTEST_XDIST_AUTO_NUM_WORKERS": "9"})["PYTEST_XDIST_AUTO_NUM_WORKERS"] == "4"
        # Vitest's variables raise `fileParallelism: false` to the grant; never exported.
        assert not any(key.startswith("VITEST_") for key in env)


# ---------- waiting ----------

def test_a_full_budget_waits_says_so_once_and_then_fails_loudly(tmp_path):
    holder, _ = _holder(tmp_path, 2, 2)
    try:
        budget, lines = _quiet(2, timeout_s=1, holder={"task": "T9"})
        started = time.monotonic()
        with pytest.raises(GateBudgetUnavailable) as raised:
            budget.acquire("pytest")
        assert time.monotonic() - started >= 1
    finally:
        _stop(holder)
    message = str(raised.value)
    assert "no slot in this machine's gate budget (execution.gate_budget: 2) within 1s" in message
    assert f"pid {holder.pid} (child holder, 2 slots)" in message
    assert len(lines) == 1 and lines[0].startswith("waiting for gate budget: pytest needs a slot")
    assert f"pid {holder.pid}" in lines[0]


def test_a_waiting_gate_gets_the_slots_once_they_are_given_back():
    budget, _ = _quiet(3)
    held = budget.acquire("first")
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        if line.startswith("waiting for gate budget"):
            held.release()  # given back only once the second gate is seen waiting

    waiter = Budget(size=3, poll_s=0.02, say=say).acquire("second")
    assert waiter.workers == 3
    assert said[0].startswith("waiting for gate budget: second")
    assert said[1] == f"gate budget: second got 3 of 3 slot(s) after {waiter.waited_s:.0f}s"
    waiter.release()


def test_a_pipeline_stop_ends_the_wait_instead_of_queueing_behind_it():
    budget, _ = _quiet(1)
    held = budget.acquire("first")

    def say(line: str) -> None:
        if line.startswith("waiting for gate budget"):
            agent_process.terminate_all(grace=0)  # what the main thread's interrupt does

    try:
        with pytest.raises(GateBudgetUnavailable, match="being stopped while the gate waited"):
            Budget(size=1, poll_s=0.02, say=say).acquire("second")
        with pytest.raises(GateBudgetUnavailable, match="not started; the pipeline is being stopped"):
            Budget(size=1, poll_s=0.02).acquire("third")
    finally:
        agent_process.release()
        held.release()


# ---------- every exit path gives the slots back ----------

def test_a_sigkilled_holder_frees_its_slots_at_once(tmp_path):
    """The crash case. SIGKILL runs no Python at all; the kernel drops the flock."""
    holder, ready = _holder(tmp_path, 4, 4)
    assert ready.read_text() == "4"
    budget, lines = _quiet(4, timeout_s=1)
    with pytest.raises(GateBudgetUnavailable):
        budget.acquire("blocked")
    lines.clear()
    holder.send_signal(signal.SIGKILL)
    holder.wait(timeout=10)
    grant = budget.acquire("after")
    assert grant.workers == 4 and lines == []  # first try, no wait
    grant.release()


def test_a_holders_surviving_child_does_not_keep_its_slots(tmp_path):
    """The descriptors are not inheritable: a grandchild left running (a gate's stray
    worker) cannot hold the budget once the dkify process that took it is gone."""
    pid_file = tmp_path / "grandchild.pid"
    holder, _ = _holder(tmp_path, 2, 2, str(pid_file))
    grandchild = int(pid_file.read_text())
    try:
        _stop(holder)
        os.kill(grandchild, 0)  # still alive
        budget, lines = _quiet(2)
        assert budget.acquire("after").workers == 2
        assert lines == []
    finally:
        os.kill(grandchild, signal.SIGKILL)


def test_an_exception_inside_the_gate_gives_the_slots_back():
    budget, _ = _quiet(2)
    with pytest.raises(RuntimeError), budget.hold("pytest") as grant:
        assert grant.workers == 2
        raise RuntimeError("the gate blew up")
    assert budget.acquire("next").workers == 2


# ---------- shared across processes ----------

def test_two_processes_share_one_budget(tmp_path):
    holder, ready = _holder(tmp_path, 4, 3)
    try:
        assert ready.read_text() == "3"
        budget, _ = _quiet(4, timeout_s=1)
        mine = budget.acquire("pytest", 3)
        assert mine.workers == 1  # 3 + 1: the machine's 4, not 3 + 3
        with pytest.raises(GateBudgetUnavailable, match="3 slots.*1 slot"):
            budget.acquire("third")
        mine.release()
    finally:
        _stop(holder)


#: The other dkify line's CLI, reduced to the `dk.gate-budget.v1` protocol and nothing else:
#: no dkify import. dkify 3.6 (`main`) implements the same list natively; this is what
#: lets a 3.0 and a 3.6 CLI on one machine share one budget.
PROTOCOL_ONLY_HOLDER = textwrap.dedent(r"""
    import fcntl, json, os, sys, time
    from pathlib import Path
    want, ready = int(sys.argv[1]), Path(sys.argv[2])
    directory = Path(os.environ["HOME"]) / ".dk" / "gate-budget"
    directory.mkdir(parents=True, exist_ok=True)
    held = []
    with (directory / "turnstile.lock").open("a") as turnstile:
        fcntl.flock(turnstile, fcntl.LOCK_EX)
        for i in range(want):
            slot = (directory / f"slot-{i:03d}.lock").open("a+")
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            slot.seek(0); slot.truncate()
            slot.write(json.dumps({"format": "dk.gate-budget.v1", "pid": os.getpid(),
                                   "host": "other-line", "gate": "vitest", "since": "now"}))
            slot.flush()
            held.append(slot)
        fcntl.flock(turnstile, fcntl.LOCK_UN)
    ready.write_text("held")
    time.sleep(60)
""")


def test_a_protocol_only_holder_shares_the_budget(tmp_path):
    """The other direction too: what this side writes is what the protocol says."""
    ready = tmp_path / "other.ready"
    other = subprocess.Popen([sys.executable, "-c", PROTOCOL_ONLY_HOLDER, "3", str(ready)])
    try:
        _wait_for(ready.exists, "the protocol-only holder to take its slots")
        budget, lines = _quiet(4, timeout_s=1)
        mine = budget.acquire("pytest")
        assert mine.workers == 1  # slots 0-2 are the other CLI's: 3 + 1, one budget
        directory = gate_budget.budget_dir()
        record = json.loads((directory / "slot-003.lock").read_text())
        assert record["format"] == gate_budget.LOCK_FORMAT == "dk.gate-budget.v1"
        assert {"pid", "host", "gate", "since"} <= set(record) and record["pid"] == os.getpid()
        with (directory / "slot-003.lock").open("a+") as probe, pytest.raises(BlockingIOError):
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)  # a plain flock(2) conflicts
        with pytest.raises(GateBudgetUnavailable, match=r"\(vitest, 3 slots\)"):
            budget.acquire("third")
        mine.release()
        assert (directory / "slot-003.lock").read_text() == "{}"
    finally:
        _stop(other)


#: One gate, run by `gates.run_all` in its own dkify process: what a second session does.
RUN_ONE_GATE = textwrap.dedent(r"""
    import sys
    from pathlib import Path
    from dkify.pipeline import gates
    from dkify.pipeline.gate_budget import Budget
    root, name, command, workers, size = sys.argv[1:6]
    spec = gates.GateSpec(name=name, command=command, timeout_s=120,
                          workers=None if workers == "-" else int(workers))
    budget = Budget(size=int(size), poll_s=0.02, holder={"task": name})
    (result,) = gates.run_all([spec], Path(root), budget=budget)
    print(f"EXIT {result.exit_code}")
""")


def _gate_process(tmp_path: Path, name: str, workers: str, size: int) -> tuple[subprocess.Popen, Path]:
    """A gate that writes the workers it was granted, then holds until `<name>.release`."""
    mark = tmp_path / name
    command = (f'echo "$DK_GATE_WORKERS $PYTEST_XDIST_AUTO_NUM_WORKERS" > {mark}.workers; '
               f"while [ ! -e {mark}.release ]; do sleep 0.02; done")
    proc = subprocess.Popen([sys.executable, "-c", RUN_ONE_GATE, str(tmp_path), name, command,
                             workers, str(size)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True)
    return proc, mark


def _finish(proc: subprocess.Popen, mark: Path) -> str:
    mark.with_suffix(".release").touch()
    out, _err = proc.communicate(timeout=60)
    return out


def test_two_concurrent_gates_in_two_sessions_share_the_budget(tmp_path):
    a, mark_a = _gate_process(tmp_path, "a", "3", 4)
    _wait_for(mark_a.with_suffix(".workers").exists, "gate a to start")
    b, mark_b = _gate_process(tmp_path, "b", "3", 4)
    _wait_for(mark_b.with_suffix(".workers").exists, "gate b to start")
    assert mark_a.with_suffix(".workers").read_text().split() == ["3", "3"]
    assert mark_b.with_suffix(".workers").read_text().split() == ["1", "1"]
    assert "EXIT 0" in _finish(a, mark_a)
    assert "EXIT 0" in _finish(b, mark_b)


def test_a_second_gate_waits_visibly_until_the_first_gives_the_budget_back(tmp_path):
    a, mark_a = _gate_process(tmp_path, "a", "-", 4)
    _wait_for(mark_a.with_suffix(".workers").exists, "gate a to start")
    b, mark_b = _gate_process(tmp_path, "b", "-", 4)
    line = b.stderr.readline()  # blocks until b reports that it is waiting
    assert "waiting for gate budget: b needs a slot, and all 4 are held by" in line
    assert f"pid {a.pid} (a a, 4 slots)" in line
    assert not mark_b.with_suffix(".workers").exists()  # b's command has not started
    assert "EXIT 0" in _finish(a, mark_a)
    _wait_for(mark_b.with_suffix(".workers").exists, "gate b to start")
    assert mark_b.with_suffix(".workers").read_text().split() == ["4", "4"]
    assert "gate budget: b got 4 of 4 slot(s)" in b.stderr.readline()
    assert "EXIT 0" in _finish(b, mark_b)


# ---------- the proof: real pytest-xdist workers, counted ----------

XDIST_CONFTEST = textwrap.dedent(r"""
    import os, time
    from pathlib import Path
    OUT = Path(os.environ["DK_TEST_XDIST_OUT"])

    def pytest_configure(config):
        if not hasattr(config, "workerinput"):
            (OUT / "controller").write_text(str(os.getpid()))
            return
        (OUT / f"worker-{os.getpid()}").write_text(os.environ["PYTEST_XDIST_WORKER_COUNT"])
        deadline = time.monotonic() + 120
        while not (OUT / "release").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
""")


def _children(pid: int) -> list[int]:
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True,
                         check=True).stdout
    return [int(child) for child, parent in (line.split() for line in out.splitlines())
            if int(parent) == pid]


def test_pytest_n_auto_starts_exactly_the_granted_workers(tmp_path):
    """Real worker processes, counted while every one of them is alive.

    Each xdist worker writes its pid and then holds in `pytest_configure` until released,
    so at the moment of counting no worker can have finished or not yet started: the
    controller's children are exactly the workers xdist spawned for `-n auto`.
    """
    suite, out = tmp_path / "suite", tmp_path / "out"
    suite.mkdir()
    out.mkdir()
    (suite / "conftest.py").write_text(XDIST_CONFTEST)
    (suite / "test_many.py").write_text("".join(f"def test_{i}():\n    pass\n" for i in range(12)))
    spec = gates.GateSpec(name="pytest", timeout_s=300, command=(
        f"{sys.executable} -m pytest -n auto -p no:cacheprovider -q {suite} < /dev/null"))
    budget, _ = _quiet(3)
    env = {**os.environ, "DK_TEST_XDIST_OUT": str(out)}
    results: list = []
    gate = threading.Thread(target=lambda: results.extend(gates.run_all([spec], tmp_path, env=env,
                                                                        budget=budget)))
    gate.start()
    try:
        _wait_for(lambda: len(list(out.glob("worker-*"))) >= 3 and (out / "controller").exists(),
                  "three xdist workers to start")
        controller = int((out / "controller").read_text())
        workers = sorted(int(path.name.split("-")[1]) for path in out.glob("worker-*"))
        assert sorted(_children(controller)) == workers  # real processes, all alive
        assert len(workers) == 3
    finally:
        (out / "release").touch()
        gate.join(timeout=120)
    assert [path.read_text() for path in out.glob("worker-*")] == ["3", "3", "3"]
    assert len(list(out.glob("worker-*"))) == 3  # no fourth worker came later
    (result,) = results
    assert result.exit_code == 0 and "12 passed" in result.stdout_tail


# ---------- the engine ----------

def test_a_gate_with_no_slot_leaves_the_task_unjudged_not_rolled_back(project, tmp_path_factory):
    """Like exit 127: the gate never ran, so the work stays and the row stays pending."""
    for key, value in (("execution.gate_budget", "1"), ("execution.gate_budget_timeout_s", "1")):
        assert runner.invoke(app, ["config", "set", key, value]).exit_code == 0
    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump({"gates": [
        {"name": "pytest", "command": "true", "must_exit": 0, "timeout_s": 30}]}))
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "budget"], cwd=project, check=True, capture_output=True)
    holder, _ = _holder(tmp_path_factory.mktemp("holder"), 1, 1)  # outside the project tree
    try:
        from dkify.pipeline.implement import implement_feature
        _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                           invoke=FakeAgent(writes={"src/a.txt": "unjudged\n"}))
    finally:
        _stop(holder)
    (outcome,) = outcomes
    assert outcome.status == "gate_unavailable"
    assert "pytest: no slot in this machine's gate budget (execution.gate_budget: 1)" in outcome.detail
    assert "the tree was left as-is" in outcome.detail
    record = Ledger(project).load(outcome.run_id)
    assert record["outcome"] == "gate_unavailable"
    # The task ran in its own worktree, which is retained with the work in it.
    assert Path(record["worktree"]).joinpath("src/a.txt").read_text() == "unjudged\n"
    assert "- [ ] T001" in (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()


def test_the_engine_names_the_task_in_other_gates_waiting_lines(project, monkeypatch):
    seen: list[dict] = []
    real = gates.run_all

    def spy(specs, root, *, env=None, budget=None):
        seen.append(dict(budget.holder))
        return real(specs, root, env=env, budget=budget)

    monkeypatch.setattr(gates, "run_all", spy)
    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump({"gates": [
        {"name": "g", "command": "true", "must_exit": 0, "timeout_s": 30}]}))
    from dkify.pipeline.implement import implement_feature
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                       invoke=FakeAgent(writes={"src/a.txt": "ok\n"}))
    assert outcomes[0].status == "done"
    (holder,) = seen
    assert holder["project"] == project.name and holder["task"] == "T001"
    assert holder["run"] == outcomes[0].run_id
