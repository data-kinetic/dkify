"""Explicit, archived-source decision repair with immutable review and retry. [NOLOG]"""
from __future__ import annotations

from datetime import UTC, datetime, date
import json
from pathlib import Path
from uuid import UUID, NAMESPACE_URL, uuid5

from dkify import auth
from dkify.mesh.backends.base import MeshError
from dkify.credential_store import CredentialStoreError
from dkify.run_sync import content_hash, canonical_bytes
from dkify.store.db import open_store, utc_now_iso


class ReconciliationError(MeshError):
    pass


def _uuid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ReconciliationError("Decision and mutation identities must be UUIDs") from None


def _call(target, method, decision_id, body=None):
    try:
        credential = auth.bound_credential(**target.binding)
    except CredentialStoreError as exc:
        raise ReconciliationError(str(exc)) from None
    target.token = credential.token
    return target._request(method, f"decisions/{decision_id}/reconciliation", body=body)


def _table(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS mesh_decision_repairs (
        id TEXT PRIMARY KEY, binding TEXT NOT NULL, decision_id TEXT NOT NULL, body TEXT NOT NULL,
        before_record TEXT NOT NULL, archive_bytes TEXT NOT NULL, archive_hash TEXT NOT NULL,
        state TEXT NOT NULL, receipt TEXT, created_at TEXT NOT NULL)""")


def _archive(raw):
    try:
        record = json.loads(raw)
        keys = {"tag", "slug", "title", "body", "projects", "status", "decidedOn", "createdBy", "createdAt"}
        if (not isinstance(record, dict) or set(record) != keys or any(not isinstance(record[k], str)
                for k in keys - {"projects"}) or not record["title"].strip()
                or not isinstance(record["projects"], list) or any(not isinstance(p, str) for p in record["projects"])
                or record["status"] not in ("ACCEPTED", "SUPERSEDED")):
            raise ValueError()
        at = datetime.fromisoformat(record["createdAt"].replace("Z", "+00:00"))
        if at.utcoffset() is None:
            raise ValueError()
        # Match server serialization, without changing the retained archive bytes.
        return {**record, "title": record["title"].strip(), "decidedOn": date.fromisoformat(record["decidedOn"]).isoformat(),
                "createdAt": at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")}
    except (ValueError, TypeError, KeyError):
        raise ReconciliationError("Archive must contain the complete original decision record with explicit dates and attribution") from None


def _snapshot(target, decision_id):
    result = _call(target, "GET", decision_id)
    if (not isinstance(result, dict) or result.get("schema") != "dk.decision-reconciliation.v1"
            or not isinstance(result.get("decision"), dict)
            or content_hash(result["decision"]) != result.get("content_hash")):
        raise ReconciliationError("Current decision snapshot has no matching evidence hash")
    return result


def prepare(root, target, decision_id, *, archive_file, source):
    """Preview the exact before/after and retain the original archive before any repair."""
    decision_id = _uuid(decision_id)
    if not isinstance(source, str) or not 1 <= len(source.strip()) <= 500:
        raise ReconciliationError("An archive source reference is required")
    raw = Path(archive_file).read_bytes().decode("utf-8")
    record = _archive(raw)
    current = _snapshot(target, decision_id)
    if any(record[key] != current["decision"].get(key) for key in ("tag", "slug")):
        raise ReconciliationError("Archive slug and tag must preserve the existing decision identity")
    archive = {"source": source.strip(), "record": record, "sha256": content_hash(record)}
    identity = str(uuid5(NAMESPACE_URL, canonical_bytes([target.binding, decision_id, current["content_hash"], archive]).decode()))
    body = {"mutation_id": identity, "expected_hash": current["content_hash"], "archive": archive}
    import hashlib
    with open_store(root) as connection:
        _table(connection)
        connection.execute("INSERT OR IGNORE INTO mesh_decision_repairs VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (identity, canonical_bytes(target.binding).decode(), decision_id, canonical_bytes(body).decode(),
                            canonical_bytes(current["decision"]).decode(), raw, "sha256:" + hashlib.sha256(raw.encode()).hexdigest(),
                            "prepared", None, utc_now_iso()))
    return {"mutation_id": identity, "decision_id": decision_id, "binding": target.binding,
            "expected_hash": current["content_hash"], "before": current["decision"], "after": record,
            "archive_source": source, "state": "prepared", "remote_changed": False}


def apply(root, target, mutation_id):
    """Apply only the reviewed mutation; retries never replace its comparison base."""
    mutation_id = _uuid(mutation_id)
    with open_store(root) as connection:
        _table(connection)
        row = connection.execute("SELECT * FROM mesh_decision_repairs WHERE id=?", (mutation_id,)).fetchone()
        if row is None:
            raise ReconciliationError("Preview the archived decision repair before applying it")
        row = dict(row)
    if json.loads(row["binding"]) != target.binding:
        raise ReconciliationError("Repair belongs to another profile, organization or destination")
    body = json.loads(row["body"])
    if (body.get("mutation_id") != mutation_id or content_hash(body["archive"]["record"]) != body["archive"]["sha256"]
            or body["expected_hash"] != content_hash(json.loads(row["before_record"]))):
        raise ReconciliationError("Prepared repair evidence is inconsistent; source archives were retained")
    expected_id = str(uuid5(NAMESPACE_URL, canonical_bytes(
        [target.binding, row["decision_id"], body["expected_hash"], body["archive"]]).decode()))
    import hashlib
    if (expected_id != mutation_id or _archive(row["archive_bytes"]) != body["archive"]["record"]
            or "sha256:" + hashlib.sha256(row["archive_bytes"].encode()).hexdigest() != row["archive_hash"]):
        raise ReconciliationError("Prepared repair or original archive was changed; source evidence must be reviewed again")
    result = _call(target, "POST", row["decision_id"], body)
    if (not isinstance(result, dict) or result.get("schema") != "dk.decision-reconciliation.receipt.v1"
            or result.get("mutation_id") != mutation_id or result.get("decision_id") != row["decision_id"]
            or result.get("stored") is not True or type(result.get("replayed")) is not bool
            or result.get("content_hash") != content_hash({"decision_id": row["decision_id"], **body})
            or result.get("record_hash") != body["archive"]["sha256"]):
        raise ReconciliationError("Repair acknowledgement does not match the reviewed mutation; retry the same mutation ID")
    with open_store(root) as connection:
        connection.execute("UPDATE mesh_decision_repairs SET state='stored_unverified', receipt=? WHERE id=?",
                           (json.dumps(result), mutation_id))
    state = "stored_unverified"
    try:
        current = _snapshot(target, row["decision_id"])
        if current["content_hash"] == result["record_hash"]:
            state = "verified"
    except MeshError:
        pass
    with open_store(root) as connection:
        connection.execute("UPDATE mesh_decision_repairs SET state=? WHERE id=?", (state, mutation_id))
    return {**result, "state": state, "readback_matches": state == "verified"}
