"""Run ID formats, with hashed identities. [NOLOG]"""
from __future__ import annotations
import hashlib
from datetime import UTC, datetime
from uuid import uuid4


def _parts(identity: str, when: datetime | None) -> tuple[str, str]:
    return ((when or datetime.now(UTC)).strftime("%Y-%m-%dT%H-%M-%SZ"),
            hashlib.sha256(identity.encode()).hexdigest())


def engine_run_id(command: str, agent: str = "", *, when: datetime | None = None) -> str:
    """Random suffix prevents parent/child and concurrent worker collisions."""
    stamp, digest = _parts(agent, when)
    suffix = (digest[:6] if agent else "000000") + uuid4().hex[:6]
    safe = command.replace("/", "-").replace(" ", "-")
    return f"{stamp}-{safe}-{suffix}"


def distributor_run_id(task_id: str, alias: str, *, when: datetime | None = None) -> str:
    """Retain the historical deterministic task/alias format."""
    stamp, digest = _parts(alias, when)
    return f"{stamp}-{task_id}-{digest[:8]}"
