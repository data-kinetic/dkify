"""Whether a pipeline run is live: one exclusive `flock` per run (#344). [NOLOG]

`dkify auto run`/`resume` hold `.dk/runs/<id>/pipeline.lock` for as long as they walk the
pipeline. The kernel drops the lock the moment the process dies, however it dies, so
"is anyone holding it?" is the liveness test — no heartbeat to go stale, no pid that
might have been reused. The file also records who took it (pid, host, when), which is
what a refusal names.

Before this, nothing distinguished a running pipeline from a dead one: both are a
parent with no `ended_at`. `auto status` offered `resume` for a run that was still
going, and following it started a second agent on the same phase.
"""

from __future__ import annotations

import fcntl
import json
import os
import socket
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


def acquire(run_dir: Path, run_id: str) -> IO[str]:
    """Take the run's lock or raise `RunIsLive`. Keep the handle open to hold it."""
    from dkify.ledger import utc_now

    path = lock_path(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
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
        fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def owner(run_dir: Path) -> dict | None:
    """Who holds the run's lock, or None when nobody does (finished, dead, or never locked).

    Probes with a SHARED lock, so two readers never make each other look live.
    """
    path = lock_path(run_dir)
    if not path.is_file():
        return None
    with path.open("r") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return _read(handle) or {}
        fcntl.flock(handle, fcntl.LOCK_UN)
    return None
