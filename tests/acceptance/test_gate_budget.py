"""Black-box: the machine-wide gate budget (DKOSPLAT-101) through the real `dkify` entry point.

Real worker processes are counted with `ps` while every one of them is alive, and two dkify
processes (two sessions) share one budget through DKIFY_HOME. Nothing depends on timing luck:
each test waits for a file a process wrote, or a line it printed. Where a test reads what a file
holds, it waits for that content and not for the file: a shell creates `> file` before the command
writes it.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

import dkify.budget
from test_task_loop import FEATURE, GEN_TASKS, Repo, make_repo

#: A second dkify line (3.0) holding slots: the `dk.gate-budget.v1` protocol only, no dkify import.
PROTOCOL_ONLY_HOLDER = textwrap.dedent(r"""
    import fcntl, json, os, sys, time
    from pathlib import Path
    directory = Path(os.environ["DKIFY_HOME"]) / "gate-budget"
    directory.mkdir(parents=True, exist_ok=True)
    stuck = Path(sys.argv[3]) if len(sys.argv) > 3 else None  # keep the turnstile until this file exists
    held, end = [], time.monotonic() + 60
    with (directory / "turnstile.lock").open("a") as turnstile:
        fcntl.flock(turnstile, fcntl.LOCK_EX)
        for i in range(int(sys.argv[1])):
            slot = (directory / f"slot-{i:03d}.lock").open("a+")
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            slot.write(json.dumps({"format": "dk.gate-budget.v1", "pid": os.getpid(), "gate": "vitest"}))
            slot.flush()
            held.append(slot)
        if stuck:
            Path(sys.argv[2]).write_text("held")
            while not stuck.exists() and time.monotonic() < end:
                time.sleep(0.02)
    Path(sys.argv[2]).write_text("held")
    time.sleep(max(0, end - time.monotonic()))
""")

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


def _wait_for(condition, what: str, limit: float = 60.0) -> None:
    deadline = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.02)


def _children(pid: int) -> list[int]:
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, check=True).stdout
    return sorted(int(child) for child, parent in (line.split() for line in out.splitlines()) if int(parent) == pid)


def _gates(run: str, budget: int, extra: str = "") -> str:
    return f'[gates]\npreset = "none"\nbudget = {budget}\nextra = [{{ name = "g", run = "{run}"{extra} }}]\n'


def _start(repo: Repo, *argv: str) -> subprocess.Popen:
    for key in ("PYTEST_XDIST_AUTO_NUM_WORKERS", "DK_GATE_SLOT_PID"):  # this suite may itself run as a gate
        repo.env.pop(key, None)
    return subprocess.Popen([sys.executable, "-m", "dkify", *argv], cwd=repo.root, env=repo.env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_pytest_n_auto_starts_exactly_the_granted_workers(tmp_path: Path) -> None:
    """Each xdist worker writes its pid and holds in `pytest_configure` until released, so at the moment of
    counting none can have finished or not yet started: the controller's children are the workers."""
    out = tmp_path / "out"
    out.mkdir()
    run = f"{sys.executable} -m pytest -n auto -p no:cacheprovider -q suite"
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates(run, 3), files={
        "suite/conftest.py": XDIST_CONFTEST,
        "suite/test_many.py": "".join(f"def test_{i}():\n    pass\n" for i in range(12))})
    repo.env["DK_TEST_XDIST_OUT"] = str(out)
    gate = _start(repo, "gates", "run")
    try:
        _wait_for(lambda: len(list(out.glob("worker-*"))) >= 3 and (out / "controller").exists(), "3 xdist workers")
        workers = sorted(int(path.name.split("-")[1]) for path in out.glob("worker-*"))
        assert _children(int((out / "controller").read_text())) == workers and len(workers) == 3
    finally:
        (out / "release").touch()
        stdout, stderr = gate.communicate(timeout=120)
    assert gate.returncode == 0, stdout + stderr
    assert [path.read_text() for path in out.glob("worker-*")] == ["3", "3", "3"]  # no fourth came later


