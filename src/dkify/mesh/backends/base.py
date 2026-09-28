"""What a mesh backend has to be able to do.

WHY A PROTOCOL AT ALL. The filesystem mesh had no storage layer: twelve module-level
functions each built a path AND did the I/O, and every Typer command called them
directly. `mesh_root()` was read *inside* the commands, so there was no injection point
anywhere — swapping the storage meant rewriting all eleven commands.

`digest()` is on the interface rather than composed from the others on purpose. It runs
in a SessionStart hook, and the filesystem version answered it by opening every handoff
file and substring-scanning each one. A hosted backend can answer it in one round trip;
an interface that made it three would give that away.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

from dkify.mesh.records import (
    DEFAULT_HANDOFF_EXPIRY_DAYS,
    DEFAULT_STALE_DAYS,
    DEFAULT_TAG,
    MeshDecision,
    MeshDigest,
    MeshHandoff,
    MeshProject,
    MeshStatus,
)


class MeshError(RuntimeError):
    """Base for anything a backend refuses to do, with safe diagnostic evidence."""

    def __init__(self, message: str, *, kind: str | None = None, status: int | None = None,
                 request_id: str | None = None):
        self.kind, self.status, self.request_id = kind, status, request_id
        super().__init__(message + (f" (request {request_id})" if request_id else ""))


class MeshConflict(MeshError):
    """Somebody else wrote first.

    Carries the revision they wrote, so the caller can rebase on it rather than retry
    blindly. The filesystem mesh had no way to express this — the losing write vanished.
    """

    def __init__(self, message: str, current_revision: int | None = None, **diagnostic):
        super().__init__(message, **diagnostic)
        self.current_revision = current_revision


class MeshUnavailable(MeshError):
    """The backend could not be reached. Distinct from a refusal — it may work later,
    which is what makes queueing the write a sensible response rather than an error."""


class MeshForbidden(MeshError):
    """Authenticated, but not allowed."""


class MeshReadOnly(MeshError):
    """This project has not enrolled, or is configured read-only."""


class MeshNotFound(MeshError):
    """No such project, handoff, or decision."""


class MeshUnsupported(MeshError):
    """The control plane does not expose this operation at all (#372).

    Distinct from `MeshNotFound` — which is about a record — and from `MeshUnavailable`,
    which may work later and so is queued. This will not work later; it is refused.
    """


@runtime_checkable
class MeshBackend(Protocol):
    """Where mesh records live.

    Implementations: `LocalBackend` (filesystem, the offline story and the default),
    `GitBackend` (local + a synced git remote), `HttpBackend` (the DK-OS API).
    """

    kind: str
    writable: bool

    def ensure(self, tag: str = DEFAULT_TAG) -> None: ...
    def health(self) -> str: ...

    # projects
    def enroll(self, project: MeshProject) -> MeshProject: ...
    def list_projects(self, tag: str = DEFAULT_TAG) -> list[MeshProject]: ...
    def remove_project(self, name: str, tag: str = DEFAULT_TAG) -> None: ...

    # status
    def get_status(self, name: str, tag: str = DEFAULT_TAG) -> MeshStatus | None: ...
    def put_status(self, status: MeshStatus, *, if_match: int | None = None) -> MeshStatus: ...

    # handoffs
    def open_handoff(self, handoff: MeshHandoff) -> MeshHandoff: ...
    def get_handoff(self, handoff_id: str, tag: str = DEFAULT_TAG) -> MeshHandoff: ...
    def list_handoffs(
        self,
        tag: str = DEFAULT_TAG,
        *,
        state: str | None = None,
        project: str | None = None,
        role: str | None = None,
    ) -> list[MeshHandoff]: ...
    def respond(self, handoff_id: str, author: str, message: str,
                tag: str = DEFAULT_TAG) -> MeshHandoff: ...
    def close_handoff(self, handoff_id: str, closed_by: str, reason: str = "",
                      tag: str = DEFAULT_TAG, *, if_match: int | None = None) -> MeshHandoff: ...

    # decisions
    def create_decision(self, decision: MeshDecision) -> tuple[MeshDecision, bool]: ...
    def list_decisions(self, tag: str = DEFAULT_TAG, *,
                       since: date | None = None) -> list[MeshDecision]: ...

    # aggregate
    def digest(
        self,
        tag: str = DEFAULT_TAG,
        *,
        project: str | None = None,
        stale_days: int = DEFAULT_STALE_DAYS,
        expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS,
    ) -> MeshDigest: ...

    def sync(self) -> "SyncReport": ...


class SyncReport:
    """What a sync actually did.

    Returned rather than printed, and populated rather than assumed, because the
    predecessor ran every git call with `check=False` and inspected no return code —
    so a rejected push and a conflicted rebase both looked exactly like success.
    """

    def __init__(
        self,
        *,
        pulled: bool = False,
        pushed: bool = False,
        conflicts: list[str] | None = None,
        message: str = "",
    ):
        self.pulled = pulled
        self.pushed = pushed
        self.conflicts = conflicts or []
        self.message = message

    @property
    def ok(self) -> bool:
        return not self.conflicts

    def __repr__(self) -> str:
        return (
            f"SyncReport(pulled={self.pulled}, pushed={self.pushed}, "
            f"conflicts={self.conflicts}, message={self.message!r})"
        )
