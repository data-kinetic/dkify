"""One CPU budget for every gate on the machine: `[gates] budget` worker slots, half the cores by default.

The files are the `dk.gate-budget.v1` protocol dkify 3.0 also speaks, so both lines share ONE budget:
slot i is `<dk home>/gate-budget/slot-{i:03d}.lock`, held with flock(LOCK_EX | LOCK_NB) while the gate
runs; slots are taken and given back under an exclusive flock on `turnstile.lock`; a held slot contains
one JSON record naming its holder, and `{}` once given back. The kernel frees a dead holder's slots.

Waiters queue (#734): one that finds no slot takes a ticket, `wait-<ns>-<pid>.lock`, flocked while it waits, and only
the oldest live ticket may take slots, so a 1-slot gate is not starved by repeated large grants. A ticket whose
waiter died is unlocked, and the next waiter deletes it. A 3.0 holder takes no ticket: it still takes free slots.
A gate's children get DK_GATE_SLOT_PID, the pid holding its slots: a nested `dkify task verify` runs inside that grant
(#730) while that pid is alive and holds slots here, or is a proper ancestor (its grant elsewhere counts it, #785).
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from dkify import emit, paths

FORMAT = "dk.gate-budget.v1"


def size(cfg: dict) -> int:
    n = (cfg.get("gates") or {}).get("budget")
    return n if type(n) is int and n > 0 else max(1, (os.cpu_count() or 1) // 2)


def _put(slots: list, text: str) -> None:
    for fh in slots:
        fh.truncate(0)
        fh.write(text)  # "a+": every write lands at the end, which is now the start
        fh.flush()


def _lock(fh) -> bool:
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextmanager
def _turnstile(directory: Path, gate: str, until: float = float("inf"), late: str = ""):
    """Hold `turnstile.lock`; closing the file gives it back. Its holders keep it for microseconds, so a
    second of waiting here means one is stuck: say so once, and TimeoutError at `until` (a time.monotonic())."""
    say_at = time.monotonic() + 1
    with (directory / "turnstile.lock").open("a") as fh:
        while not _lock(fh):
            if (now := time.monotonic()) >= until:
                raise TimeoutError(f"{late}another process holds its turnstile")
            if now >= say_at:
                say_at = float("inf")
                emit.event("gate.wait", f"  waiting for gate budget: {gate} is at the turnstile, which another "
                           "process has held for over a second", gate=gate)
            time.sleep(0.05)
        yield


def _take(directory: Path, total: int, want: int, record: str) -> tuple[list, list[str]]:
    """Under the turnstile: lock up to `want` free slots of `0 … total-1`; also return the busy slots' records."""
    taken, busy = [], []
    for i in range(total):
        if len(taken) == want:
            break
        fh = (directory / f"slot-{i:03d}.lock").open("a+")
        if _lock(fh):
            taken.append(fh)
        else:
            fh.seek(0)
            busy.append(fh.read())
            fh.close()
    _put(taken, record)
    return taken, busy


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _parents() -> dict[int, int]:
    """pid -> parent pid of every process: each /proc/<n>/stat on Linux, else one `ps` (5 s); {} when that fails."""
    try:
        if os.path.isdir("/proc/self"):
            rows = []
            for n in filter(str.isdigit, os.listdir("/proc")):
                with suppress(OSError, IndexError):  # gone meanwhile: nobody's ancestor now
                    rows.append((n, Path(f"/proc/{n}/stat").read_text().rsplit(")", 1)[1].split()[1]))
        else:
            ps = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=5)
            rows = [line.split() for line in ps.stdout.splitlines()] if ps.returncode == 0 else []
        return {int(pid): int(ppid) for pid, ppid in rows}
    except (OSError, ValueError, subprocess.SubprocessError):  # no `ps` (a minimal container), slow or unreadable
        return {}


def _ancestor(pid: int) -> bool:
    """Whether `pid` is on this process's chain of parents (itself excluded), at most 64 steps up."""
    parents, at = _parents(), os.getpid()
    return any((at := parents.get(at)) == pid for _ in range(64))


def _granted(directory: Path, pid: int) -> int:
    """Under the turnstile: how many held slots name live holder `pid` of this host (0: a stale DK_GATE_SLOT_PID)."""
    count = 0
    for path in directory.glob("slot-*.lock"):
        with path.open("a+") as fh:
            if _lock(fh):  # free: what it says is stale; closing gives it back
                continue
            fh.seek(0)
            try:
                r = json.loads(fh.read() or "{}")
            except ValueError:
                continue
            count += isinstance(r, dict) and r.get("pid") == pid and r.get("host") == os.uname().nodename
    return count


def _ahead(directory: Path, ticket) -> bool:
    """Under the turnstile: whether a live waiter queued before `ticket` (before anyone, when None). Dead ones go."""
    mine = Path(ticket.name).name if ticket else "~"  # "~" sorts after every "wait-…"
    for path in sorted(directory.glob("wait-*.lock")):
        if path.name >= mine:
            break
        with path.open("a") as fh:
            if not _lock(fh):
                return True
        path.unlink(missing_ok=True)
    return False


