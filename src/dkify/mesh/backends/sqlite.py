"""MeshBackend backed by this checkout's `.dk/dkify.sqlite`.

Per-repo, not `~/.dk-mesh/`. Other machines query it over Tailscale; other checkouts
on the same laptop do not share it unless they keep `on-git` / `on-http`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from dkify.mesh.backends.base import (
    MeshConflict,
    MeshNotFound,
    MeshReadOnly,
    SyncReport,
)
from dkify.mesh.records import (
    DEFAULT_HANDOFF_EXPIRY_DAYS,
    DEFAULT_STALE_DAYS,
    DEFAULT_TAG,
    MeshDecision,
    MeshDigest,
    MeshHandoff,
    MeshProject,
    MeshResponse,
    MeshStatus,
    decision_slug,
    is_stale,
    slugify,
    utc_now,
)
from dkify.store.db import dumps, loads, open_store


def _require_writable(writable: bool) -> None:
    if not writable:
        raise MeshReadOnly("this mesh is configured read-only; `dkify mesh enroll` to write")


class SqliteBackend:
    """This checkout's sqlite store — `mesh.mode: on-sqlite`."""

    kind = "sqlite"

    def __init__(self, project_root: Path, *, writable: bool = True):
        self.project_root = Path(project_root)
        self.writable = writable

    def ensure(self, tag: str = DEFAULT_TAG) -> None:
        with open_store(self.project_root):
            pass

    def health(self) -> str:
        from dkify.store.db import db_path

        path = db_path(self.project_root)
        return "ok" if path.is_file() else f"missing: {path}"

    def sync(self) -> SyncReport:
        return SyncReport(message="no sync for an on-sqlite mesh — serve it over Tailscale")

    def enroll(self, project: MeshProject) -> MeshProject:
        _require_writable(self.writable)
        self.ensure(project.tag)
        now = utc_now()
        with open_store(self.project_root) as con:
            existing = con.execute(
                "SELECT enrolled_at FROM mesh_projects WHERE name = ? AND tag = ?",
                (project.name, project.tag),
            ).fetchone()
            enrolled_at = existing["enrolled_at"] if existing else project.enrolled_at.isoformat()
            con.execute(
                """
                INSERT INTO mesh_projects (
                    name, tag, repo_remote, repo_path, agents, enrolled_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name, tag) DO UPDATE SET
                    repo_remote = excluded.repo_remote,
                    repo_path = excluded.repo_path,
                    agents = excluded.agents,
                    last_seen_at = excluded.last_seen_at
                """,
                (
                    project.name,
                    project.tag,
                    project.repo_remote,
                    project.repo_path,
                    dumps(list(project.agents)),
                    enrolled_at,
                    now.isoformat(),
                ),
            )
        return MeshProject.from_dict({
            **project.to_dict(),
            "enrolled_at": enrolled_at,
            "last_seen_at": now.isoformat(),
        })

    def list_projects(self, tag: str = DEFAULT_TAG) -> list[MeshProject]:
        with open_store(self.project_root) as con:
            rows = con.execute(
                "SELECT * FROM mesh_projects WHERE tag = ? ORDER BY name", (tag,)
            ).fetchall()
        return [
            MeshProject.from_dict({
                "name": r["name"],
                "tag": r["tag"],
                "repo_remote": r["repo_remote"],
                "repo_path": r["repo_path"],
                "agents": loads(r["agents"], []),
                "enrolled_at": r["enrolled_at"],
                "last_seen_at": r["last_seen_at"],
            })
            for r in rows
        ]

    def remove_project(self, name: str, tag: str = DEFAULT_TAG) -> None:
        _require_writable(self.writable)
        with open_store(self.project_root) as con:
            cur = con.execute(
                "DELETE FROM mesh_projects WHERE name = ? AND tag = ?", (name, tag)
            )
            if cur.rowcount == 0:
                raise MeshNotFound(f"{name} is not enrolled in tag {tag}")
            con.execute("DELETE FROM mesh_status WHERE project = ? AND tag = ?", (name, tag))

    def get_status(self, name: str, tag: str = DEFAULT_TAG) -> MeshStatus | None:
        with open_store(self.project_root) as con:
            row = con.execute(
                "SELECT * FROM mesh_status WHERE project = ? AND tag = ?", (name, tag)
            ).fetchone()
        if row is None:
            return None
        return MeshStatus.from_dict({
            "project": row["project"],
            "tag": row["tag"],
            "branch": row["branch"],
            "active_spec": row["active_spec"],
            "stage": row["stage"],
            "blocking_on": loads(row["blocking_on"], []),
            "blocked_by_us": loads(row["blocked_by_us"], []),
            "notes": row["notes"],
            "updated_at": row["updated_at"],
            "updated_by": row["updated_by"],
            "revision": row["revision"],
        })

    def put_status(self, status: MeshStatus, *, if_match: int | None = None) -> MeshStatus:
        _require_writable(self.writable)
        self.ensure(status.tag)
        current = self.get_status(status.project, status.tag)
        if current and if_match is not None and current.revision != if_match:
            raise MeshConflict(
                f"status for {status.project} is at revision {current.revision}, not {if_match}",
                current.revision,
            )
        updated = MeshStatus(
            project=status.project,
            tag=status.tag,
            branch=status.branch,
            active_spec=status.active_spec,
            stage=status.stage,
            blocking_on=status.blocking_on,
            blocked_by_us=status.blocked_by_us,
            notes=status.notes,
            updated_at=utc_now(),
            updated_by=status.updated_by,
            revision=(current.revision if current else 0) + 1,
        )
        with open_store(self.project_root) as con:
            con.execute(
                """
                INSERT INTO mesh_status (
                    project, tag, branch, active_spec, stage, blocking_on, blocked_by_us,
                    notes, updated_at, updated_by, revision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project, tag) DO UPDATE SET
                    branch = excluded.branch,
                    active_spec = excluded.active_spec,
                    stage = excluded.stage,
                    blocking_on = excluded.blocking_on,
                    blocked_by_us = excluded.blocked_by_us,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at,
                    updated_by = excluded.updated_by,
                    revision = excluded.revision
                """,
                (
                    updated.project,
                    updated.tag,
                    updated.branch,
                    updated.active_spec,
                    updated.stage,
                    dumps(list(updated.blocking_on)),
                    dumps(list(updated.blocked_by_us)),
                    updated.notes,
                    updated.updated_at.isoformat(),
                    updated.updated_by,
                    updated.revision,
                ),
            )
        return updated

    def open_handoff(self, handoff: MeshHandoff) -> MeshHandoff:
        _require_writable(self.writable)
        self.ensure(handoff.tag)
        stamp = handoff.opened_at.strftime("%Y-%m-%d")
        handoff_id = handoff.id or (
            f"{stamp}-{slugify(handoff.frm, limit=24)}-to-"
            f"{slugify(handoff.to, limit=24)}-{slugify(handoff.topic, limit=40)}"
        )
        created = MeshHandoff(
            id=handoff_id, frm=handoff.frm, to=handoff.to, topic=handoff.topic,
            tag=handoff.tag, body=handoff.body, state="open",
            opened_at=handoff.opened_at, opened_by=handoff.opened_by, revision=1,
        )
        self._write_handoff(created)
        return created

    def _write_handoff(self, handoff: MeshHandoff) -> None:
        with open_store(self.project_root) as con:
            con.execute(
                """
                INSERT INTO mesh_handoffs (
                    id, tag, frm, "to", topic, body, state, opened_at, opened_by,
                    closed_at, closed_by, close_reason, revision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id, tag) DO UPDATE SET
                    frm = excluded.frm,
                    "to" = excluded."to",
                    topic = excluded.topic,
                    body = excluded.body,
                    state = excluded.state,
                    closed_at = excluded.closed_at,
                    closed_by = excluded.closed_by,
                    close_reason = excluded.close_reason,
                    revision = excluded.revision
                """,
                (
                    handoff.id,
                    handoff.tag,
                    handoff.frm,
                    handoff.to,
                    handoff.topic,
                    handoff.body,
                    handoff.state,
                    handoff.opened_at.isoformat(),
                    handoff.opened_by,
                    handoff.closed_at.isoformat() if handoff.closed_at else None,
                    handoff.closed_by,
                    handoff.close_reason,
                    handoff.revision,
                ),
            )
            con.execute(
                "DELETE FROM mesh_handoff_responses WHERE handoff_id = ? AND tag = ?",
                (handoff.id, handoff.tag),
            )
            for r in handoff.responses:
                con.execute(
                    """
                    INSERT INTO mesh_handoff_responses (handoff_id, tag, at, author, message)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (handoff.id, handoff.tag, r.at.isoformat(), r.author, r.message),
                )

    def get_handoff(self, handoff_id: str, tag: str = DEFAULT_TAG) -> MeshHandoff:
        with open_store(self.project_root) as con:
            row = con.execute(
                "SELECT * FROM mesh_handoffs WHERE id = ? AND tag = ?", (handoff_id, tag)
            ).fetchone()
            if row is None:
                raise MeshNotFound(f"no handoff {handoff_id}")
            responses = con.execute(
                """
                SELECT at, author, message FROM mesh_handoff_responses
                WHERE handoff_id = ? AND tag = ? ORDER BY id
                """,
                (handoff_id, tag),
            ).fetchall()
        return MeshHandoff.from_dict({
            "id": row["id"],
            "tag": row["tag"],
            "from": row["frm"],
            "to": row["to"],
            "topic": row["topic"],
            "body": row["body"],
            "state": row["state"],
            "opened_at": row["opened_at"],
            "opened_by": row["opened_by"],
            "closed_at": row["closed_at"],
            "closed_by": row["closed_by"],
            "close_reason": row["close_reason"],
            "revision": row["revision"],
            "responses": [
                {"at": r["at"], "author": r["author"], "message": r["message"]}
                for r in responses
            ],
        })

    def list_handoffs(
        self,
        tag: str = DEFAULT_TAG,
        *,
        state: str | None = None,
        project: str | None = None,
        role: str | None = None,
    ) -> list[MeshHandoff]:
        sql = "SELECT id FROM mesh_handoffs WHERE tag = ?"
        args: list = [tag]
        if state in ("open", "closed"):
            sql += " AND state = ?"
            args.append(state)
        sql += " ORDER BY opened_at DESC"
        with open_store(self.project_root) as con:
            ids = [r["id"] for r in con.execute(sql, args).fetchall()]
        out = [self.get_handoff(hid, tag) for hid in ids]
        if project:
            if role == "from":
                out = [h for h in out if h.frm == project]
            elif role == "to":
                out = [h for h in out if h.to == project]
            else:
                out = [h for h in out if project in (h.frm, h.to)]
        return out

    def respond(self, handoff_id: str, author: str, message: str,
                tag: str = DEFAULT_TAG) -> MeshHandoff:
        _require_writable(self.writable)
        handoff = self.get_handoff(handoff_id, tag)
        updated = handoff.with_response(MeshResponse(at=utc_now(), author=author, message=message))
        self._write_handoff(updated)
        return updated

    def close_handoff(self, handoff_id: str, closed_by: str, reason: str = "",
                      tag: str = DEFAULT_TAG, *, if_match: int | None = None) -> MeshHandoff:
        _require_writable(self.writable)
        from dataclasses import replace

        handoff = self.get_handoff(handoff_id, tag)
        if if_match is not None and handoff.revision != if_match:
            raise MeshConflict(
                f"handoff is at revision {handoff.revision}, not {if_match}", handoff.revision
            )
        if handoff.state == "closed":
            return handoff
        closed = replace(
            handoff, state="closed", closed_at=utc_now(), closed_by=closed_by,
            close_reason=reason or None, revision=handoff.revision + 1,
        )
        self._write_handoff(closed)
        return closed

    def create_decision(self, decision: MeshDecision) -> tuple[MeshDecision, bool]:
        if not decision.title.strip():
            raise ValueError("Decision title must not be blank")
        _require_writable(self.writable)
        self.ensure(decision.tag)
        slug = decision.slug or decision_slug(decision.decided_on, decision.title)
        with open_store(self.project_root) as con:
            existing = con.execute(
                "SELECT * FROM mesh_decisions WHERE slug = ? AND tag = ?",
                (slug, decision.tag),
            ).fetchone()
            if existing:
                return self._decision_from_row(existing), False
            from dataclasses import replace

            created = replace(decision, slug=slug)
            con.execute(
                """
                INSERT INTO mesh_decisions (
                    slug, tag, title, decided_on, projects, status, body,
                    superseded_by, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created.slug,
                    created.tag,
                    created.title,
                    created.decided_on.isoformat(),
                    dumps(list(created.projects)),
                    created.status,
                    created.body,
                    created.superseded_by,
                    created.created_at.isoformat(),
                    created.created_by,
                ),
            )
        return created, True

    def list_decisions(self, tag: str = DEFAULT_TAG, *,
                       since: date | None = None) -> list[MeshDecision]:
        with open_store(self.project_root) as con:
            rows = con.execute(
                "SELECT * FROM mesh_decisions WHERE tag = ? ORDER BY decided_on DESC, slug DESC",
                (tag,),
            ).fetchall()
        out = []
        for row in rows:
            decision = self._decision_from_row(row)
            if since and decision.decided_on < since:
                continue
            out.append(decision)
        return out

    def _decision_from_row(self, row) -> MeshDecision:
        return MeshDecision.from_dict({
            "slug": row["slug"],
            "title": row["title"],
            "decided_on": row["decided_on"],
            "tag": row["tag"],
            "projects": loads(row["projects"], []),
            "status": row["status"],
            "body": row["body"],
            "superseded_by": row["superseded_by"],
            "created_at": row["created_at"],
            "created_by": row["created_by"],
        })

    def digest(
        self,
        tag: str = DEFAULT_TAG,
        *,
        project: str | None = None,
        stale_days: int = DEFAULT_STALE_DAYS,
        expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS,
    ) -> MeshDigest:
        now = utc_now()
        projects = self.list_projects(tag)
        handoffs = self.list_handoffs(tag, state="open")
        decisions = self.list_decisions(tag)[:5]
        return MeshDigest(
            tag=tag,
            projects=len(projects),
            stale_projects=tuple(
                p.name for p in projects
                if is_stale(p, self.get_status(p.name, tag), stale_days, now)
            ),
            open_handoffs=len(handoffs),
            expired_handoffs=sum(1 for h in handoffs if h.is_expired(expiry_days, now)),
            handoffs_to_me=sum(1 for h in handoffs if project and h.to == project),
            recent_decisions=tuple((d.slug, d.title) for d in decisions),
        )
