"""An agent CLI as a child the pipeline owns on every exit path. [NOLOG]

#349. `dkify auto run` died during dk-plan with nothing on stdout or stderr, and its
`claude -p` went on writing into the feature directory under ppid 1 for ten more minutes.
Two things allowed that, and this module is the fix for both:

* SIGTERM and SIGHUP had their default disposition, so either one ended the interpreter
  on the spot: no `finally`, no record closed, no word on stderr. `interrupts()` turns
  them into an exception in the main thread, the way SIGINT already is, so the ordinary
  unwinding closes the ledger and says what happened.
* The agent shared its parent's process group and nothing tied its life to the parent's.
  `run()` starts it as the leader of its own session, so a terminal's signals reach the
  parent only (which then decides) and one `killpg` reaches everything the agent forked.
  Every exit path ends in `terminate()`: SIGTERM to the group, a grace period, SIGKILL.
  SIGKILL of the parent runs no Python at all, so a watchdog process, in a session of its
  own, holds the read end of a pipe only the parent writes to. EOF without the parent's
  release line means the parent is gone, and the watchdog terminates the group itself.

A second Ctrl-C during the grace period skips straight to SIGKILL (#312/#324: a deliberate
double interrupt still ends things now).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

#: Seconds between SIGTERM and SIGKILL for the agent's process group.
GRACE_S = 5.0

_HANDLED = (signal.SIGTERM, signal.SIGHUP)


class Interrupted(BaseException):
    """SIGTERM or SIGHUP, raised where the main thread was, as SIGINT raises KeyboardInterrupt.

    A BaseException for the same reason KeyboardInterrupt is one: an `except Exception`
    written for ordinary failures must not swallow a request to stop.
    """

    def __init__(self, signum: int):
        self.signum = signum
        super().__init__(f"interrupted by {signal.Signals(signum).name}")


def is_interrupt(exc: BaseException) -> bool:
    return isinstance(exc, (KeyboardInterrupt, Interrupted))


def describe(exc: BaseException) -> str:
    """One line for stderr and the ledger's `error`."""
    if isinstance(exc, Interrupted):
        return str(exc)
    if isinstance(exc, KeyboardInterrupt):
        return "interrupted by SIGINT"
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def exit_code(exc: BaseException) -> int:
    """The shell's convention, so a supervisor can tell a signal from a failure."""
    if isinstance(exc, Interrupted):
        return 128 + exc.signum
    if isinstance(exc, KeyboardInterrupt):
        return 128 + signal.SIGINT
    return 1


@contextmanager
def interrupts():
    """Raise `Interrupted` on SIGTERM/SIGHUP for the duration. Main thread only.

    A signal already set to SIG_IGN is left alone: `nohup dkify auto run` asked for
    SIGHUP to be ignored, and that choice outranks ours.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def _raise(signum, _frame):
        raise Interrupted(signum)

    previous = {}
    for sig in _HANDLED:
        try:
            if signal.getsignal(sig) is signal.SIG_IGN:
                continue
            previous[sig] = signal.signal(sig, _raise)
        except (OSError, ValueError):
            continue
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _signal_group(pgid: int, sig: int) -> bool:
    """False once nothing in the group is left to signal."""
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def terminate(proc: subprocess.Popen, grace: float | None = None) -> None:
    """SIGTERM the agent's process group, wait up to `grace`, then SIGKILL it, and reap.

    An interrupt that lands while this waits (the second Ctrl-C) is the operator saying
    "now": it escalates to SIGKILL immediately instead of escaping half-way through.
    """
    grace = GRACE_S if grace is None else grace
    pgid = proc.pid
    if _signal_group(pgid, signal.SIGTERM):
        deadline = time.monotonic() + grace
        try:
            while proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
        except (KeyboardInterrupt, Interrupted):
            pass
    _signal_group(pgid, signal.SIGKILL)
    try:
        proc.wait(timeout=grace)
    except (subprocess.TimeoutExpired, KeyboardInterrupt, Interrupted):
        pass


_WATCHDOG = r"""
import os, signal, sys, time
for sig in (signal.SIGINT, signal.SIGHUP):
    signal.signal(sig, signal.SIG_IGN)
pgid, grace = int(sys.argv[1]), float(sys.argv[2])
seen = b""
while True:
    try:
        chunk = os.read(0, 64)
    except InterruptedError:
        continue
    if not chunk:
        break
    seen += chunk
if seen.startswith(b"released"):
    sys.exit(0)
def signal_group(sig):
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        return False
    return True
if signal_group(signal.SIGTERM):
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and signal_group(0):
        time.sleep(0.05)
    signal_group(signal.SIGKILL)
"""


def _watch(pgid: int) -> subprocess.Popen | None:
    """A watchdog that outlives a SIGKILLed parent. Best effort: no watchdog, no failure."""
    try:
        return subprocess.Popen(
            [sys.executable, "-I", "-c", _WATCHDOG, str(pgid), str(GRACE_S)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return None


def _release(watchdog: subprocess.Popen | None) -> None:
    if watchdog is None:
        return
    try:
        watchdog.stdin.write(b"released\n")
        watchdog.stdin.close()
    except OSError:
        pass
    try:
        watchdog.wait(timeout=5)
    except subprocess.TimeoutExpired:
        watchdog.kill()


def run(argv, *, cwd=None, input=None, timeout=None, env=None) -> tuple[str, str, int]:
    """`subprocess.run(capture_output=True, text=True)` for an agent, owned on every path.

    Returns `(stdout, stderr, returncode)`. Raises `subprocess.TimeoutExpired` carrying
    the output collected so far, `FileNotFoundError` for a missing binary, and re-raises
    anything that interrupts the wait, always after the agent's group is gone.
    """
    proc = subprocess.Popen(
        argv, cwd=cwd, env=env, text=True,
        stdin=subprocess.PIPE if input is not None else None,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=True,
    )
    watchdog = _watch(proc.pid)
    try:
        try:
            stdout, stderr = proc.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            terminate(proc)
            try:
                stdout, stderr = proc.communicate(timeout=GRACE_S)
            except (subprocess.TimeoutExpired, ValueError, OSError):
                stdout, stderr = "", ""
            raise subprocess.TimeoutExpired(argv, timeout, output=stdout, stderr=stderr) from None
        except BaseException:
            terminate(proc)
            raise
        # The agent exited; anything it left running in its group (an MCP server, a
        # background tool) goes with it.
        if _signal_group(proc.pid, 0):
            terminate(proc, grace=1.0)
        return stdout, stderr, proc.returncode
    finally:
        _release(watchdog)
