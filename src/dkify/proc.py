"""The children dkify waits on: each leads a session of its own, and every way out ends its whole group.

DKOSPLAT-99: a SIGTERM to `dkify plugin exec` ran no Python and left uv, the plugin and its children running;
a Ctrl-C SIGKILLed uv alone and orphaned the rest. DKOSPLAT-102 had fixed the gates; this is the same for
every long-lived child. `run()` starts the child as the leader of a new session, so one killpg reaches
everything it starts and a terminal's Ctrl-C reaches only dkify. While dkify waits (`interruptible`), SIGINT,
SIGTERM and SIGHUP raise `Signalled`, a KeyboardInterrupt, so every `finally` runs as for a Ctrl-C; on the way
out each group gets that same signal, GRACE seconds, then SIGKILL, and a second signal waits for that. A
watchdog in its own session ends the group if dkify dies without unwinding (SIGKILL, a crash). The command
then reports the interruption and exits 128 + the signal. Threads that start children run under `fan_out`.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from dkify import emit

GRACE = 5.0  # seconds from the forwarded signal to SIGKILL
DRAIN = 1.0  # seconds run() reads a pipe a descendant holds once the leader has exited (#720)
POLL = 0.05  # the longest the main thread sleeps while fan_out's threads run
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
_live: set[int] = set()  # the groups run() waits on, in any thread
_released: list[subprocess.Popen] = []  # watchdogs told to exit, not yet reaped
_unwinding = False  # the main thread is ending groups for a signal: a later one waits for that (it is bounded)
_spawning = False  # the main thread is between fork and registering the pid: a signal waits in _pending for that
_pending: list[int] = []
_stopped = 0  # the signal the main thread unwound for: from then on no other thread starts a child


class Signalled(KeyboardInterrupt):
    """SIGINT, SIGTERM or SIGHUP while dkify waited on a child. `status` is the conventional exit code."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum, self.name, self.status = signum, signal.Signals(signum).name, 128 + signum


def _raise(signum, frame) -> None:
    if _spawning:
        _pending.append(signum)
    elif not _unwinding:
        raise Signalled(signum)


def alive(pgid: int) -> bool:
    """Whether process group `pgid` has a live member. A zombie is not one: Linux answers killpg for it
    (macOS says EPERM), and an orphan's zombie outlasts us under a PID 1 that does not reap."""
    try:
        os.killpg(pgid, 0)
    except OSError:
        return False
    if not os.path.isdir("/proc/self"):
        return True
    for name in filter(str.isdigit, os.listdir("/proc")):
        try:
            state, _ppid, pgrp = Path(f"/proc/{name}/stat").read_text().rsplit(")", 1)[1].split()[:3]
        except (OSError, ValueError):
            continue
        if int(pgrp) == pgid and state != "Z":
            return True
    return False


def end_groups(pgids: list[int], sig: int = signal.SIGTERM, grace: float = GRACE) -> None:
    """End whole process groups: `sig`, up to `grace` seconds, SIGKILL, then wait until no live member is left,
    and say so if one is. Killing the shell alone left a gate's test runner and its workers running after a
    Ctrl-C, after the gate exited, and after dkify itself was killed."""
    for send, limit in ((sig, grace), (signal.SIGKILL, 5.0)):
        for pgid in pgids:
            with contextlib.suppress(OSError):
                os.killpg(pgid, send)
        deadline = time.monotonic() + limit
        while any(map(alive, pgids)) and time.monotonic() < deadline:
            time.sleep(0.05)
    for pgid in filter(alive, pgids):
        emit.warn(f"process group {pgid} still has live members after SIGKILL")


@contextlib.contextmanager
def interruptible(pgids: list[int] | None = None):
    """Inside, SIGINT, SIGTERM and SIGHUP raise Signalled (they reach only the main thread). On any exception
    out, `pgids` (default: every group run() waits on, in any thread) get that signal, GRACE, then SIGKILL."""
    global _unwinding
    main = threading.current_thread() is threading.main_thread()
    saved = {s: signal.signal(s, _raise) for s in SIGNALS if main and signal.getsignal(s) not in (signal.SIG_IGN, None)}
    try:
        yield
    except BaseException as exc:
        global _stopped
        _unwinding = _unwinding or main
        if main and isinstance(exc, KeyboardInterrupt):  # set before _live is read: a thread's next pid is
            _stopped = getattr(exc, "signum", signal.SIGINT)  # either in it or sees this and ends its own group
        try:
            end_groups(sorted(_live) if pgids is None else pgids, getattr(exc, "signum", signal.SIGTERM))
        finally:
            if main:
                _unwinding = False
        raise
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)


