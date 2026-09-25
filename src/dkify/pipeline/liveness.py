"""Whether a pipeline run is live: one exclusive `flock` per run (#344). [NOLOG]

`dkify auto run`/`resume` hold `.dk/runs/<id>/pipeline.lock` for as long as they walk the
pipeline. The kernel drops the lock the moment the process dies, however it dies, so
two walkers of one run can never overlap. The file also records who holds it (pid,
host, when), and is emptied on a normal release.

READERS NEVER LOCK. `owner()` used to probe with a shared `flock`, and a resume that
tried to take the lock during that probe was refused as if the run were live (#415
review: 44 of 2000). It now reads the record: an empty file is a released lock, a pid
on this host is live exactly while that process exists, and anything it cannot judge —
an unreadable record, another host — is reported live, the side that starts nothing.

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


class RunIsLive(RuntimeError):
    """Another process holds this run's lock."""

    def __init__(self, run_id: str, owner: dict):
        self.run_id = run_id
        self.owner = owner
        super().__init__(f"run {run_id} is live ({describe(owner)}); wait for it or stop it first")


def describe(owner: dict) -> str:
    pid, host = owner.get("pid"), owner.get("host")
    if pid and host:
        return f"pid {pid} on {host}"
    return f"pid {pid}" if pid else "held by another process"


def lock_path(run_dir: Path) -> Path:
    return Path(run_dir) / LOCK_NAME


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


def acquire(run_dir: Path, run_id: str) -> IO[str]:
    """Take the run's lock or raise `RunIsLive`. Keep the handle open to hold it."""
    from dkify.ledger import utc_now

    path = lock_path(run_dir)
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
            raise RunIsLive(run_id, owner) from None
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
        # Emptied while still held: an empty record is how a reader knows it was released.
        handle.seek(0)
        handle.truncate()
        handle.flush()
    except OSError:
        pass
    try:
        fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True   # exists, owned by someone else
    return True


def owner(run_dir: Path) -> dict | None:
    """Who holds the run's lock, or None when nobody does (finished, dead, or never locked).

    Never takes a lock itself (see the module docstring).
    """
    path = lock_path(run_dir)
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    except OSError:
        return {}
    if not text.strip():
        return None
    try:
        record = json.loads(text)
        pid = int(record["pid"])
    except (ValueError, TypeError, KeyError):
        return {}
    if not isinstance(record, dict):
        return {}
    if record.get("host") != socket.gethostname():
        return record   # cannot see another host's processes: assume it is running
    return record if _alive(pid) else None
