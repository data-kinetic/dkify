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

Worker threads (dkd waves, swarm lanes) never get KeyboardInterrupt, and their agents,
in sessions of their own, never get the terminal's SIGINT. Every live agent is therefore
registered here, and the main thread's interrupt path calls `terminate_all()`: all
groups at once, one shared grace period, then SIGKILL, with new agents refused until
`release()` so a retry or escalation cannot restart one the pool would wait for.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from typing import NamedTuple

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
    except (KeyboardInterrupt, Interrupted):
        # Agents in worker threads never see this interrupt; stop them before unwinding.
        try:
            terminate_all()
        finally:
            release()
        raise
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
            # The grace period is for the whole group, not just its leader: once the
            # leader is reaped (or was already, as after a normal exit that left an MCP
            # server behind), wait on the group itself, or its other members would get
            # SIGKILL straight after SIGTERM (Bugbot on #363).
            while time.monotonic() < deadline:
                if proc.poll() is not None and not _signal_group(pgid, 0):
                    break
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


_HELD = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def _swap_handlers(handlers: dict) -> dict:
    """Install `handlers` with those signals blocked, so none can run half-way through the
    swap; return what they replaced. Only the handlers change hands under the mask, and
    nothing forks while it is up, so no child inherits it."""
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, list(handlers)) if handlers else None
    try:
        return {sig: signal.signal(sig, handler) for sig, handler in handlers.items()}
    finally:
        if blocked is not None:
            signal.pthread_sigmask(signal.SIG_SETMASK, blocked)


class _Held:
    """SIGINT, SIGTERM and SIGHUP held back while an agent is spawned and made owned.

    Between `Popen` returning and the agent being registered and watched, an interrupt
    would leave it off the live list and without a watchdog, beyond `terminate_all` and
    every `finally` (Bugbot on #363). Blocking the signals themselves would be inherited
    by the agent through fork and exec, so the Python handlers are swapped instead for
    one that only notes the signal; `release()` puts the real handlers back and raises
    each noted signal again, once the agent is owned and the ordinary unwinding reaps it.
    Main thread only (signals are handled nowhere else); a signal already ignored stays so.
    """

    def __init__(self):
        self._previous: dict = {}
        self._pending: list[int] = []

    def _note(self, signum, _frame):
        self._pending.append(signum)

    def hold(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            return
        wanted = {}
        for sig in _HELD:
            try:
                current = signal.getsignal(sig)
            except (OSError, ValueError):
                continue
            if current is not signal.SIG_IGN and current is not None:
                wanted[sig] = self._note
        self._previous = _swap_handlers(wanted)

    def release(self) -> None:
        previous, self._previous = self._previous, {}
        _swap_handlers(previous)
        pending, self._pending = list(dict.fromkeys(self._pending)), []
        for sig in pending:
            signal.raise_signal(sig)


class AgentExit(NamedTuple):
    stdout: str
    stderr: str
    returncode: int
    #: True when `terminate_all` stopped this agent (or refused to start it) because the
    #: process that owns it is being interrupted. Not the agent's own failure.
    cancelled: bool = False


class _Live:
    """One running agent, as the registry sees it."""

    def __init__(self, proc: subprocess.Popen):
        self.proc = proc
        self.done = threading.Event()
        self.cancelled = False


#: Every agent `run()` currently owns, by pgid. dkd waves and swarm lanes run agents in
#: worker threads, which never get KeyboardInterrupt, and an agent in its own session no
#: longer gets the terminal's SIGINT either — so the main thread's interrupt path has to
#: reach them through here (#349 fix round 1).
_LIVE: dict[int, _Live] = {}
_LIVE_LOCK = threading.Lock()
#: Set by `terminate_all`, cleared by `release`: while set, `run()` starts nothing, so a
#: worker that escalates or retries after the interrupt cannot restart an agent the pool
#: would then wait for.
_STOPPING = threading.Event()


def live() -> list[int]:
    """The pgids of the agents running now."""
    with _LIVE_LOCK:
        return list(_LIVE)


def terminate_all(grace: float | None = None) -> None:
    """Stop every live agent at once: SIGTERM to each group, one shared grace period,
    SIGKILL to whatever is left. Refuses new agents until `release()`.

    For the main thread's interrupt path. A second Ctrl-C (or SIGTERM) while this waits
    skips the rest of the grace period, and is absorbed here: the caller is already
    handling the first one, and #312's bookkeeping must not be cut short by it.
    """
    grace = GRACE_S if grace is None else grace
    _STOPPING.set()
    with _LIVE_LOCK:
        agents = list(_LIVE.items())
    for pgid, agent in agents:
        agent.cancelled = True
        _signal_group(pgid, signal.SIGTERM)
    deadline = time.monotonic() + grace
    try:
        for _pgid, agent in agents:
            agent.done.wait(max(0.0, deadline - time.monotonic()))
    except (KeyboardInterrupt, Interrupted):
        pass
    for pgid, agent in agents:
        if not agent.done.is_set():
            _signal_group(pgid, signal.SIGKILL)
    try:
        for _pgid, agent in agents:
            agent.done.wait(grace)
    except (KeyboardInterrupt, Interrupted):
        pass


def release() -> None:
    """Allow `run()` to start agents again, once the interrupted work has unwound."""
    _STOPPING.clear()


class IdleTimeout(subprocess.TimeoutExpired):
    """The agent went `timeout` seconds without output or a file change (#373).

    A `TimeoutExpired`, so every caller that handles the wall clock handles this too;
    `reason` is what tells the two apart.
    """

    reason = "idle"


#: Seconds between idle checks. Each check is two lengths and one bounded mtime walk.
IDLE_POLL_S = 15.0

#: Directories an idle check never descends into: VCS internals, dependency trees and
#: caches. Large, and not where an agent's own work lands.
_SKIP_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".tox", ".nox", ".next", ".cache", ".gradle", "target",
})

