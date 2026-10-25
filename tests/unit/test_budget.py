"""The machine-wide gate budget (DKOSPLAT-101), and the `dk.gate-budget.v1` files it shares with dkify 3.0.

2026-10-06: a 14-core Mac reached load 36 while one task's `pytest -n auto` (fourteen workers) ran beside
two Vitest gates from other sessions. No test here depends on timing luck: each waits for a condition
(a file a process wrote), and the only timeout is the budget's own, where a test asserts a wait fails.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from dkify import budget, gates, paths

#: The other dkify line's CLI, reduced to the protocol and nothing else: no dkify import. dkify 3.0
#: (`release/3.0`) has the same test against its own implementation; that pair is what proves a 3.0
#: and a 3.6 CLI on one machine share one budget.
PROTOCOL_ONLY_HOLDER = textwrap.dedent(r"""
    import fcntl, json, os, sys, time
    from pathlib import Path
    want, ready = int(sys.argv[1]), Path(sys.argv[2])
    stuck = Path(sys.argv[3]) if len(sys.argv) > 3 else None  # keep the turnstile until this file exists
    directory = Path(os.environ["DKIFY_HOME"]) / "gate-budget"
    directory.mkdir(parents=True, exist_ok=True)
    held, end = [], time.monotonic() + 60
    with (directory / "turnstile.lock").open("a") as turnstile:
        fcntl.flock(turnstile, fcntl.LOCK_EX)
        for i in range(want):
            slot = (directory / f"slot-{i:03d}.lock").open("a+")
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            slot.seek(0); slot.truncate()
            slot.write(json.dumps({"format": "dk.gate-budget.v1", "pid": os.getpid(), "host": "other-line",
                                   "gate": "vitest", "task": "T9", "since": "now"}))
            slot.flush()
            held.append(slot)
        if stuck:
            ready.write_text("held")
            while not stuck.exists() and time.monotonic() < end:
                time.sleep(0.02)
        fcntl.flock(turnstile, fcntl.LOCK_UN)
    ready.write_text("held")
    time.sleep(max(0, end - time.monotonic()))
