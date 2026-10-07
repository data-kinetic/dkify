"""One CPU budget for every gate on the machine: `[gates] budget` worker slots, half the cores by default.

The files are the `dk.gate-budget.v1` protocol dkify 3.0 also speaks, so both lines share ONE budget:
slot i is `<dk home>/gate-budget/slot-{i:03d}.lock`, held with flock(LOCK_EX | LOCK_NB) while the gate
runs; slots are taken and given back under a blocking flock on `turnstile.lock`; a held slot contains
one JSON record naming its holder, and `{}` once given back. The kernel frees a dead holder's slots.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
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


def _take(directory: Path, total: int, want: int, record: str) -> tuple[list, list[str]]:
    """Lock up to `want` free slots of `0 … total-1`; also return the busy slots' records."""
    taken, busy = [], []
    with (directory / "turnstile.lock").open("a") as turnstile:
        fcntl.flock(turnstile, fcntl.LOCK_EX)  # dropped when the `with` closes it
        for i in range(total):
            if len(taken) == want:
                break
            fh = (directory / f"slot-{i:03d}.lock").open("a+")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                taken.append(fh)
            except BlockingIOError:
                fh.seek(0)
                busy.append(fh.read())
                fh.close()
        _put(taken, record)
    return taken, busy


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


@contextmanager
def hold(cfg: dict, gate: str, want: int | None, context: dict):
    """Yield how many workers `gate` got: at least 1, at most `want` (the whole budget when unset). While
    none is free it waits, saying so once; TimeoutError after `[gates] budget_timeout_s`."""
    total = size(cfg)
    want = max(1, min(want or total, total))
    limit = (cfg.get("gates") or {}).get("budget_timeout_s") or 3600
    directory = paths.dk_home() / "gate-budget"
    directory.mkdir(parents=True, exist_ok=True)
    record = json.dumps({"format": FORMAT, "pid": os.getpid(), "host": os.uname().nodename, "gate": gate,
                         "task": context.get("DK_TASK_ID", ""), "run": context.get("DK_RUN_ID", ""),
                         "since": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    started = time.monotonic()
    while not (found := _take(directory, total, want, record))[0]:
        held, waited = _who(found[1]), time.monotonic() - started
        if waited >= limit:
            raise TimeoutError(f"no slot in the machine's gate budget ({total}) within {limit}s; held by {held}")
        if waited < 1:
            emit.event("gate.wait", f"  waiting for gate budget: {gate} needs a slot, and all {total} are held by "
                       f"{held}", gate=gate, budget=total)
        time.sleep(1)
    try:
        yield len(found[0])
    finally:
        with (directory / "turnstile.lock").open("a") as turnstile:
            fcntl.flock(turnstile, fcntl.LOCK_EX)
            _put(found[0], "{}")
            for fh in found[0]:
                fh.close()  # closing the descriptor drops its lock