def _session(tmp_path: Path, name: str, workers: str) -> tuple[Repo, Path]:
    """A project whose one gate writes its grant, then holds until `<name>.release`. One DKIFY_HOME."""
    mark = tmp_path / name
    run = f"echo $DK_GATE_WORKERS > {mark}.workers; while [ ! -e {mark}.release ]; do sleep 0.02; done"
    root = tmp_path / f"session-{name}"
    root.mkdir()
    repo = make_repo(root, GEN_TASKS, config=_gates(run, 4, workers))
    repo.env["DKIFY_HOME"] = str(tmp_path / "home")
    return repo, mark


def _grant(mark: Path, what: str) -> str:
    """The grant a session's gate wrote, once the whole line is there. `echo … > file` creates the file and
    then writes it, so a reader that waits for the file alone can find it empty."""
    path = mark.with_suffix(".workers")
    _wait_for(lambda: path.is_file() and path.read_text().endswith("\n"), what)
    return path.read_text().strip()


def _finish(proc: subprocess.Popen, mark: Path) -> str:
    mark.with_suffix(".release").touch()
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, out + err
    return out


def test_two_sessions_share_the_budget(tmp_path: Path) -> None:
    (repo_a, mark_a), (repo_b, mark_b) = _session(tmp_path, "a", ", workers = 3"), _session(tmp_path, "b", ", workers = 3")
    a = _start(repo_a, "gates", "run")
    got_a = _grant(mark_a, "gate a to write its grant")
    b = _start(repo_b, "gates", "run")
    got_b = _grant(mark_b, "gate b to write its grant")
    assert (got_a, got_b) == ("3", "1")  # 3 + 1: the machine's 4, not 3 + 3
    _finish(a, mark_a)
    _finish(b, mark_b)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T004: a gate without workers takes every slot")
def test_two_sessions_whose_gates_declare_no_workers_run_side_by_side(tmp_path: Path) -> None:
    """#870, #846, #832: a gate that declares no `workers` held the whole budget for its run, and the next session's
    gate waited for all of it. Each now holds the default share, 2 of 4, so b runs and ends while a still holds. A busy
    machine may keep b at the turnstile for a second, which it may say; it never needs a slot."""
    (repo_a, mark_a), (repo_b, mark_b) = _session(tmp_path, "a", ""), _session(tmp_path, "b", "")
    a: subprocess.Popen | None = None
    b: subprocess.Popen | None = None
    try:
        a = _start(repo_a, "gates", "run")
        assert _grant(mark_a, "gate a to write its grant") == "2"  # f87126ed: "4", every slot
        b = _start(repo_b, "gates", "run")
        assert _grant(mark_b, "gate b to write its grant while a holds its share") == "2"
        assert "needs a slot" not in _finish(b, mark_b)
        _finish(a, mark_a)
    finally:  # a red run stops at a's grant: release both, reap whichever started, and let its assertion stand
        for mark in (mark_a, mark_b):
            mark.with_suffix(".release").touch()
        for proc in (p for p in (a, b) if p is not None and p.returncode is None):
            try:
                proc.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="red until T004: a nested gate without workers runs with the whole grant")
def test_an_undeclared_gate_inside_a_larger_grant_runs_with_its_share(tmp_path: Path) -> None:
    """#730 with the default share: the outer gate declares the whole 4-slot budget and runs `dkify gates run` in a
    project whose gate declares no `workers`. That gate takes no slot and runs with the lesser of its share and the
    grant."""
    (tmp_path / "inner").mkdir()
    (tmp_path / "outer").mkdir()
    inner = make_repo(tmp_path / "inner", GEN_TASKS, config=_gates("echo inner got $DK_GATE_WORKERS", 4))
    outer = make_repo(tmp_path / "outer", GEN_TASKS, config=_gates(
        f"cd {inner.root} && {sys.executable} -m dkify gates run", 4, ", workers = 4") + "budget_timeout_s = 5\n")
    gate = _start(outer, "gates", "run")
    out, err = gate.communicate(timeout=120)
    assert gate.returncode == 0 and "gates: pass" in out, out + err
    log = next((outer.root / ".dk/runs").glob("*/gates/g.log")).read_text()
    assert "g runs inside the grant of pid" in log and "(4 slots) and takes none of its own" in log, log
    assert "waiting for gate budget" not in out + log  # one home: the inner gate is inside the outer grant
    inner_log = next((inner.root / ".dk/runs").glob("*/gates/g.log")).read_text()
    assert "inner got 2" in inner_log, inner_log  # f87126ed: "inner got 4", the whole grant


