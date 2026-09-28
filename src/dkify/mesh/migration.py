"""Lossless, resumable mesh imports. Source archives are never mutated. [NOLOG]"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from dkify.mesh.backends.base import MeshConflict, MeshError, MeshUnsupported
from dkify.mesh.records import MeshDecision, MeshHandoff, MeshProject, MeshStatus
from dkify.run_sync import content_hash
from dkify.telemetry.outbox import _atomic_write


def import_record(source: MeshHandoff | MeshDecision | MeshProject | MeshStatus) -> tuple[str, dict]:
    if isinstance(source, MeshProject):
        return "project", {"sourceId": source.name, "name": source.name, "tag": source.tag,
                           "repoRemote": source.repo_remote, "repoPath": source.repo_path,
                           "agents": list(source.agents), "enrolledAt": source.enrolled_at.isoformat(),
                           "lastSeenAt": source.last_seen_at.isoformat() if source.last_seen_at else None}
    if isinstance(source, MeshStatus):
        return "status", {"sourceId": source.project, "name": source.project, "tag": source.tag,
                          "branch": source.branch, "activeSpec": source.active_spec,
                          "activity": source.activity, "stage": source.activity,
                          "blockingOn": list(source.blocking_on), "blockedByUs": list(source.blocked_by_us),
                          "notes": source.notes, "revision": source.revision,
                          "updatedBy": source.updated_by, "updatedAt": source.updated_at.isoformat()}
    if isinstance(source, MeshHandoff):
        record = {
            "sourceId": source.source_id or source.id, "tag": source.tag, "fromProject": source.frm,
            "toProject": source.to, "topic": source.topic, "body": source.body,
            "state": source.state.upper(), "openedBy": source.opened_by,
            "openedAt": source.opened_at.isoformat(), "revision": source.revision,
            "responses": [{"sourceId": response.source_id or f"{source.source_id or source.id}:response:{index}",
                           "author": response.author, "message": response.message,
                           "createdAt": response.at.isoformat()}
                          for index, response in enumerate(source.responses)],
        }
        for key, value in (("closedBy", source.closed_by), ("closeReason", source.close_reason),
                           ("closedAt", source.closed_at.isoformat() if source.closed_at else None)):
            if value is not None:
                record[key] = value
        return "handoff", record
    record = {
        "sourceId": source.slug, "slug": source.slug, "tag": source.tag,
        "title": source.title, "decidedOn": source.decided_on.isoformat(),
        "projects": list(source.projects), "body": source.body, "createdBy": source.created_by,
        "createdAt": source.created_at.isoformat(), "status": source.status.upper(),
    }
    if source.superseded_by is not None:
        record["supersededBy"] = source.superseded_by
    return "decision", record


def valid_import_receipt(receipt, submitted: dict) -> bool:
    if not isinstance(receipt, dict):
        return False
    if not (receipt.get("schema") == "dk.mesh.import.receipt.v1" and receipt.get("stored") is True
            and type(receipt.get("replayed")) is bool
            and receipt.get("kind") == submitted["kind"]
            and receipt.get("sourceId") == submitted["record"]["sourceId"]
            and receipt.get("contentHash") == submitted["contentHash"]):
        return False
    try:
        UUID(receipt["id"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return True


@dataclass
class MigrationReport:
    landed: int = 0
    already_present: int = 0
    queued: int = 0
    conflicted: int = 0
    failed: int = 0
    records: list[dict] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not (self.queued or self.conflicted or self.failed)


def migrate(source, target, *, tag: str, project_root: Path) -> MigrationReport:
    """Reconcile the complete source and read every landed record back before cutover."""
    report = MigrationReport()
    checkpoint = Path(project_root) / ".dk" / "mesh-migration" / (content_hash(target.binding)[7:] + ".json")

    def record(kind: str, identity: str, state: str, **extra):
        setattr(report, state, getattr(report, state) + 1)
        report.records.append({"kind": kind, "sourceId": identity, "state": state, **extra})
        _atomic_write(checkpoint, json.dumps({"schema": "dk.mesh.migration.v1", "binding": target.binding,
                                            "records": report.records}, sort_keys=True, indent=2))

    records = []
    for project in source.list_projects(tag):
        records.append(project)
        status = source.get_status(project.name, tag)
        if status:
            records.append(status)
    records.extend(source.list_handoffs(tag))
    records.extend(source.list_decisions(tag))
    for source_record in records:
        kind, payload = import_record(source_record)
        identity = payload["sourceId"]
        digest = content_hash(payload)
        try:
            receipt = target.import_record(kind, payload)
            if receipt["state"] == "queued":
                record(kind, identity, "queued", content_hash=digest)
                continue
            if content_hash(target.read_import(kind, receipt, tag)) != digest:
                raise ValueError("import readback does not preserve original evidence")
            state = "already_present" if receipt["state"] == "replayed" else "landed"
            record(kind, identity, state, content_hash=digest, receipt=receipt)
        except MeshUnsupported:
            raise  # the control plane cannot import at all; not a per-record failure
        except MeshConflict:
            record(kind, identity, "conflicted", content_hash=digest)
        except (MeshError, OSError, ValueError):
            record(kind, identity, "failed", content_hash=digest)
    return report
