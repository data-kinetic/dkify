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
#: Seconds `terminate` waits, after SIGKILL, for the last member of the group to be gone.
REAP_S = 5.0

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


def terminate(proc: subprocess.Popen, grace: float | None = None) -> bool:
    """SIGTERM the agent's process group, wait up to `grace`, then SIGKILL it, and reap.

    An interrupt that lands while this waits (the second Ctrl-C) is the operator saying
    "now": it escalates to SIGKILL immediately instead of escaping half-way through.

    Returns True once the group is confirmed empty (`confirm_empty`): SIGKILL sent is not
    a process gone (DKOSPLAT-102).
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
                if proc.poll() is not None and not _alive(pgid):
                    break
                time.sleep(0.05)
        except (KeyboardInterrupt, Interrupted):
            pass
    _signal_group(pgid, signal.SIGKILL)
    try:
        proc.wait(timeout=grace)
    except (subprocess.TimeoutExpired, KeyboardInterrupt, Interrupted):
        pass
    return confirm_empty(pgid)


def _alive(pgid: int) -> bool:
    """Whether process group `pgid` has a member that is not a zombie.

    A zombie is dead and uses no CPU, but stays listed until its parent collects it, and
    an orphan's new parent may be a subreaper that collects only when it is done (the
    ARC worker's `process_guard`). macOS answers a group of zombies with EPERM, which
    `_signal_group` already reads as empty; Linux answers success, so /proc decides there.
    """
    if not _signal_group(pgid, 0):
        return False
    if not os.path.isdir("/proc/self"):
        return True
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as fh:
                fields = fh.read().rsplit(b")", 1)[1].split()
        except OSError:
            continue
        if len(fields) > 2 and int(fields[2]) == pgid and fields[0] != b"Z":
            return True
    return False


def confirm_empty(pgid: int, limit: float | None = None) -> bool:
    """Wait, at most `limit` seconds, until process group `pgid` has no live member (a
    zombie is not one, see `_alive`); True if so.

    SIGKILL cannot be ignored, but it is delivered, not awaited, and a member forking at
    the moment of the kill can leave a child the signal never reached. So the group is
    probed, and sent SIGKILL again, until nothing live answers. A group that never
    empties is reported on stderr with its members, never assumed gone (DKOSPLAT-102: a
    rolled-back task's test worker was found running under init the next day). A second
    interrupt stops the wait; the answer is then whatever the group looks like then.
    """
    limit = REAP_S if limit is None else limit
    deadline = time.monotonic() + limit
    try:
        while _alive(pgid):
            if time.monotonic() >= deadline:
                break
            _signal_group(pgid, signal.SIGKILL)
            time.sleep(0.02)
    except (KeyboardInterrupt, Interrupted):
        pass
    if not _alive(pgid):
        return True
    sample = group_sample(pgid)
    members = sorted(sample[1]) if sample else []
    sys.stderr.write(f"dkify: process group {pgid} still has members {members or '(unknown)'} "
                     f"{limit:g}s after SIGKILL\n")
    return False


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


def stopping() -> bool:
    """True between `terminate_all` and `release`: a stop is in progress, so no caller
    should begin new work — an escalating lane checks this before its next attempt."""
    return _STOPPING.is_set()


class IdleTimeout(subprocess.TimeoutExpired):
    """The agent went `timeout` seconds without a sign of life (#373).

    A `TimeoutExpired`, so every caller that handles the wall clock handles this too;
    `reason` is what tells the two apart.
    """

    reason = "idle"


#: Seconds between idle checks. Each check is a few counters, one `ps` (or a /proc scan)
#: and the activity probe (a bounded mtime walk).
IDLE_POLL_S = 15.0

#: Share of one CPU the agent's process group must use over a poll window to count as
#: alive: ~1s per 15s window. A test suite or a build under a silent tool call clears it
#: easily; the reported hang (6s of CPU in 21 minutes, ~0.5%) does not.
CPU_ACTIVE_SHARE = 1 / 15


class _Alive:
    """What a probe returns when it cannot tell: that poll counts as activity, because
    an unknown is not evidence of idleness (a false kill is worse than a slow hang)."""

    def __repr__(self):
        return "ALIVE"


ALIVE = _Alive()

#: Directories an idle check never descends into: VCS internals, dependency trees and
#: caches. Large, and not where an agent's own work lands.
_SKIP_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".tox", ".nox", ".next", ".cache", ".gradle", "target",
})

#: Most entries one idle check stats per root. A tree past this is too large to watch
#: for writes: `tree_activity` then reports ALIVE rather than guessing from a partial walk
#: (which visits the same entries every time, so it can hide every write the agent makes).
MTIME_WALK_LIMIT = 20_000


def newest_mtime(root, limit: int = MTIME_WALK_LIMIT) -> int | None:
    """The newest mtime (ns) of any file or directory under `root`, breadth first.

    Directory mtimes are included, so creating, deleting or renaming a file counts as
    activity as well as writing one. Missing or unreadable paths contribute nothing.
    None when the tree has more than `limit` entries: past the cap nothing can be said.
    """
    from collections import deque
    newest, seen = 0, 0
    queue = deque([os.fspath(root)])
    while queue:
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
                    return None
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name not in _SKIP_DIRS:
                            queue.append(entry.path)
                    else:
                        newest = max(newest, entry.stat(follow_symlinks=False).st_mtime_ns)
                except OSError:
                    continue
    return newest


#: What a capped walk contributes when other signals decide: a constant, so neither a
#: change nor ALIVE.
TOO_LARGE = ("tree too large to watch",)


def tree_activity(paths, *, on_too_large=None, limit: int | None = None,
                  too_large_is_alive: bool = True):
    """A probe for `run(activity=...)`: the newest mtime under each of `paths`.

    A tree too large to walk stops being walked, and `on_too_large(path)` is called once
    so the caller can record it. What it then contributes depends on whether it is the
    agent's only signal:

    * `too_large_is_alive=True` (the walk is the ONLY signal: e.g. an explicit idle limit
      on a buffered agent whose CPU time cannot be read): ALIVE, every poll, since
      nothing else could ever show the agent working.
    * `False` (output, a transcript or CPU time is watched too): the constant TOO_LARGE,
      no signal either way, and the other signals decide. The accepted residual risk: an
      agent in such a tree that only writes files — quiet output, quiet log, under
      `CPU_ACTIVE_SHARE` of a CPU — is stopped as idle even though it is writing.
    """
    paths = tuple(dict.fromkeys(os.fspath(p) for p in paths if p))
    too_large = []

    def probe():
        if too_large:
            return ALIVE if too_large_is_alive else TOO_LARGE
        marks = []
        for path in paths:
            mark = newest_mtime(path, MTIME_WALK_LIMIT if limit is None else limit)
            if mark is None:
                too_large.append(path)
                if on_too_large is not None:
                    on_too_large(path)
                return ALIVE if too_large_is_alive else TOO_LARGE
            marks.append(mark)
        return tuple(marks)

    return probe


def _cpu_seconds(text: str) -> float:
    """`ps`'s TIME column: `[[dd-]hh:]mm:ss[.ss]` (Linux) or `mmm:ss.ss` (macOS)."""
    days, _, rest = text.strip().rpartition("-")
    total = 0.0
    for part in rest.split(":"):
        total = total * 60 + float(part)
    return total + (int(days) * 86400 if days else 0)


def group_sample(pgid: int) -> tuple[float, frozenset[int]] | None:
    """One read of process group `pgid`: (CPU seconds, member pids), or None if unknown.

    What the CPU figure counts: user + system time of every member present (running,
    or exited but not yet reaped) at the moment of the read. On Linux also each member's
    `cutime`/`cstime`: children that member has already waited for. What it does NOT
    count: a member reaped since the last read takes its time with it (so the sum can
    fall), a child waited for by a member that has itself gone is lost with that member,
    and on macOS waited-for children are never counted at all — `ps -S` adds nothing
    there (checked: 2.1s of reaped children, 0.05s reported). So a leader running short
    children back to back (a build, a test suite) can show almost no CPU while its
    children use a full core (#396 review). The member pids are returned for that
    reason: a pid that appears between two reads is a sign of life the sum cannot give
    (see `_watch_idle`), and the rule is the same on both platforms.

    /proc where it exists, else one `ps -A -S`; no extra process either way. No new
    dependency; a failure is reported as None, never raised.
    """
    try:
        members = []
        if os.path.isdir("/proc/self"):
            tick = os.sysconf("SC_CLK_TCK")
            total = 0
            for name in os.listdir("/proc"):
                if not name.isdigit():
                    continue
                try:
                    with open(f"/proc/{name}/stat", "rb") as fh:
                        fields = fh.read().rsplit(b")", 1)[1].split()
                except OSError:
                    continue
                if int(fields[2]) == pgid:
                    # utime, stime, cutime, cstime
                    total += sum(int(v) for v in fields[11:15])
                    members.append(int(name))
            return total / tick, frozenset(members)
        out = subprocess.run(["ps", "-A", "-S", "-o", "pid=,pgid=,time="], capture_output=True,
                             text=True, timeout=10, stdin=subprocess.DEVNULL)
        if out.returncode != 0:
            return None
        total = 0.0
        for line in out.stdout.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] == str(pgid):
                total += _cpu_seconds(parts[2])
                members.append(int(parts[0]))
        return total, frozenset(members)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def group_cpu_seconds(pgid: int) -> float | None:
    """The CPU half of `group_sample` (see there for what it does and does not count)."""
    sample = group_sample(pgid)
    return None if sample is None else sample[0]


class _Pump:
    """The agent's pipes, served by threads, so the caller's loop only watches.

    stdin is written in full and then closed by its own thread — `communicate` called
    again after a timeout never resumes writing it — and stdout/stderr are read as they
    arrive, their byte counts kept as they grow. Decoded at the end the way `text=True`
    decodes (the stream's encoding and errors, universal newlines).
    """

    def __init__(self, proc, input):
        self.proc = proc
        self.chunks = {"stdout": [], "stderr": []}
        self.sizes = {"stdout": 0, "stderr": 0}
        self.threads = []
        if input is not None and proc.stdin is not None:
            self._start(self._write, input)
        for name in ("stdout", "stderr"):
            self._start(self._read, name)
        self.readers = self.threads[-2:]

    def _start(self, target, arg):
        thread = threading.Thread(target=target, args=(arg,), daemon=True)
        thread.start()
        self.threads.append(thread)

    def _write(self, input):
        try:
            self.proc.stdin.write(input)
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            try:
                self.proc.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass

    def _read(self, name):
        stream = getattr(self.proc, name).buffer
        while True:
            try:
                chunk = stream.read1(65536)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            self.chunks[name].append(chunk)
            self.sizes[name] += len(chunk)

    def drained(self) -> bool:
        return not any(t.is_alive() for t in self.readers)

    def collect(self, timeout=None) -> tuple[str, str]:
        deadline = None if timeout is None else time.monotonic() + timeout
        for thread in self.readers:
            thread.join(None if deadline is None else max(0.0, deadline - time.monotonic()))
        out = []
        for name in ("stdout", "stderr"):
            stream = getattr(self.proc, name)
            data = b"".join(self.chunks[name]).decode(stream.encoding, stream.errors)
            out.append(data.replace("\r\n", "\n").replace("\r", "\n"))
        return out[0], out[1]


def _watch_idle(proc, pump, argv, timeout, idle_timeout, activity, armed, poll):
    """Wait for the agent, raising `TimeoutExpired` at the wall clock and `IdleTimeout`
    once it has gone `idle_timeout` seconds with no sign of life.

    Signs of life, checked every `poll` seconds: stdout or stderr grew; `activity()`
    changed or reported ALIVE; the process group used at least `CPU_ACTIVE_SHARE` of a
    CPU over the window, or has a member pid the previous read did not (a build or test
    run whose short children are reaped between reads, and so never show in the CPU
    sum; a child that lives and dies wholly between two reads is still missed, but a
    build keeps some child alive at almost every read). The same rule on every
    platform. The idle clock starts only once `armed()` is true (claude's session log
    found), so a probe that has nothing to watch yet cannot cause a stop.
    """
    start = time.monotonic()
    deadline = start + timeout if timeout else None
    last = (dict(pump.sizes), activity() if activity else None)
    sample, sample_at = group_sample(proc.pid), start
    changed = start
    while True:
        now = time.monotonic()
        wait = max(0.01, min(poll, changed + idle_timeout - now,
                             deadline - now if deadline is not None else poll))
        if pump.drained():
            try:
                proc.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                pass
        elif _wait_readers(pump, wait) and proc.poll() is not None:
            return
        now = time.monotonic()
        if deadline is not None and now >= deadline:
            raise subprocess.TimeoutExpired(argv, timeout)
        probe = activity() if activity else None
        current = (dict(pump.sizes), probe)
        fresh = group_sample(proc.pid)
        busy = (fresh is not None and sample is not None
                and (fresh[0] - sample[0] >= CPU_ACTIVE_SHARE * (now - sample_at)
                     or not fresh[1] <= sample[1]))
        sample, sample_at = fresh, now
        if current != last or probe is ALIVE or busy or (armed is not None and not armed()):
            last, changed = current, now
        elif now - changed >= idle_timeout:
            raise IdleTimeout(argv, idle_timeout)


def _wait_readers(pump, wait) -> bool:
    """Block up to `wait` seconds for the output pipes to close; True if they did."""
    deadline = time.monotonic() + wait
    for thread in pump.readers:
        thread.join(max(0.0, deadline - time.monotonic()))
    return pump.drained()


def run(argv, *, cwd=None, input=None, timeout=None, env=None, idle_timeout=None,
        activity=None, armed=None, poll=None) -> AgentExit:
    """`subprocess.run(capture_output=True, text=True)` for an agent, owned on every path.

    Returns an `AgentExit`. Raises `subprocess.TimeoutExpired` carrying the output
    collected so far, `FileNotFoundError` for a missing binary, and re-raises anything
    that interrupts the wait, always after the agent's group is gone. Registered for
    `terminate_all` while it runs; refused (cancelled, nothing started) while a stop is
    in progress.

    `timeout` is the wall clock. `idle_timeout` (#373) stops an agent that has shown no
    sign of life for that many seconds, raising `IdleTimeout`: no output, no change in
    `activity()` (a cheap fingerprint such as `tree_activity`, or ALIVE when it cannot
    tell), no CPU use by its process group and no new process in it; checked every
    `poll` seconds, and only once `armed()` (if given) is true. A falsy value disables
    either.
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
        pump = _Pump(proc, input) if idle_timeout else None
        try:
            if pump is None:
                stdout, stderr = proc.communicate(input, timeout=timeout or None)
            else:
                _watch_idle(proc, pump, argv, timeout or None, idle_timeout, activity, armed,
                            IDLE_POLL_S if poll is None else poll)
                stdout, stderr = pump.collect()
        except subprocess.TimeoutExpired as exc:
            terminate(proc)
            try:
                stdout, stderr = (proc.communicate(timeout=GRACE_S) if pump is None
                                  else pump.collect(GRACE_S))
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
