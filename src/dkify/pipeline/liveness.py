"""Whether a pipeline run is live: one exclusive `flock` per run (#344). [NOLOG]

`dkify auto run`/`resume` hold `.dk/runs/<id>/pipeline.lock` for as long as they walk the
pipeline. The kernel drops the lock the moment the process dies, however it dies, so
two walkers of one run can never overlap. The file also records who holds it (pid,
host, when), and is emptied on a normal release.

THE FLOCK IS THE TRUTH. `owner()` asks the kernel with a non-blocking SHARED probe: if
it gets the lock, nobody holds it and the run is not live, whatever the file says; if
it cannot, the run is live, and the recorded pid and host are read only to name the
holder. Trusting the record instead let a reused pid or a drifting macOS hostname make
a dead run live forever (#415 review round 2). A probe can briefly stand in the way of
a resume's exclusive lock, which is what `acquire()`'s short retry absorbs (#415
review round 1: 44 of 2000 refused without it).

Before this, nothing distinguished a running pipeline from a dead one: both are a
parent with no `ended_at`. `auto status` offered `resume` for a run that was still
going, and following it started a second agent on the same phase.
"""

from __future__ import annotations

import fcntl
import json
import os
import socket
import time
from pathlib import Path
from typing import IO

LOCK_NAME = "pipeline.lock"
#: The working tree's lock, in `.dk/runs/`: one pipeline walk (run, resume, reconcile,
#: adopt) per working tree, because specify cuts a feature number and switches branch
#: (#415 review). Taken before any ledger read and held for the whole walk.
TREE_LOCK_NAME = "auto.lock"


RECOVER = ("if nothing should be running it, a process that inherited the lock still "
           "does: `lsof {path}` names it; stop that process")


class RunIsLive(RuntimeError):
    """Another process holds this run's lock."""

    def __init__(self, run_id: str, owner: dict, path: Path | None = None):
        self.run_id = run_id
        self.owner = owner
        hint = f"; {RECOVER.format(path=path)}" if path else ""
        super().__init__(f"run {run_id} is live ({describe(owner)}); wait for it or stop it first{hint}")


def describe(owner: dict) -> str:
    pid, host = owner.get("pid"), owner.get("host")
    if pid and host:
        return f"pid {pid} on {host}"
    return f"pid {pid}" if pid else "held by another process"


def lock_path(run_dir: Path, name: str = LOCK_NAME) -> Path:
    return Path(run_dir) / name


def _read(handle: IO[str]) -> dict:
    try:
        handle.seek(0)
        data = json.loads(handle.read() or "{}")
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


#: How long `acquire` keeps trying before it calls the run live. Nothing takes the lock
#: briefly any more, so this only absorbs a holder that is releasing it right now.
_ACQUIRE_WAIT_S = 0.2


def acquire(run_dir: Path, run_id: str, name: str = LOCK_NAME) -> IO[str]:
    """Take the lock or raise `RunIsLive`. Keep the handle open to hold it."""
    from dkify.ledger import utc_now

    path = lock_path(run_dir, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    deadline = time.monotonic() + _ACQUIRE_WAIT_S
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() < deadline:
                time.sleep(0.02)
                continue
            owner = _read(handle)
            handle.close()
            raise RunIsLive(run_id, owner, path) from None
    handle.seek(0)
    handle.truncate()
    handle.write(json.dumps({"run_id": run_id, "pid": os.getpid(), "host": socket.gethostname(),
                             "acquired_at": utc_now().isoformat()}))
    handle.flush()
    return handle


def release(handle: IO[str] | None) -> None:
    if handle is None:
        return
    try:
        # Emptied while still held, so a leftover record never names a finished holder.
        handle.seek(0)
        handle.truncate()
        handle.flush()
    except OSError:
        pass
    try:
        fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def owner(run_dir: Path) -> dict | None:
    """Who holds the run's lock, or None when nobody does (finished, dead, or never locked).

    The kernel decides (see the module docstring); the record only names the holder.
    """
    path = lock_path(run_dir)
    try:
        handle = path.open("r")
    except FileNotFoundError:
        return None
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return _read(handle)
        fcntl.flock(handle, fcntl.LOCK_UN)
    return None