def _drop(ticket) -> None:
    if ticket:
        Path(ticket.name).unlink(missing_ok=True)
        ticket.close()


class Grant(int):
    """How many workers a gate got, and `holder`: the pid whose slots they are (its children's DK_GATE_SLOT_PID)."""

    def __new__(cls, workers: int, holder: int):
        self = super().__new__(cls, workers)
        self.holder = holder
        return self


def _who(busy: list[str]) -> str:
    names = []
    for raw in busy:
        try:
            r = json.loads(raw or "{}")
        except ValueError:
            r = {}
        what = " ".join(str(r[k]) for k in ("project", "task", "gate") if r.get(k))
        names.append(f"pid {r.get('pid', '?')}" + (f" ({what})" if what else ""))
    return ", ".join(dict.fromkeys(names)) or "another process"


def snapshot(cfg: dict) -> str:
    """The budget directory as text, read without the turnstile: who holds slots, who waits. One line on OSError."""
    directory = paths.dk_home() / "gate-budget"
    held, waiting = [], []
    try:
        for path in sorted(directory.iterdir()):
            if path.name.startswith(("slot-", "wait-")) and path.suffix == ".lock":
                with path.open("a+") as fh:
                    if _lock(fh):  # free, or a waiter that is gone
                        continue
                    fh.seek(0)
                    (held.append(fh.read()) if path.name.startswith("slot-") else waiting.append(path.stem.rsplit("-", 1)[1]))
    except OSError as exc:
        return f"gate budget {directory}: unreadable ({exc})"
    return (f"gate budget {directory} ({size(cfg)} slots): {len(held)} held by {_who(held) if held else 'nobody'}; "
            f"{len(waiting)} waiting" + (f" (pid {', '.join(waiting)})" if waiting else ""))


@contextmanager
def hold(cfg: dict, gate: str, want: int | None, context: dict):
    """Yield how many workers `gate` got (a Grant): at least 1, at most `want` (the whole budget when unset), or
    a share of the grant its live holder `context["DK_GATE_SLOT_PID"]` holds. While none is free it waits its turn,
    saying so once; TimeoutError after `[gates] budget_timeout_s`. A turnstile another process keeps is the same
    wait: said once it has cost a second, and inside the same limit."""
    total = size(cfg)
    want = max(1, min(want or total, total))
    limit = (cfg.get("gates") or {}).get("budget_timeout_s") or 3600
    directory = paths.dk_home() / "gate-budget"
    directory.mkdir(parents=True, exist_ok=True)
    late = f"no slot in the machine's gate budget ({total}) within {limit}s; "
    started, said, ticket = time.monotonic(), False, None
    holder, n = str(context.get("DK_GATE_SLOT_PID") or ""), str(context.get("DK_GATE_WORKERS") or "")
    if holder.isdigit() and int(holder) > 0 and _alive(int(holder)):
        with _turnstile(directory, gate, started + limit, late):
            reused = _granted(directory, int(holder))
        where = f"pid {holder} ({reused} slots)"
        if ancestor := not reused and _ancestor(int(holder)):  # its slots are in another budget directory (#785)
            reused = max(1, int(n) if n.isdecimal() else 1)
            where = f"its ancestor pid {holder} ({reused} workers, held in another gate budget)"
        if reused:
            emit.event("gate.reuse", f"  gate budget: {gate} runs inside the grant of {where} and takes none of"
                       " its own", gate=gate, holder=int(holder), workers=min(want, reused), ancestor=ancestor)
            yield Grant(min(want, reused), int(holder))
            return
    record = json.dumps({"format": FORMAT, "pid": os.getpid(), "host": os.uname().nodename, "gate": gate,
                         "task": context.get("DK_TASK_ID", ""), "run": context.get("DK_RUN_ID", ""),
                         "since": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    try:
        while True:
            with _turnstile(directory, gate, started + limit, late):
                queued = _ahead(directory, ticket)
                taken, busy = ([], []) if queued else _take(directory, total, want, record)
                if taken:
                    _drop(ticket)
                    ticket = None
                elif ticket is None:
                    ticket = (directory / f"wait-{time.time_ns():020d}-{os.getpid()}.lock").open("a")
                    _lock(ticket)  # a new name nobody else has opened, under the turnstile: no prober saw it free
            if taken:
                break
            why = "an earlier waiter is first in line" if queued else f"all {total} are held by {_who(busy)}"
            if time.monotonic() - started >= limit:
                raise TimeoutError(late + ("an earlier waiter is first in line" if queued else f"held by {_who(busy)}"))
            if not said:  # on the first try that found none, however long that try itself took (#654)
                said = True
                emit.event("gate.wait", f"  waiting for gate budget: {gate} needs a slot, and {why}", gate=gate,
                           budget=total, queued=queued)
            time.sleep(1)
    finally:
        _drop(ticket)
    try:
        yield Grant(len(taken), os.getpid())
    finally:
        with _turnstile(directory, gate):
            _put(taken, "{}")
            for fh in taken:
                fh.close()  # closing the descriptor drops its lock