def fan_out(fn, items: list) -> list:
    """`[fn(item) for item in items]`, one thread each, inside `interruptible()`; the first exception is raised.
    Linux hands a process-directed signal to any thread, and CPython runs its Python handler only in the main
    thread, at its next bytecode: a main thread parked in an untimed wait (`Future.result()`, a pool's join)
    never got there, so the groups were never ended and dkify hung. Here it never sleeps longer than POLL. Once
    interrupted it gives the threads GRACE to finish (they start no child): they are daemons, none blocks exit."""
    results, errors = [None] * len(items), [None] * len(items)

    def work(i: int, item) -> None:
        try:
            results[i] = fn(item)
        except BaseException as exc:  # noqa: BLE001 - raised by the main thread below
            errors[i] = exc

    threads = [threading.Thread(target=work, args=(i, item), daemon=True) for i, item in enumerate(items)]
    try:
        with interruptible():
            for t in threads:
                t.start()
            for t in threads:
                while t.is_alive():
                    t.join(POLL)
    finally:
        deadline = time.monotonic() + GRACE
        for t in (t for t in threads if t.ident is not None):
            while t.is_alive() and time.monotonic() < deadline:
                t.join(POLL)
    for exc in errors:
        if exc is not None:
            raise exc
    return results


# Its own session, reading a pipe only dkify writes: EOF with nothing read means dkify died without
# releasing it (SIGKILL, a crash), and the watchdog ends the child's group itself.
_WATCHDOG = ("import os,signal,sys,time\npgid=int(sys.argv[1])\nif not os.read(0,1):\n"
             " for s,w in((signal.SIGTERM,5),(signal.SIGKILL,0)):\n  try:os.killpg(pgid,s)\n"
             "  except OSError:break\n  time.sleep(w)\n")


def _wait(proc: subprocess.Popen, group: list[int], input: bytes | None, timeout: float | None):
    """communicate(), but it ends once the leader has: a descendant still holding the pipes then has its group
    ended, and one that left the group is not waited for past DRAIN (#720). A timeout ends the group too."""
    end = None if timeout is None else time.monotonic() + timeout
    while True:
        try:
            out, err = proc.communicate(input, timeout=DRAIN if end is None else max(0, min(DRAIN, end - time.monotonic())))
            return out, err, False
        except subprocess.TimeoutExpired:
            input = None  # sent: a retry must not send it again (communicate keeps what it has read)
        timed_out = end is not None and time.monotonic() >= end
        if timed_out or proc.poll() is not None:
            break
    end_groups(group, grace=0 if timed_out else DRAIN)
    try:
        out, err = proc.communicate(timeout=5 if timed_out else DRAIN)
    except subprocess.TimeoutExpired as late:  # one that left the group holds the pipes
        out, err = late.stdout, late.stderr
        for pipe in (proc.stdout, proc.stderr):
            if pipe:
                pipe.close()
    return out, err, timed_out


def run(argv: str | list[str], *, cwd: Path | str | None, env: dict | None = None, timeout: float | None = None,
        input: bytes | None = None, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        reap: float | None = None, watchdog: bool = True) -> tuple[int, bytes, bytes, bool]:
    """Run one child (a shell command when `argv` is a string) as a session leader and wait: (exit code,
    stdout, stderr, timed out). A timeout ends its group (SIGTERM, then SIGKILL) and keeps the output so far,
    as does a leader that exits while a descendant holds its pipes; `reap` seconds after it exits, whatever it
    left running ends too. A signal raises Signalled."""
    global _spawning
    group: list[int] = []  # filled inside `interruptible`, whose handlers are in place before the fork
    dog, timed_out, main = None, False, threading.current_thread() is threading.main_thread()
    try:
        with interruptible(group):
            if _stopped and not main:  # a stopped dkify's pool thread starts nothing more
                raise Signalled(_stopped)
            # A signal between the fork and `group.append` waits (no mask: the child would inherit it) and is
            # raised once the pid is registered, so the group it ends includes this child.
            if main:
                _pending.clear()
                _spawning = True
            try:
                proc = subprocess.Popen(argv, shell=isinstance(argv, str), cwd=cwd, env=env, stdout=stdout,
                                        stderr=stderr, stdin=subprocess.PIPE if input is not None else stdin,
                                        start_new_session=True)
                group.append(proc.pid)
                _live.add(proc.pid)
                if watchdog:
                    dog = subprocess.Popen([sys.executable, "-I", "-B", "-c", _WATCHDOG, str(proc.pid)],
                                           stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, start_new_session=True)
            finally:
                if main:
                    _spawning = False  # first: a signal from here on raises, and the pid is registered
                    if _pending:
                        raise Signalled(_pending[0])
            if _stopped and not main:
                raise Signalled(_stopped)
            out, err, timed_out = _wait(proc, group, input, timeout)
            if reap is not None:
                end_groups(group, grace=reap)
    finally:
        _live.difference_update(group)
        if group:
            proc.poll()  # reap the leader a signal ended
        if dog is not None:
            # Released: it reads the byte and exits without touching the group. Not waited for: its interpreter's
            # start cost 40 ms a child, and a hook has 80. It is reaped once it has exited.
            with contextlib.suppress(OSError):
                dog.stdin.write(b"x")
                dog.stdin.close()
            _released.append(dog)
        _released[:] = [d for d in _released if d.poll() is None]
    return proc.returncode, out or b"", err or b"", timed_out