#: Most entries one idle check stats per root. At ~15s intervals this bounds the cost on
#: a very large tree; entries past the cap go unseen, which can only delay an idle stop.
MTIME_WALK_LIMIT = 20_000


def newest_mtime(root, limit: int = MTIME_WALK_LIMIT) -> int:
    """The newest mtime (ns) of any file or directory under `root`, breadth first, capped.

    Directory mtimes are included, so creating, deleting or renaming a file counts as
    activity as well as writing one. Missing or unreadable paths contribute nothing.
    """
    from collections import deque
    newest, seen = 0, 0
    queue = deque([os.fspath(root)])
    while queue and seen < limit:
        current = queue.popleft()
        try:
            newest = max(newest, os.stat(current).st_mtime_ns)
            entries = os.scandir(current)
        except OSError:
            continue
        with entries:
            for entry in entries:
                seen += 1
                if seen > limit:
                    break
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name not in _SKIP_DIRS:
                            queue.append(entry.path)
                    else:
                        newest = max(newest, entry.stat(follow_symlinks=False).st_mtime_ns)
                except OSError:
                    continue
    return newest


def tree_activity(paths):
    """A probe for `run(activity=...)`: the newest mtime under each of `paths`."""
    paths = tuple(dict.fromkeys(os.fspath(p) for p in paths if p))
    return lambda: tuple(newest_mtime(p) for p in paths)


def _wait(proc, argv, input, timeout, idle_timeout, activity, poll):
    """`proc.communicate(input, timeout)`, and also stop waiting once the agent is idle.

    Idle means: no growth in stdout or stderr and no change in `activity()` for
    `idle_timeout` seconds. `communicate` may be called again after it times out, and its
    `TimeoutExpired` carries everything read so far, so the output lengths come from that.
    """
    if not idle_timeout:
        return proc.communicate(input, timeout=timeout)
    start = time.monotonic()
    deadline = start + timeout if timeout else None
    last = (0, 0, activity() if activity else None)
    changed = start
    while True:
        now = time.monotonic()
        wait = min(poll, changed + idle_timeout - now)
        if deadline is not None:
            wait = min(wait, deadline - now)
        try:
            return proc.communicate(input, timeout=max(wait, 0.01))
        except subprocess.TimeoutExpired as exc:
            # The input went with the first call; a repeat call may not send it again.
            input = None
            now = time.monotonic()
            if deadline is not None and now >= deadline:
                raise subprocess.TimeoutExpired(argv, timeout) from None
            current = (len(exc.output or b""), len(exc.stderr or b""),
                       activity() if activity else None)
            if current != last:
                last, changed = current, now
            elif now - changed >= idle_timeout:
                raise IdleTimeout(argv, idle_timeout) from None


