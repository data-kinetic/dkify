"""A gate's whole process tree ends with it: exit, timeout, Ctrl-C, dkify killed (DKOSPLAT-102).

`gates._spawn` already led its own session and SIGKILLed the group on a timeout. Nothing else was
covered: a gate that exited left its children, and a Ctrl-C, a SIGTERM or a SIGKILL of dkify left
the whole tree (measured on 2026-10-06: 2, 3, 3 and 3 live processes). Every gate here has a
GRANDCHILD that ignores SIGTERM. Each test waits for a condition, never for time to pass.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from dkify import gates, proc


def _wait_for(condition, what: str, limit: float = 60.0) -> None:
    deadline = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.02)


def _stubborn(tmp: Path, then: str = "wait") -> str:
    """The gate's shell records its pid (its group: it leads a session), starts a grandchild that
    ignores SIGTERM and records its own, then runs `then`."""
    return (f"echo $$ > {tmp}/leader; "
            f"sh -c 'trap \"\" TERM; echo $$ > {tmp}/grandchild; while :; do sleep 0.05; done' "
            f"</dev/null >/dev/null 2>&1 & "
            f"while [ ! -s {tmp}/grandchild ]; do sleep 0.02; done; {then}")


def _pids(tmp: Path) -> tuple[int, int]:
    return int((tmp / "leader").read_text()), int((tmp / "grandchild").read_text())


def _live_members(pgid: int) -> list[int]:
    out = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,stat="], capture_output=True, text=True, check=True).stdout
    rows = (line.split() for line in out.splitlines())
    return [int(r[0]) for r in rows if len(r) >= 3 and int(r[1]) == pgid and not r[2].startswith("Z")]


@pytest.fixture
def cleanup(tmp_path: Path):
    """SIGKILL anything a failing test leaves behind, so a red run leaks nothing either: by pid, and only a live
    member whose command names this test's tmp_path. By teardown a passing test's leader pid may lead someone
    else's group (a busy CI container wraps its pids), and a killpg on it ended that group instead."""
    groups: list[int] = []
    yield groups
    for pgid in groups:
        members = _live_members(pgid)
        out = subprocess.run(["ps", "-ww", "-o", "pid=,command=", "-p", ",".join(map(str, members))], capture_output=True,
                             text=True).stdout if members else ""
        for pid, _, command in (line.strip().partition(" ") for line in out.splitlines()):
            if pid.isdigit() and str(tmp_path) in command:
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except OSError:
                    pass


def test_a_timed_out_gate_takes_its_whole_group_with_it(tmp_path: Path, cleanup) -> None:
    code, out, err, timed_out = gates._spawn(_stubborn(tmp_path), tmp_path, dict(os.environ), 1)
    leader, _ = _pids(tmp_path)
    cleanup.append(leader)
    assert timed_out and leader != os.getpgid(0)
    assert _live_members(leader) == []


def test_whatever_a_passing_gate_leaves_running_goes_with_it(tmp_path: Path, cleanup) -> None:
    code, *_ = gates._spawn(_stubborn(tmp_path, then="exit 0"), tmp_path, dict(os.environ), 60)
    leader, _ = _pids(tmp_path)
    cleanup.append(leader)
    assert code == 0
    assert _live_members(leader) == []  # the grandchild ignored SIGTERM; SIGKILL followed


def test_a_failing_gate_keeps_its_exit_code_and_output(tmp_path: Path) -> None:
    assert gates._spawn("echo out; echo err >&2; exit 3", tmp_path, dict(os.environ), 30) == (3, "out\n", "err\n", False)


#: dkify running one command in its main thread, as `task verify` and `swarm prepare` do.
OWNER = textwrap.dedent(r"""
    import os, sys
    from pathlib import Path
    from dkify import gates, swarm
    tmp, command = Path(sys.argv[2]), sys.argv[3]
    if sys.argv[1] == "gate":
        gates._spawn(command, tmp, dict(os.environ), 300)
    else:
        with (tmp / "setup.log").open("w") as log:
            swarm._shell(command, tmp, dict(os.environ), 300, log)
""")


@pytest.mark.parametrize("kind,sig", [("gate", signal.SIGINT), ("gate", signal.SIGTERM), ("gate", signal.SIGKILL),
                                      ("setup", signal.SIGINT)],
                         ids=["gate-ctrl-c", "gate-sigterm", "gate-sigkill", "worktree-setup-ctrl-c"])
def test_the_command_dies_with_the_dkify_process_that_owns_it(tmp_path: Path, cleanup, kind, sig) -> None:
    """Ctrl-C unwinds through `end_group`. SIGTERM and SIGKILL run no Python at all: the watchdog sees
    its pipe close and ends the group itself."""
    owner = subprocess.Popen([sys.executable, "-c", OWNER, kind, str(tmp_path), _stubborn(tmp_path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_for(lambda: (tmp_path / "grandchild").is_file() and (tmp_path / "grandchild").read_text().strip(),
                  "the grandchild to start")
        leader, _ = _pids(tmp_path)
        cleanup.append(leader)
        assert _live_members(leader), "the command should be running"
        owner.send_signal(sig)
        owner.wait(timeout=60)
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait()
    _wait_for(lambda: not _live_members(leader), "the group to empty", limit=30)


def test_a_group_of_zombies_is_not_alive() -> None:
    zombie = subprocess.Popen(["true"], start_new_session=True)
    try:
        _wait_for(lambda: not _live_members(zombie.pid), "the leader to exit")
        started = time.monotonic()
        assert proc.alive(zombie.pid) is False  # dead, only not yet reaped
        proc.end_groups([zombie.pid])
        assert time.monotonic() - started < 1
    finally:
        zombie.wait()


def test_a_group_that_will_not_empty_is_said_loudly(monkeypatch, capsys) -> None:
    clock = iter(range(0, 10_000, 3))
    monkeypatch.setattr(proc, "alive", lambda pgid: True)
    monkeypatch.setattr(proc.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(proc.time, "sleep", lambda s: None)
    monkeypatch.setattr(proc.os, "killpg", lambda pgid, sig: None)
    proc.end_groups([424242], grace=1.0)
    assert "process group 424242 still has live members after SIGKILL" in capsys.readouterr().err
