"""dkify.proc: what dkify waits on ends with it (DKOSPLAT-99), for the sites no cheap command reaches.

An owner process calls the site in its main thread, exactly as its command does, and exits as `cli.main`
does on an interrupt. The signal goes to the owner only. Each test waits on process state, never on time.
The black-box cases (gates, teardown, task verify, plugin exec, swarm setup, tags, harness) are in
tests/acceptance/test_signals.py.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

TREE = Path(__file__).resolve().parents[1] / "fixtures" / "process_tree.py"
SIGNALS = pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])


def _wait_for(condition, what: str, limit: float = 30.0) -> None:
    deadline = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < deadline, f"timed out after {limit:.0f}s waiting for {what}"
        time.sleep(0.02)


class Tree:
    """The pids the fixture tree recorded (`<depth> <pid>` lines), and which still run: never a zombie, and
    never another test's process behind a reused pid (each command line names this tree's own pid file)."""

    def __init__(self, tmp: Path, stubborn: bool = False):
        self.file = tmp / "tree.pids"
        self.env = {"TREE_PIDS": str(self.file), "TREE_DEPTH": "3", "TREE_STUBBORN": "1" if stubborn else ""}

    def pids(self) -> dict[int, int]:
        lines = self.file.read_text().splitlines() if self.file.is_file() else []
        return {int(pid): int(depth) for depth, pid in (line.split() for line in lines)}

    def up(self) -> dict[int, int]:
        _wait_for(lambda: len(self.pids()) >= 3, "the fixture tree to start", limit=60)
        return self.pids()

    def live(self) -> list[int]:
        pids = self.pids()
        if not pids:
            return []
        out = subprocess.run(["ps", "-ww", "-o", "pid=,stat=,command=", "-p", ",".join(map(str, pids))],
                             capture_output=True, text=True).stdout
        rows = {int(r[0]): r for r in (line.split(None, 2) for line in out.splitlines()) if len(r) == 3 and r[0].isdigit()}
        return sorted(p for p in pids if p in rows and not rows[p][1].startswith("Z") and str(self.file) in rows[p][2])

    def gone(self) -> None:
        _wait_for(lambda: not self.live(), "the tree to be gone (it outlived the signalled owner)")


@pytest.fixture
def trees():
    made: list[Tree] = []
    yield lambda tmp, **kw: made.append(Tree(tmp, **kw)) or made[-1]
    for tree in made:  # a red run leaks nothing: SIGKILL, by pid, only what this test's trees started
        for pid in tree.live():
            os.kill(pid, signal.SIGKILL)


OWNER = textwrap.dedent(r"""
    import os, sys
    from pathlib import Path
    site, limit = sys.argv[1], float(sys.argv[2])
    tree = [sys.executable, sys.argv[3]]
    try:
        if site == "nudge":
            from dkify import nudge
            nudge._run(tree, "the prompt", limit, Path.cwd(), dict(os.environ))
        elif site == "gitsrc":
            from dkify import gitsrc
            gitsrc._spawn(tree, cwd=None, input=None, timeout=limit)
        else:
            from dkify import gates
            gates._spawn(" ".join(tree), Path.cwd(), dict(os.environ), int(limit))
    except KeyboardInterrupt as exc:  # cli.main
        sys.exit(getattr(exc, "status", 130))
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}")
        sys.exit(1)