@pytest.mark.skipif(not hasattr(dkify.budget, "_ancestor"), reason="needs #906's ancestor grant")
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="red until T004: a nested gate without workers runs with the whole grant")
def test_an_undeclared_gate_in_another_home_runs_with_its_share_inside_its_ancestors_grant(tmp_path: Path) -> None:
    """#785 with the default share: the inner dkify has another DKIFY_HOME, all four of whose slots another process
    keeps. Its gate declares no `workers`; it takes none of those slots and runs with the lesser of its share and the
    grant of its ancestor, the outer gate, which declares the whole 4-slot budget of its own home."""
    (tmp_path / "inner").mkdir()
    (tmp_path / "outer").mkdir()
    other_home = tmp_path / "other-home"
    ready = tmp_path / "other.ready"
    inner = make_repo(tmp_path / "inner", GEN_TASKS, config=_gates("echo inner got $DK_GATE_WORKERS", 4))
    outer = make_repo(tmp_path / "outer", GEN_TASKS,
                      config=_gates(f"cd {inner.root} && DKIFY_HOME={other_home} {sys.executable} -m dkify gates run",
                                    4, ", workers = 4") + "budget_timeout_s = 5\n")
    holder = subprocess.Popen([sys.executable, "-c", PROTOCOL_ONLY_HOLDER, "4", str(ready)],
                              env={**outer.env, "DKIFY_HOME": str(other_home)})
    try:
        _wait_for(ready.exists, "the holder to take all four of the second home's slots")
        gate = _start(outer, "gates", "run")
        out, err = gate.communicate(timeout=120)
    finally:
        holder.kill()
        holder.wait()
    assert gate.returncode == 0 and "gates: pass" in out, out + err
    log = next((outer.root / ".dk/runs").glob("*/gates/g.log")).read_text()
    assert "ancestor" in log and "another gate budget" in log, log
    assert "waiting for gate budget" not in out + log
    inner_log = next((inner.root / ".dk/runs").glob("*/gates/g.log")).read_text()
    assert "inner got 2" in inner_log, inner_log  # without T004: "inner got 4", the ancestor's whole grant


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T005: gates list names no gate's slots")
def test_gates_list_names_each_gates_slot_request(tmp_path: Path) -> None:
    """#870: `gates list` did not say what a gate asks of the budget, and `--json` gave `null` for an undeclared gate.
    Each line now ends with its slots, a request above the budget showing all the budget can grant; `--json` gives
    every gate's request as a number and the budget's size."""
    repo = make_repo(tmp_path, GEN_TASKS, config=(
        '[gates]\npreset = "none"\nbudget = 4\nextra = [{ name = "docs", run = "true", workers = 1 }, '
        '{ name = "e2e", run = "true" }, { name = "big", run = "true", workers = 9 }]\n'))
    names = ("docs", "e2e", "big")
    lines = {line.split()[0]: line.rstrip() for line in repo.dk("gates", "list", expect=0).stdout.splitlines()
             if line.split() and line.split()[0] in names}
    assert set(lines) == set(names), lines
    for name, slots in zip(names, (1, 2, 4)):  # big asks for 9: the budget can grant 4
        assert lines[name].endswith(f"  {slots} of 4 slots"), lines[name]
    rows = [json.loads(line) for line in repo.dk("--json", "gates", "list", expect=0).stdout.splitlines()
            if line.startswith("{")]
    result = next(row for row in rows if row.get("event") == "result")
    assert {g["name"]: g["workers"] for g in result["gates"]} == {"docs": 1, "e2e": 2, "big": 9}, result["gates"]
    assert result.get("budget") == 4, result