""")


@pytest.fixture(autouse=True)
def _own_dk_home(tmp_path_factory, monkeypatch):
    """Gates take slots under `<dk home>/gate-budget/` (DKOSPLAT-101): never the real ~/.dk. The grant this
    suite inherited, when it runs as a gate itself, must not count as a "smaller inherited value", nor its holder."""
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path_factory.mktemp("dkhome")))
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    monkeypatch.delenv("DK_GATE_SLOT_PID", raising=False)


def _wait_for(condition, what: str, limit: float = 60.0) -> None:
    deadline = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.02)


@pytest.fixture
def holder(tmp_path):
    """Start a protocol-only process holding the first N slots; killed at teardown."""
    started: list[subprocess.Popen] = []

    def start(slots: int, stuck: Path | None = None) -> subprocess.Popen:
        ready = tmp_path / f"holder-{len(started)}.ready"
        proc = subprocess.Popen([sys.executable, "-c", PROTOCOL_ONLY_HOLDER, str(slots), str(ready), *([str(stuck)] if stuck else [])])
        started.append(proc)
        _wait_for(ready.exists, "the holder to take its slots")
        return proc

    yield start
    for proc in started:
        proc.kill()
        proc.wait()


def cfg(size: int, timeout: int = 1) -> dict:
    return {"gates": {"budget": size, "budget_timeout_s": timeout}}


@pytest.mark.parametrize("cpus,expected", [(14, 7), (15, 7), (2, 1), (1, 1), (None, 1)])
def test_the_default_is_half_the_cores_rounded_down_and_at_least_one(monkeypatch, cpus, expected) -> None:
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    assert budget.size({}) == budget.size({"gates": {"budget": 0}}) == expected
    assert budget.size({"gates": {"budget": 3}}) == 3


def test_a_gate_gets_at_least_one_slot_and_never_more_than_it_asked_for() -> None:
    with budget.hold(cfg(4), "pytest", 3, {}) as first, budget.hold(cfg(4), "vitest", 3, {}) as second:
        assert (first, second) == (3, 1)
    with budget.hold(cfg(4), "pytest", None, {}) as whole, pytest.raises(TimeoutError):
        assert whole == 4
        with budget.hold(cfg(4), "second", 1, {}):
            pass
    with budget.hold(cfg(4), "big", 99, {}) as capped:
        assert capped == 4


def test_a_full_budget_waits_says_so_once_and_then_fails_loudly(holder, capsys) -> None:
    other = holder(2)
    with pytest.raises(TimeoutError) as raised, budget.hold(cfg(2), "pytest", None, {}):
        pass
    assert f"no slot in the machine's gate budget (2) within 1s; held by pid {other.pid} (T9 vitest)" in str(raised.value)
    out = capsys.readouterr().out
    assert out.count("waiting for gate budget: pytest needs a slot, and all 2 are held by") == 1


AT_TURNSTILE = "waiting for gate budget: pytest is at the turnstile, which another process has held for over a second"


class Said(list):
    """The lines a waiting gate printed. `turnstile` is a file that exists once one of them is about the
    turnstile: a stuck holder lets go when it sees it, so the second it waited is the waiter's own clock.
    `on_slots` is called once a line names who holds the slots."""

    def __init__(self, turnstile: Path) -> None:
        super().__init__()
        self.turnstile, self.on_slots = turnstile, lambda: None


@pytest.fixture
def said(tmp_path, monkeypatch) -> Said:
    lines, event = Said(tmp_path / "said-turnstile"), budget.emit.event

    def record(kind: str, message: str = "", /, **data) -> None:
        event(kind, message, **data)
        lines.append(message.strip())
        lines.turnstile.touch() if "turnstile" in message else lines.on_slots()

    monkeypatch.setattr(budget.emit, "event", record)
    return lines


def test_a_first_try_held_over_a_second_at_the_turnstile_still_says_what_it_waits_for(holder, said) -> None:
    """#654: the line was printed only while `waited < 1`, so a first try that itself spent over a second at
    the turnstile found no slot and then waited without a word."""
    other = holder(2, stuck=said.turnstile)  # both slots, and the turnstile until the waiter says it is there
    said.on_slots = other.kill  # it has said who holds them: now they come free
    with budget.hold(cfg(2, timeout=60), "pytest", None, {}) as got:
        assert got == 2
    assert said == [AT_TURNSTILE, f"waiting for gate budget: pytest needs a slot, and all 2 are held by pid {other.pid} (T9 vitest)"]


def test_a_turnstile_that_is_never_given_back_fails_the_wait_at_the_limit(tmp_path: Path, holder, said) -> None:
    """Under a blocking flock this wait had no line and no end: `budget_timeout_s` did not cover it."""
    holder(0, stuck=tmp_path / "never")  # no slot, only the turnstile, for as long as it lives
    result = _run(tmp_path, gates.Gate("pytest", f"touch {tmp_path}/ran"), cfg(1, timeout=2))
    assert (result.outcome, result.env_category, result.exit) == ("unavailable", "gate_budget", None)
    assert "no slot in the machine's gate budget (1) within 2s; another process holds its turnstile" in result.reason
    assert said == [AT_TURNSTILE] and not (tmp_path / "ran").exists()


def test_giving_the_budget_back_at_a_held_turnstile_says_so_too(holder, said) -> None:
    with budget.hold(cfg(1), "pytest", None, {}) as got:
        holder(0, stuck=said.turnstile)  # takes the turnstile while this gate runs
    assert got == 1 and said == [AT_TURNSTILE]
    assert (paths.dk_home() / "gate-budget" / "slot-000.lock").read_text() == "{}"


def test_a_protocol_only_holder_shares_the_budget(holder) -> None:
    """Both directions: its slots count here, and what this side writes is what the protocol says."""
    holder(3)
    directory = paths.dk_home() / "gate-budget"
    with budget.hold(cfg(4), "pytest", None, {"DK_TASK_ID": "T001", "DK_RUN_ID": "r1"}) as mine:
        assert mine == 1  # slots 0-2 are the other CLI's: 3 + 1, one budget
        record = json.loads((directory / "slot-003.lock").read_text())
        assert record["format"] == budget.FORMAT == "dk.gate-budget.v1"
        assert {"pid", "host", "gate", "since"} <= set(record) and record["pid"] == os.getpid()
        with (directory / "slot-003.lock").open("a+") as probe, pytest.raises(BlockingIOError):
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)  # a plain flock(2) conflicts
    assert (directory / "slot-003.lock").read_text() == "{}"


def test_a_sigkilled_holder_frees_its_slots_at_once(holder, capsys) -> None:
    other = holder(4)
    with pytest.raises(TimeoutError), budget.hold(cfg(4), "blocked", None, {}):
        pass
    capsys.readouterr()
    other.send_signal(signal.SIGKILL)
    other.wait(timeout=10)
    with budget.hold(cfg(4), "after", None, {}) as got:
        assert got == 4
    assert "waiting" not in capsys.readouterr().out  # first try: the kernel dropped the locks


def test_the_grant_reaches_the_runners_and_never_raises_a_smaller_inherited_value() -> None:
    env = gates.budget_env({"PATH": "/bin"}, 4)
    assert env["DK_GATE_WORKERS"] == env["PYTEST_XDIST_AUTO_NUM_WORKERS"] == "4" and env["PATH"] == "/bin"
    assert gates.budget_env({"PYTEST_XDIST_AUTO_NUM_WORKERS": "2"}, 4)["PYTEST_XDIST_AUTO_NUM_WORKERS"] == "2"
    assert gates.budget_env({"PYTEST_XDIST_AUTO_NUM_WORKERS": "9"}, 4)["PYTEST_XDIST_AUTO_NUM_WORKERS"] == "4"
    assert not any(key.startswith("VITEST_") for key in env)  # they raise `fileParallelism: false`


def test_a_gate_declares_its_request_and_zero_is_refused(tmp_path: Path) -> None:
    extra = [{"name": "lint", "run": "true", "workers": 1}]
    assert gates.configured(tmp_path, {"gates": {"preset": "none", "extra": extra}})[1][0].workers == 1
    assert gates.Gate("pytest", "pytest").workers is None
    for bad in (0, "2", 1.5):
        with pytest.raises(gates.GateConfigError, match="workers must be a whole number"):
            gates.configured(tmp_path, {"gates": {"preset": "none", "extra": [{**extra[0], "workers": bad}]}})


def _run(tmp_path: Path, gate: gates.Gate, config: dict) -> gates.GateResult:
    return gates.run_one(tmp_path, gate, run_id="r1", changed=[], env=gates.gate_env(tmp_path, {}), cfg=config)


def test_the_gate_command_is_told_its_grant(tmp_path: Path) -> None:
    gate = gates.Gate("env", f'echo "$DK_GATE_WORKERS $PYTEST_XDIST_AUTO_NUM_WORKERS" > {tmp_path}/got', workers=2)
    assert _run(tmp_path, gate, cfg(4)).passed
    assert (tmp_path / "got").read_text().split() == ["2", "2"]


def test_a_gate_with_no_slot_is_unavailable_and_never_ran(tmp_path: Path, holder) -> None:
    other = holder(1)
    result = _run(tmp_path, gates.Gate("pytest", f"touch {tmp_path}/ran"), cfg(1))
    assert (result.outcome, result.env_category, result.exit) == ("unavailable", "gate_budget", None)
    assert f"no slot in the machine's gate budget (1) within 1s; held by pid {other.pid}" in result.reason
    assert not (tmp_path / "ran").exists()


#: A waiter of either line that queued first: it holds its ticket until killed.
TICKET = textwrap.dedent(r"""
    import fcntl, sys
    from pathlib import Path
    ticket = open(sys.argv[1], "a")
    fcntl.flock(ticket, fcntl.LOCK_EX)
    Path(sys.argv[2]).write_text("queued")
    sys.stdin.read()