def run(argv, *, cwd=None, input=None, timeout=None, env=None, idle_timeout=None,
        activity=None, poll=None) -> AgentExit:
    """`subprocess.run(capture_output=True, text=True)` for an agent, owned on every path.

    Returns an `AgentExit`. Raises `subprocess.TimeoutExpired` carrying the output
    collected so far, `FileNotFoundError` for a missing binary, and re-raises anything
    that interrupts the wait, always after the agent's group is gone. Registered for
    `terminate_all` while it runs; refused (cancelled, nothing started) while a stop is
    in progress.

    `timeout` is the wall clock. `idle_timeout` (#373) stops an agent that has produced
    no output and caused no change in `activity()` (a cheap fingerprint, e.g.
    `tree_activity`) for that many seconds, raising `IdleTimeout`, checked every `poll`
    seconds. A falsy value disables either.
    """
    if _STOPPING.is_set():
        return AgentExit("", "not started: the pipeline is being interrupted", -signal.SIGTERM, True)
    proc = agent = watchdog = None
    held = _Held()
    try:
        # Spawned, registered and watched with interrupts held: no signal can land
        # between the agent existing and it being owned (Bugbot on #363). One that
        # arrived meanwhile is raised by `release()`, inside this `try`, which reaps it.
        try:
            held.hold()
            proc = subprocess.Popen(
                argv, cwd=cwd, env=env, text=True,
                stdin=subprocess.PIPE if input is not None else None,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True,
            )
            agent = _Live(proc)
            with _LIVE_LOCK:
                _LIVE[proc.pid] = agent
            watchdog = _watch(proc.pid)
        finally:
            held.release()
        if _STOPPING.is_set():  # a stop began between the check and the registration
            # terminate_all's snapshot missed this agent, so its SIGKILL escalation will
            # too: take it through the full TERM -> grace -> KILL here (an agent that
            # ignores TERM would otherwise run until its own timeout, or forever).
            agent.cancelled = True
            terminate(proc)
        try:
            stdout, stderr = _wait(proc, argv, input, timeout or None, idle_timeout, activity,
                                   IDLE_POLL_S if poll is None else poll)
        except subprocess.TimeoutExpired as exc:
            terminate(proc)
            try:
                stdout, stderr = proc.communicate(timeout=GRACE_S)
            except (subprocess.TimeoutExpired, ValueError, OSError):
                stdout, stderr = "", ""
            raise type(exc)(argv, exc.timeout, output=stdout, stderr=stderr) from None
        # The agent exited; anything it left running in its group (an MCP server, a
        # background tool) goes with it, after its own grace period.
        if _signal_group(proc.pid, 0):
            terminate(proc, grace=1.0)
        return AgentExit(stdout, stderr, proc.returncode, agent.cancelled)
    except BaseException:
        if proc is not None:
            terminate(proc)  # idempotent: a timed-out agent is already gone
        raise
    finally:
        if proc is not None:
            with _LIVE_LOCK:
                _LIVE.pop(proc.pid, None)
        if agent is not None:
            agent.done.set()
        _release(watchdog)


@contextmanager
def shielded():
    """Ignore SIGTERM, SIGHUP and SIGINT while a closing record is written, then restore.

    The same rule dkd's wave bookkeeping follows (#312): a second signal must not cut the
    write that records the first one. Main thread only; elsewhere a no-op.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    # Swapped with the signals blocked, so a signal cannot land half-way through and
    # leave some of them ignored for good.
    previous = _swap_handlers({sig: signal.SIG_IGN for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)})
    try:
        yield
    finally:
        _swap_handlers(previous)