""")


def _as_from_a_terminal() -> None:
    """A runner may start the tests with SIGINT ignored (a background job does): dkify keeps an ignored
    signal ignored, so the owner starts with the dispositions a terminal or a supervisor gives it."""
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.SIG_DFL)


def _owner(tmp: Path, tree: Tree, site: str, limit: float) -> subprocess.Popen:
    """Its output goes to a file: an orphan still holding a pipe must not hang the test."""
    with (tmp / "owner.out").open("w") as out:
        return subprocess.Popen([sys.executable, "-c", OWNER, site, str(limit), str(TREE)], cwd=tmp,
                                env={**os.environ, **tree.env}, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, preexec_fn=_as_from_a_terminal)


def _exit(owner: subprocess.Popen, tmp: Path) -> tuple[int, str]:
    try:
        owner.wait(timeout=60)
    except subprocess.TimeoutExpired:
        owner.kill()
        owner.wait()
        raise AssertionError(f"the owner was still running 60s later: {(tmp / 'owner.out').read_text()}") from None
    return owner.returncode, (tmp / "owner.out").read_text()


@pytest.mark.parametrize("site", ["nudge", "gitsrc"])
@SIGNALS
def test_a_signalled_owner_ends_the_tree_and_exits_128_plus_it(tmp_path, trees, site, sig) -> None:
    tree = trees(tmp_path)
    owner = _owner(tmp_path, tree, site, 300)
    tree.up()
    owner.send_signal(sig)
    code, out = _exit(owner, tmp_path)
    assert code == 128 + sig, out
    tree.gone()


@pytest.mark.timing  # the tree must be up before the 5 s run out; a starved worker can miss that
def test_a_nudge_generator_that_times_out_takes_its_tree_with_it(tmp_path, trees) -> None:
    tree = trees(tmp_path)
    owner = _owner(tmp_path, tree, "nudge", 5)
    tree.up()
    code, out = _exit(owner, tmp_path)
    assert code == 1 and "timed out after 5s" in out, out
    tree.gone()


def test_a_second_ctrl_c_during_the_grace_does_not_abort_the_teardown(tmp_path, trees) -> None:
    """The grandchild ignores SIGINT and SIGTERM. The first Ctrl-C ends the gate and its child; a second one,
    sent while the grandchild waits for its SIGKILL, used to abort that wait and leave the grandchild running."""
    tree = trees(tmp_path, stubborn=True)
    owner = _owner(tmp_path, tree, "gate", 300)
    pids = tree.up()
    owner.send_signal(signal.SIGINT)
    _wait_for(lambda: tree.live() == [p for p, depth in pids.items() if depth == 1], "only the grandchild to be left")
    owner.send_signal(signal.SIGINT)
    code, out = _exit(owner, tmp_path)
    assert code == 130, out
    tree.gone()


SPAWN_WINDOW = textwrap.dedent(r"""
    import os, signal, subprocess, sys
    from dkify import proc
    real = subprocess.Popen

    class Late(real):  # the signal lands after the fork, before run() has registered the pid
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            print(self.pid, flush=True)
            os.kill(os.getpid(), signal.SIGTERM)
            sum(range(10000))  # the handler runs here, inside Popen, if it is not held

    subprocess.Popen = Late
    try:
        proc.run(["sleep", "300"], cwd=None, watchdog=False)
    except KeyboardInterrupt as exc:  # cli.main
        sys.exit(getattr(exc, "status", 130))
""")


def test_a_signal_in_the_spawn_window_still_ends_the_child(tmp_path) -> None:
    with (tmp_path / "owner.out").open("w") as out:
        owner = subprocess.Popen([sys.executable, "-c", SPAWN_WINDOW], cwd=tmp_path, stdin=subprocess.DEVNULL,
                                 stdout=out, stderr=subprocess.STDOUT, preexec_fn=_as_from_a_terminal)
    code, text = _exit(owner, tmp_path)
    child = int(text.split()[0])
    try:
        assert code == 128 + signal.SIGTERM, text
        state = lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(child)], capture_output=True, text=True).stdout
        _wait_for(lambda: not state().strip() or state().startswith("Z"), "the child to be gone (it was orphaned)")
    finally:
        with contextlib.suppress(OSError):
            os.kill(child, signal.SIGKILL)


FAN_OUT = textwrap.dedent(r"""
    import os, signal, sys, threading, time
    from dkify import proc
    tree = [sys.executable, sys.argv[1]]

    def up():
        try:
            return len(open(os.environ["TREE_PIDS"]).read().splitlines()) >= 3
        except FileNotFoundError:
            return False

    def lane(i):
        if i == 0:  # the kernel's choice, made certain: the SIGTERM is taken by a lane's thread, not the main one
            while not up():
                time.sleep(0.02)
            signal.pthread_kill(threading.get_ident(), signal.SIGTERM)
            return proc.run(["sleep", "300"], cwd=None)[0]
        return proc.run(tree, cwd=None)[0]

    try:
        proc.fan_out(lane, [0, 1])
    except KeyboardInterrupt as exc:  # cli.main
        sys.exit(getattr(exc, "status", 130))