""")


def test_free_slots_go_to_the_waiter_queued_first(tmp_path: Path, said) -> None:
    """#734: a 1-slot docs gate waited 600s while full-budget pytest gates took every freed slot in turn. A newcomer
    now takes nothing while an earlier live ticket waits, though both slots are free; a dead waiter's ticket is no
    one's turn, and goes."""
    directory = paths.dk_home() / "gate-budget"
    directory.mkdir(parents=True)
    dead = directory / f"wait-{1:020d}-1.lock"
    dead.touch()
    with budget.hold(cfg(2), "pytest", None, {}) as got:
        assert got == 2 and said == [] and not dead.exists()
    ready = tmp_path / "queued"
    earlier = subprocess.Popen([sys.executable, "-c", TICKET, str(directory / f"wait-{2:020d}-1.lock"), str(ready)],
                               stdin=subprocess.PIPE)
    _wait_for(ready.exists, "the earlier waiter to take its ticket")
    said.on_slots = lambda: earlier.stdin.close()  # it has said whose turn it is: the earlier waiter is served, and goes
    with budget.hold(cfg(2, timeout=60), "docs", 1, {}) as got:
        assert got == 1
    earlier.wait(timeout=10)
    assert said == ["waiting for gate budget: docs needs a slot, and an earlier waiter is first in line"]
    assert not list(directory.glob("wait-*"))  # its own ticket went with the grant


def test_a_waiter_that_gives_up_leaves_no_ticket_and_a_3_0_holder_still_shares(holder) -> None:
    other = holder(1)
    with pytest.raises(TimeoutError, match=f"held by pid {other.pid}"), budget.hold(cfg(1), "docs", 1, {}):
        pass
    assert not list((paths.dk_home() / "gate-budget").glob("wait-*"))


