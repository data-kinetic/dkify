"""The mesh's record types.

Markdown stops being the schema here and becomes one *serialization* of it.

WHAT IT WAS. Records were rendered as markdown with bold-key lines and read back out
with four module-level regexes. `From`/`To` was matched by scanning every file's text
for the literal `**From**: <name>`, on every call. A field nobody wrote a flag for —
`blocking_on`, `blocked_by_us` — rendered `_none_` forever, because the renderer knew
about it and the CLI did not.

TWO INVARIANTS CARRIED OVER DELIBERATELY, because the original reasoning was right:

  Expiry and staleness are DERIVED, never stored. Stamping an `expired` flag needs a
  writer, and the only candidate is whoever happens to read the record next — which
  makes a reader a writer of somebody else's path, and turns every read into a merge
  conflict on the next sync.

  Status has ONE writer per project. What is new is `revision`, so that two writers
  is a detectable condition rather than a silently lost write.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Literal

SCHEMA = "dk.mesh.v1"

DEFAULT_TAG = "default"
DEFAULT_STALE_DAYS = 7
DEFAULT_HANDOFF_EXPIRY_DAYS = 30

HandoffState = Literal["open", "closed"]
DecisionStatus = Literal["accepted", "superseded"]


def utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_dt(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def slugify(text: str, *, limit: int = 100) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")[:limit]


def decision_slug(decided_on: date, title: str) -> str:
    """`2026-08-30-retire-the-v1-task-model` — the natural key a retry re-derives.

    Deriving it means a re-created decision is recognised as the same one without an
    idempotency header, on every backend.
    """
    return f"{decided_on.isoformat()}-{slugify(title)}"


def age_days(from_time: datetime, now: datetime | None = None) -> int:
    return max(0, int(((now or utc_now()) - from_time).total_seconds() // 86400))


@dataclass(frozen=True)
class MeshProject:
    name: str
    tag: str = DEFAULT_TAG
    #: The portable identity. `repo_path` is machine-specific and advisory — the same
    #: project sits at a different path on every developer's laptop.
    repository_id: str | None = None
    repo_remote: str | None = None
    repo_path: str | None = None
    agents: tuple[str, ...] = ()
    enrolled_at: datetime = field(default_factory=utc_now)
    last_seen_at: datetime | None = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "tag": self.tag,
            "repository_id": self.repository_id,
            "repo_remote": self.repo_remote,
            "repo_path": self.repo_path,
            "agents": list(self.agents),
            "enrolled_at": self.enrolled_at.isoformat(),
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MeshProject":
        return cls(
            name=str(data.get("name", "")),
            tag=str(data.get("tag") or DEFAULT_TAG),
            repository_id=data.get("repository_id") or data.get("repositoryId"),
            repo_remote=data.get("repo_remote") or data.get("repoRemote"),
            repo_path=data.get("repo_path") or data.get("repoPath") or data.get("path"),
            agents=tuple(data.get("agents") or ()),
            enrolled_at=_parse_dt(data.get("enrolled_at") or data.get("enrolledAt")) or utc_now(),
            last_seen_at=_parse_dt(data.get("last_seen_at") or data.get("lastSeenAt")),
        )


@dataclass(frozen=True)
class MeshStatus:
    project: str
    tag: str = DEFAULT_TAG
    branch: str | None = None
    active_spec: str | None = None
    stage: str | None = None
    activity: str | None = None
    #: First-class now. The markdown renderer had these and no CLI flag ever set them,
    #: so every status ever published rendered `_none_` for both.
    blocking_on: tuple[str, ...] = ()
    blocked_by_us: tuple[str, ...] = ()
    notes: str = ""
    updated_at: datetime = field(default_factory=utc_now)
    updated_by: str = ""
    #: 0 on a local-only mesh, which has no second writer to race with.
    revision: int = 0

    def __post_init__(self):
        if self.activity is not None and self.stage is not None and self.activity != self.stage:
            raise ValueError("activity and legacy stage must agree")
        value = self.activity if self.activity is not None else self.stage
        object.__setattr__(self, "activity", value)
        object.__setattr__(self, "stage", value)

    def to_dict(self) -> dict:
        return {
            "project": self.project,
            "tag": self.tag,
            "branch": self.branch,
            "active_spec": self.active_spec,
            "stage": self.stage,
            "activity": self.activity,
            "blocking_on": list(self.blocking_on),
            "blocked_by_us": list(self.blocked_by_us),
            "notes": self.notes,
            "updated_at": self.updated_at.isoformat(),
            "updated_by": self.updated_by,
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, data: dict, *, project: str = "", tag: str = DEFAULT_TAG) -> "MeshStatus":
        return cls(
            project=str(data.get("project") or project),
            tag=str(data.get("tag") or tag),
            branch=data.get("branch"),
            active_spec=data.get("active_spec") or data.get("activeSpec"),
            stage=data.get("stage"),
            activity=data.get("activity"),
            blocking_on=tuple(data.get("blocking_on") or data.get("blockingOn") or ()),
            blocked_by_us=tuple(data.get("blocked_by_us") or data.get("blockedByUs") or ()),
            notes=str(data.get("notes") or ""),
            updated_at=_parse_dt(data.get("updated_at") or data.get("updatedAt")) or utc_now(),
            updated_by=str(data.get("updated_by") or data.get("updatedBy") or ""),
            revision=int(data.get("revision") or 0),
        )


@dataclass(frozen=True)
class MeshResponse:
    at: datetime
    author: str
    message: str
    source_id: str | None = None

    def to_dict(self) -> dict:
        return {"at": self.at.isoformat(), "author": self.author, "message": self.message,
                **({"source_id": self.source_id} if self.source_id else {})}

    @classmethod
    def from_dict(cls, data: dict) -> "MeshResponse":
        return cls(
            at=_parse_dt(data.get("at") or data.get("createdAt")) or utc_now(),
            author=str(data.get("author") or ""),
            message=str(data.get("message") or ""),
            source_id=data.get("source_id") or data.get("sourceId"),
        )


@dataclass(frozen=True)
class MeshHandoff:
    id: str
    frm: str
    to: str
    topic: str
    tag: str = DEFAULT_TAG
    body: str = ""
    state: HandoffState = "open"
    opened_at: datetime = field(default_factory=utc_now)
    opened_by: str = ""
    closed_at: datetime | None = None
    closed_by: str | None = None
    close_reason: str | None = None
    responses: tuple[MeshResponse, ...] = ()
    revision: int = 0
    source_id: str | None = None

    @property
    def last_activity(self) -> datetime:
        return self.responses[-1].at if self.responses else self.opened_at

    def age_days(self, now: datetime | None = None) -> int:
        return age_days(self.last_activity, now)

    def is_expired(
        self, expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS, now: datetime | None = None
    ) -> bool:
        """Derived, not stamped. See the module docstring."""
        return self.state == "open" and self.age_days(now) >= expiry_days

    def label(self, now: datetime | None = None) -> str:
        age = self.age_days(now)
        mark = " (expired)" if self.is_expired(now=now) else ""
        return f"{self.frm} → {self.to}: {self.topic} — {age}d{mark}"

    def with_response(self, response: MeshResponse) -> "MeshHandoff":
        return replace(self, responses=(*self.responses, response))

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            **({"source_id": self.source_id} if self.source_id else {}),
            "tag": self.tag,
            "from": self.frm,
            "to": self.to,
            "topic": self.topic,
            "body": self.body,
            "state": self.state,
            "opened_at": self.opened_at.isoformat(),
            "opened_by": self.opened_by,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "closed_by": self.closed_by,
            "close_reason": self.close_reason,
            "responses": [r.to_dict() for r in self.responses],
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MeshHandoff":
        state = str(data.get("state") or "open").lower()
        return cls(
            id=str(data.get("id") or data.get("sourceId") or ""),
            source_id=data.get("source_id") or data.get("sourceId"),
            frm=str(data.get("from") or data.get("frm") or data.get("fromProject") or ""),
            to=str(data.get("to") or data.get("toProject") or ""),
            topic=str(data.get("topic") or ""),
            tag=str(data.get("tag") or DEFAULT_TAG),
            body=str(data.get("body") or ""),
            state="closed" if state == "closed" else "open",
            opened_at=_parse_dt(data.get("opened_at") or data.get("openedAt")) or utc_now(),
            opened_by=str(data.get("opened_by") or data.get("openedBy") or ""),
            closed_at=_parse_dt(data.get("closed_at") or data.get("closedAt")),
            closed_by=data.get("closed_by") or data.get("closedBy"),
            close_reason=data.get("close_reason") or data.get("closeReason"),
            responses=tuple(
                MeshResponse.from_dict(r) for r in (data.get("responses") or [])
            ),
            revision=int(data.get("revision") or 0),
        )


@dataclass(frozen=True)
class MeshDecision:
    slug: str
    title: str
    decided_on: date
    tag: str = DEFAULT_TAG
    projects: tuple[str, ...] = ()
    status: DecisionStatus = "accepted"
    body: str = ""
    superseded_by: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    created_by: str = ""

    def to_dict(self) -> dict:
        return {
            "slug": self.slug,
            "title": self.title,
            "decided_on": self.decided_on.isoformat(),
            "tag": self.tag,
            "projects": list(self.projects),
            "status": self.status,
            "body": self.body,
            "superseded_by": self.superseded_by,
            "created_at": self.created_at.isoformat(),
            "created_by": self.created_by,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MeshDecision":
        decided = data.get("decided_on") or data.get("decidedOn")
        parsed = _parse_dt(decided)
        return cls(
            slug=str(data.get("slug") or ""),
            title=str(data.get("title") or ""),
            decided_on=parsed.date() if parsed else utc_now().date(),
            tag=str(data.get("tag") or DEFAULT_TAG),
            projects=tuple(data.get("projects") or ()),
            status="superseded" if str(data.get("status")).lower() == "superseded" else "accepted",
            body=str(data.get("body") or ""),
            superseded_by=data.get("superseded_by") or data.get("supersededBy") or data.get("supersededById"),
            created_at=_parse_dt(data.get("created_at") or data.get("createdAt")) or utc_now(),
            created_by=str(data.get("created_by") or data.get("createdBy") or ""),
        )


@dataclass
class MeshDigest:
    """One read for the session brief.

    The filesystem mesh answered this by opening every handoff file and substring-scanning
    each one, in a SessionStart hook, on every session start.
    """

    tag: str = DEFAULT_TAG
    projects: int = 0
    stale_projects: tuple[str, ...] = ()
    open_handoffs: int = 0
    expired_handoffs: int = 0
    handoffs_to_me: int = 0
    recent_decisions: tuple[tuple[str, str], ...] = ()
    #: Set when the answer came from a cache because the backend was unreachable.
    stale_read: str | None = None
    generated_at: datetime | None = None
    source: str = "local"


def is_stale(
    project: MeshProject,
    status: MeshStatus | None,
    stale_days: int = DEFAULT_STALE_DAYS,
    now: datetime | None = None,
) -> bool:
    """Freshest evidence first: what it published, then when it was seen, then enrolment.

    Read off record CONTENT rather than file mtime — git does not preserve mtimes across
    a clone, so an mtime-based answer says every project went stale the moment somebody
    checked the mesh out on a new machine.
    """
    last = (status.updated_at if status else None) or project.last_seen_at or project.enrolled_at
    return age_days(last, now) >= stale_days