""")


def test_a_signal_a_lane_thread_takes_still_ends_every_group(tmp_path, trees) -> None:
    """Linux may hand a process-directed SIGTERM to any thread, and CPython runs the Python handler only in the
    main thread. Parked in `Future.result()` (a ThreadPoolExecutor's map), the main thread never woke to run it:
    no group was ended, the lanes waited on their children forever, and dkify hung (CI, 3.14 on Linux)."""
    tree = trees(tmp_path)
    with (tmp_path / "owner.out").open("w") as out:
        owner = subprocess.Popen([sys.executable, "-c", FAN_OUT, str(TREE)], cwd=tmp_path,
                                 env={**os.environ, **tree.env}, stdin=subprocess.DEVNULL, stdout=out,
                                 stderr=subprocess.STDOUT, preexec_fn=_as_from_a_terminal)
    tree.up()
    code, text = _exit(owner, tmp_path)
    assert code == 128 + signal.SIGTERM, text
    tree.gone()


def _running(pid: int) -> bool:
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and not out.startswith("Z")


@pytest.mark.parametrize("left_the_group", [False, True], ids=["in-group", "setsid"])
def test_a_leader_that_exits_returns_though_a_leaked_child_holds_its_pipes(tmp_path, left_the_group) -> None:
    """#720: pytest printed "892 passed in 335.65s" and `task verify` returned 30 minutes later, at its timeout:
    communicate() waited for EOF on pipes a leftover child still held. The child here keeps stdout and stderr
    (no redirect); one still in the group is ended, and one that left it (setsid) is no longer read."""
    from dkify import proc

    child = f"{sys.executable} -c 'import os, time; {'os.setsid(); ' if left_the_group else ''}time.sleep(300)'"
    code, out, err, timed_out = proc.run(f"{child} & echo $!; echo bye >&2; exit 3", cwd=tmp_path, timeout=120)
    pid = int(out.split()[0])
    try:
        assert (code, err, timed_out) == (3, b"bye\n", False)
        if not left_the_group:
            _wait_for(lambda: not _running(pid), "the leaked child to be ended with its group")
    finally:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


def test_watchdog_cold_venv_startup_preserves_runtime_bytes(tmp_path, monkeypatch) -> None:
    """-I ignores the parent's bytecode setting, including during .pth startup imports."""
    import venv
    from dkify import proc

    environment = tmp_path / "cold-venv"
    venv.EnvBuilder(with_pip=False).create(environment)
    site = next(environment.glob("lib/python*/site-packages"))
    marker = tmp_path / "startup-executed"
    (site / "cold_probe.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('started')\n")
    (site / "cold_probe.pth").write_text("import cold_probe\n")

    def snapshot():
        return {str(p.relative_to(environment)): (p.read_bytes(), p.stat().st_mode)
                for p in environment.rglob("*") if p.is_file()}

    before = snapshot()
    assert not list(environment.rglob("*.pyc"))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setattr(sys, "executable", str(environment / "bin/python"))
    real_popen, spawned = subprocess.Popen, []

    def capture(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        spawned.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", capture)
    code, out, err, timed_out = proc.run(["/bin/echo", "child"], cwd=tmp_path, timeout=30)
    assert (code, out, err, timed_out) == (0, b"child\n", b"", False)
    assert len(spawned) == 2
    # Wait on the actual released watchdog: proc.run deliberately does not wait
    # for interpreter startup, so an immediate snapshot could miss the write.
    assert spawned[-1].wait(timeout=30) == 0
    assert marker.read_text() == "started"
    assert snapshot() == before