def test_a_nested_gate_runs_inside_its_live_holders_grant(tmp_path: Path, said) -> None:
    """#730: an outer pytest gate held every slot and its tests ran `dkify task verify`, whose gate waited for the
    slots its own parent held: a deadlock until budget_timeout_s. Its children are told who holds the grant."""
    with budget.hold(cfg(2), "pytest", None, {}) as outer:
        env = gates.budget_env({}, outer)
        assert env["DK_GATE_SLOT_PID"] == str(os.getpid())
        with budget.hold(cfg(2), "verify", None, env) as inner:
            assert (inner, inner.holder) == (2, os.getpid())
            assert gates.budget_env({}, inner)["DK_GATE_SLOT_PID"] == str(os.getpid())  # and theirs, in turn
        with budget.hold(cfg(2), "lint", 1, env) as one:
            assert one == 1
    assert said == [f"gate budget: verify runs inside the grant of pid {os.getpid()} (2 slots) and takes none of its own",
                    f"gate budget: lint runs inside the grant of pid {os.getpid()} (2 slots) and takes none of its own"]


def test_a_stale_slot_pid_never_bypasses_the_budget(holder) -> None:
    """A dead pid, a live one that holds no slot, and another host's holder: each waits like any gate."""
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    other = holder(1)  # its record names host "other-line"
    for pid in (gone.pid, os.getpid(), other.pid, "", "x1"):
        with pytest.raises(TimeoutError), budget.hold(cfg(1), "verify", None, {"DK_GATE_SLOT_PID": str(pid)}):
            pass


# --- #785 / feature 829: a live proper ancestor's grant covers a nested gate in any budget directory ---------------

RED_829 = "red until T004: a live ancestor's grant does not yet cover a nested gate in another budget"


def _grant_of_ancestor(config: dict, context: dict, want: int | None = None) -> tuple[int, int]:
    """(workers, holder) of the grant, or an AssertionError when the wait times out (the red, not an error)."""
    try:
        with budget.hold(config, "pytest", want, context) as got:
            return int(got), got.holder
    except TimeoutError as err:
        raise AssertionError(f"queued instead of running inside the ancestor's grant: {err}") from err


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_829)
def test_a_nested_gate_inside_a_live_ancestors_grant_never_queues(holder, said) -> None:
    """#785 (research/repro_785.py): another repository's gate holds this DKIFY_HOME's whole budget; the asking
    process's parent stands in for the outer gate's dkify: alive, an ancestor, holding no slot here."""
    holder(1)
    outer = os.getppid()
    context = {"DK_GATE_SLOT_PID": str(outer), "DK_GATE_WORKERS": "2"}
    workers, owner = _grant_of_ancestor(cfg(1, timeout=2), context)
    assert owner == outer and 1 <= workers <= 2
    text = " ".join(said)
    assert "ancestor" in text and str(outer) in text and "another gate budget" in text, said


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_829)
@pytest.mark.parametrize("workers,expected", [(None, 1), ("x", 1), ("0", 1), ("3", 2)])
def test_an_ancestor_grant_caps_workers(holder, workers, expected) -> None:
    """The ancestor's grant size is DK_GATE_WORKERS when a positive integer, else 1; never more than asked for."""
    holder(2)
    context = {"DK_GATE_SLOT_PID": str(os.getppid())}
    if workers is not None:
        context["DK_GATE_WORKERS"] = workers
    got, owner = _grant_of_ancestor(cfg(2, timeout=2), context, want=2)
    assert (got, owner) == (expected, os.getppid())


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_829)
def test_the_parent_map_knows_this_process() -> None:
    assert hasattr(budget, "_parents"), "budget._parents does not exist yet"
    assert budget._parents()[os.getpid()] == os.getppid()


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_829)
def test_unknown_parents_wait(holder, monkeypatch) -> None:
    """Without `ps` (or an unreadable /proc) no pid is a known ancestor: the gate waits as today, never bypasses."""
    assert hasattr(budget, "_parents"), "budget._parents does not exist yet"
    holder(1)
    monkeypatch.setattr(budget, "_parents", lambda: {})
    context = {"DK_GATE_SLOT_PID": str(os.getppid()), "DK_GATE_WORKERS": "2"}
    with pytest.raises(TimeoutError):
        with budget.hold(cfg(1), "pytest", None, context):
            pass


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_829)
def test_the_common_path_never_lists_processes(monkeypatch) -> None:
    """No DK_GATE_SLOT_PID, and a holder whose slots are in this directory, both get their grant without the
    process listing."""
    assert hasattr(budget, "_ancestor"), "budget._ancestor does not exist yet"

    def listed(*args, **kwargs):
        raise AssertionError("the common path listed processes")

    monkeypatch.setattr(budget, "_ancestor", listed)
    with budget.hold(cfg(2), "pytest", None, {}) as outer:
        assert outer >= 1
        env = gates.budget_env({}, outer)
        with budget.hold(cfg(2), "verify", None, env) as inner:
            assert (inner, inner.holder) == (outer, os.getpid())