def test_a_second_session_waits_visibly_until_the_first_gives_the_budget_back(tmp_path: Path) -> None:
    (repo_a, mark_a), (repo_b, mark_b) = _session(tmp_path, "a", ""), _session(tmp_path, "b", "")
    a = _start(repo_a, "gates", "run")
    _wait_for(mark_a.with_suffix(".workers").exists, "gate a to start")
    b = _start(repo_b, "gates", "run")
    line = b.stdout.readline()  # blocks until b reports that it is waiting
    assert "waiting for gate budget: g needs a slot, and all 4 are held by pid" in line
    assert not mark_b.with_suffix(".workers").exists()  # b's command has not started
    _finish(a, mark_a)
    assert _grant(mark_b, "gate b to write its grant") == "4"
    _finish(b, mark_b)


def test_a_task_with_no_slot_is_env_failed_and_keeps_its_work(tmp_path: Path) -> None:
    """A dkify 3.0 gate (the protocol-only holder) has the whole budget: the 3.6 gate never runs."""
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates("true", 1) + "budget_timeout_s = 1\n")
    ready = tmp_path / "ready"
    holder = subprocess.Popen([sys.executable, "-c", PROTOCOL_ONLY_HOLDER, "1", str(ready)], env=repo.env)
    try:
        _wait_for(ready.exists, "the holder to take the budget")
        repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
        repo.write("gen/a.txt", "unjudged\n")
        out = repo.dk("task", "verify", "T001", expect=1)
    finally:
        holder.kill()
        holder.wait()
    assert "env_failed" in out.stdout and "Nothing was rolled back" in out.stdout
    assert f"no slot in the machine's gate budget (1) within 1s; held by pid {holder.pid} (vitest)" in out.stdout
    assert (repo.root / "gen/a.txt").read_text() == "unjudged\n"
    line = repo.attempts()[-1]
    assert line["outcome"] == "env_failed" and line["env_category"] == "gate_budget"


def test_a_session_held_at_the_turnstile_says_so_and_then_who_holds_the_slot(tmp_path: Path) -> None:
    """#654: a first try that itself spent over a second at the turnstile found no slot and then waited
    without a word. The holder lets the turnstile go once dkify's first line is read, and dies once the
    second is: no step here depends on how long another took."""
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates("true", 1))
    ready, let_go, gate = tmp_path / "ready", tmp_path / "let-go", None
    holder = subprocess.Popen([sys.executable, "-c", PROTOCOL_ONLY_HOLDER, "1", str(ready), str(let_go)], env=repo.env)
    try:
        _wait_for(ready.exists, "the holder to take the turnstile and the slot")
        gate = _start(repo, "gates", "run")
        first = gate.stdout.readline()  # blocks until dkify says it waits, a second into the wait
        let_go.touch()
        second = gate.stdout.readline()
    finally:
        holder.kill()
        holder.wait()
        rest, err = gate.communicate(timeout=60) if gate else ("", "")
    assert "waiting for gate budget: g is at the turnstile, which another process has held for over a second" in first
    assert f"waiting for gate budget: g needs a slot, and all 1 are held by pid {holder.pid} (vitest)" in second
    assert gate.returncode == 0 and "gates: pass" in rest, rest + err


def test_a_dkify_run_inside_a_gate_runs_inside_that_gates_grant(tmp_path: Path) -> None:
    """#730: an outer gate held the whole budget and its tests ran `dkify task verify`, whose gate waited for slots
    its own parent held until budget_timeout_s. Another project, one machine: the inner gate runs in the outer grant."""
    (tmp_path / "inner").mkdir()
    (tmp_path / "outer").mkdir()
    inner = make_repo(tmp_path / "inner", GEN_TASKS, config=_gates("echo inner got $DK_GATE_WORKERS", 2))
    outer = make_repo(tmp_path / "outer", GEN_TASKS,
                      config=_gates(f"cd {inner.root} && {sys.executable} -m dkify gates run", 2) + "budget_timeout_s = 5\n")
    gate = _start(outer, "gates", "run")
    out, err = gate.communicate(timeout=120)
    assert gate.returncode == 0 and "gates: pass" in out, out + err
    log = next((outer.root / ".dk/runs").glob("*/gates/g.log")).read_text()
    assert "g runs inside the grant of pid" in log and "(2 slots) and takes none of its own" in log
    assert "waiting for gate budget" not in log  # the nested dkify has the outer's DKIFY_HOME: one machine budget
    assert "inner got 2" in next((inner.root / ".dk/runs").glob("*/gates/g.log")).read_text()
