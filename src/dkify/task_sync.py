"""Certified task-sequence publication with immutable destination-bound replay. [NOLOG]"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import urllib.error
import urllib.request
from importlib.resources import files
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from uuid import UUID

from dkify import __version__, auth
from dkify.credential_store import CredentialStoreError
from dkify.graph.build import parse_tasks
from dkify.graph.model import Graph
from dkify.run_sync import _validate, canonical_bytes, content_hash
from dkify.store.db import open_store, utc_now_iso

SCHEMA = "dk.task-sequence.v1"


def schema() -> dict:
    packaged = files("dkify.schemas").joinpath("exported/dk.task-sequence.v1.json")
    if packaged.is_file():
        return json.loads(packaged.read_text())
    return json.loads((Path(__file__).resolve().parents[2] / "schemas/dk.task-sequence.v1.json").read_text())


def validate_payload(payload: dict) -> list[str]:
    errors = _validate(payload, schema())
    if errors:
        return errors
    artifacts = payload["artifacts"]
    if {item["kind"] for item in artifacts} != {"specify", "clarify", "plan", "tasks"}:
        errors.append("Exactly one artifact per refinement phase is required")
    for item in artifacts:
        path = PurePosixPath(item["path"])
        if path.is_absolute() or ".." in path.parts or "\\" in item["path"]:
            errors.append("Artifact paths must be relative repository paths")
    ids = [task["id"] for task in payload["tasks"]]
    if len(ids) != len(set(ids)):
        errors.append("Task identities must be unique")
    dependencies = {task["id"]: task["depends_on"] for task in payload["tasks"]}
    if any(dep not in dependencies for deps in dependencies.values() for dep in deps):
        errors.append("Dependencies must name existing tasks")
    else:
        from collections import deque
        remaining = {task: len(set(deps)) for task, deps in dependencies.items()}
        dependants = {task: [] for task in dependencies}
        for task, deps in dependencies.items():
            for dep in set(deps):
                dependants[dep].append(task)
        ready = deque(task for task, count in remaining.items() if not count)
        visited = 0
        while ready:
            visited += 1
            for task in dependants[ready.popleft()]:
                remaining[task] -= 1
                if not remaining[task]:
                    ready.append(task)
        if visited != len(remaining):
            errors.append("Dependencies must not contain cycles")
    return errors


def _revision_reader(root: Path, revision: str):
    """Read certified artifacts from the COMMITTED revision, newline-normalised like `read_text()`."""
    def read(path: Path) -> str:
        rel = Path(path).resolve().relative_to(root).as_posix()
        shown = subprocess.run(["git", "show", f"{revision}:./{rel}"], cwd=root, capture_output=True)
        if shown.returncode:
            raise ValueError("Commit every certified artifact before publishing its source revision")
        return shown.stdout.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    return read


def build_payload(root: Path, *, feature: str, repository_id: str, project_id: str, source: dict | None = None) -> dict:
    from dkify.graph.fingerprint import HELD
    from dkify.pipeline.refinement import RefinementRequired, require_refinement, feature_dir
    root = Path(root).resolve()
    certificate = require_refinement(root, feature)
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    directory = feature_dir(root, feature)
    clarify = certificate.get("clarify_evidence") or (directory / "spec.md").relative_to(root).as_posix()
    paths = {"specify": (directory / "spec.md").relative_to(root).as_posix(), "clarify": clarify,
             "plan": (directory / "plan.md").relative_to(root).as_posix(),
             "tasks": (directory / "tasks.md").relative_to(root).as_posix()}
    read = _revision_reader(root, revision)
    try:
        # The execution rules — markers and gate glyphs are not content, legacy certificates
        # are proven from history — applied to the COMMITTED bytes, not the working tree.
        require_refinement(root, feature, read=read)
    except RefinementRequired as exc:
        raise ValueError(f"Certified artifacts differ from HEAD; commit them before publication ({exc})") from exc
    artifacts = []
    for kind, path in paths.items():
        result = subprocess.run(["git", "show", f"{revision}:./{path}"], cwd=root, capture_output=True)
        if result.returncode:
            raise ValueError("Commit every certified artifact before publishing its source revision")
        artifacts.append({"kind": kind, "path": path, "sha256": "sha256:" + hashlib.sha256(result.stdout).hexdigest()})
    task_text = read(root / paths["tasks"])
    nodes, edges, diagnostics = parse_tasks(task_text, feature=feature)
    if any(item.level == "error" for item in diagnostics) or Graph(nodes=nodes, edges=edges).cycles():
        raise ValueError("Canonical tasks contain invalid identities or dependency cycles")
    # Held rows (⏸/⛔) are not published — the control-plane contract has no status field,
    # and before this change they were invisible to the parser anyway.
    held = {n.id for n in nodes if n.type == "task" and n.attrs.get("status") in HELD}
    task_nodes = [n for n in nodes if n.type == "task" and n.id not in held]
    task_ids = {n.id for n in task_nodes}
    published = [e for e in edges if e.type == "depends-on" and e.frm in task_ids]
    if any(e.to in held for e in published):
        raise ValueError("A published task depends on a deferred or blocked task; resolve that task first")
    if any(e.to not in task_ids for e in published):
        raise ValueError("Canonical task dependency references a missing task")
    tasks = [{"id": node.attrs["task_id"], "title": node.label,
              "depends_on": [e.to.rsplit("/", 1)[-1] for e in published if e.frm == node.id]}
             for node in task_nodes]
    payload = {"schema": SCHEMA, "repository_id": repository_id, "project_id": project_id,
               "feature": feature, "source_revision": revision, "artifacts": artifacts, "tasks": tasks}
    if source:
        payload["source"] = source
    errors = validate_payload(payload)
    if errors:
        raise ValueError("Invalid task sequence: " + "; ".join(errors))
    return payload


def _table(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS feature_publications (
        id TEXT PRIMARY KEY, profile TEXT NOT NULL, org_id TEXT NOT NULL, api_base TEXT NOT NULL,
        payload TEXT NOT NULL, base_hash TEXT, state TEXT NOT NULL, receipt TEXT, created_at TEXT NOT NULL)""")


def _request(profile: str, org: str, base: str, method: str, path: str, *, body=None, base_hash=None, idempotency_key=None):
    credential = auth.bound_credential(profile=profile, org_id=org, api_base=base)
    request = urllib.request.Request(f"{base}/orgs/{quote(org, safe='')}/{path}", method=method,
                                     data=canonical_bytes(body) if body is not None else None,
                                     headers={"User-Agent": f"dkify/{__version__}", "Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", "Bearer " + credential.token)
    if base_hash:
        request.add_header("If-Match", base_hash)
    if body is not None:
        request.add_header("Idempotency-Key", idempotency_key if idempotency_key is not None else content_hash(body))
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except (OSError, ValueError):
        return 0, None


def prepare(root: Path, payload: dict, *, profile: str, org_id: str, api_base: str) -> dict:
    """Capture the authoring session's current base once; retries never adopt a newer base."""
    errors = validate_payload(payload)
    if errors:
        raise ValueError("Invalid task sequence: " + "; ".join(errors))
    base = auth.normalize_api_base(api_base)
    identity = content_hash([profile, org_id, base, payload])
    with open_store(root) as connection:
        _table(connection)
        existing = connection.execute("SELECT * FROM feature_publications WHERE id=?", (identity,)).fetchone()
        if existing:
            return dict(existing)
    path = f"features/by-repository/{quote(payload['repository_id'], safe='')}/{quote(payload['feature'], safe='')}"
    expected = None
    try:
        status, current = _request(profile, org_id, base, "GET", path)
    except CredentialStoreError:
        status, current = 0, None
    if status == 200:
        if (not isinstance(current, dict) or current.get("schema") != "dk.task-sequence.current.v1"
                or not isinstance(current.get("task_sequence"), dict)
                or content_hash(current["task_sequence"]) != current.get("content_hash")
                or current["task_sequence"].get("repository_id") != payload["repository_id"]
                or current["task_sequence"].get("feature") != payload["feature"]):
            raise ValueError("Current publication response does not match the requested feature")
        expected = current["content_hash"]
    elif status not in (0, 404, 502, 503, 504):
        raise ValueError(f"Current publication lookup failed with HTTP {status}")
    with open_store(root) as connection:
        _table(connection)
        connection.execute("INSERT OR IGNORE INTO feature_publications VALUES(?,?,?,?,?,?,?,?,?)",
                           (identity, profile, org_id, base, canonical_bytes(payload).decode(), expected, "pending", None, utc_now_iso()))
        return dict(connection.execute("SELECT * FROM feature_publications WHERE id=?", (identity,)).fetchone())


def valid_receipt(body, payload: dict) -> bool:
    if not isinstance(body, dict):
        return False
    if (body.get("schema") != "dk.task-sequence.receipt.v1" or body.get("stored") is not True
            or type(body.get("replayed")) is not bool or type(body.get("active")) is not bool
            or body.get("content_hash") != content_hash(payload)
            or body.get("source_revision") != payload["source_revision"]
            or not isinstance(body.get("tasks"), list)):
        return False
    current_hash = body.get("current_content_hash")
    if current_hash is not None and (not isinstance(current_hash, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", current_hash)):
        return False
    if "current_content_hash" not in body or (not body["active"] and current_hash == body["content_hash"]):
        return False
    if body["active"] and current_hash != body["content_hash"]:
        return False
    try:
        UUID(body["feature_id"])
        ids = [item["id"] for item in body["tasks"]]
        if len(ids) != len(set(ids)) or set(ids) != {task["id"] for task in payload["tasks"]}:
            return False
        for item in body["tasks"]:
            UUID(item["work_item_id"])
    except (ValueError, TypeError, KeyError, AttributeError):
        return False
    return True


def sync(root: Path, *, profile: str, org_id: str, api_base: str) -> dict:
    base = auth.normalize_api_base(api_base)
    with open_store(root) as connection:
        _table(connection)
        pending = [dict(row) for row in connection.execute(
            "SELECT * FROM feature_publications WHERE profile=? AND org_id=? AND api_base=? AND state='pending' ORDER BY created_at,id",
            (profile, org_id, base))]
    report = {"delivered": 0, "superseded": 0, "conflicted": 0, "pending": len(pending), "findings": []}
    if not pending:
        return report
    try:
        status, capabilities = _request(profile, org_id, base, "GET", "capabilities")
    except CredentialStoreError:
        report["findings"].append("Selected credential is unavailable or does not match the queued destination")
        return report
    if (status != 200 or not isinstance(capabilities, dict) or capabilities.get("schema") != "dk.capabilities.v1"
            or capabilities.get("orgId") != org_id or not isinstance(capabilities.get("schemas"), list)
            or SCHEMA not in capabilities["schemas"] or not isinstance(capabilities.get("capabilities"), dict)
            or capabilities["capabilities"].get("taskPublication") is not True):
        report["findings"].append(f"Compatible {SCHEMA} taskPublication capability is unavailable (HTTP {status}); writes remain pending")
        return report
    for item in pending:
        try:
            payload = json.loads(item["payload"])
            invalid = validate_payload(payload) or content_hash([profile, org_id, base, payload]) != item["id"]
        except (ValueError, TypeError):
            invalid = True
        if invalid:
            with open_store(root) as connection:
                connection.execute("UPDATE feature_publications SET state='conflicted' WHERE id=?", (item["id"],))
            report["conflicted"] += 1
            report["pending"] -= 1
            continue
        try:
            status, body = _request(profile, org_id, base, "POST", "features/sync", body=payload, base_hash=item["base_hash"])
        except CredentialStoreError:
            break
        state, receipt = "pending", None
        if status in (200, 201) and valid_receipt(body, payload):
            state = "delivered" if body["active"] else "superseded"
            keys = ("schema", "feature_id", "content_hash", "source_revision", "tasks", "stored", "replayed", "active", "current_content_hash")
            saved_receipt = {key: body.get(key) for key in keys}
            saved_receipt["tasks"] = [{"id": task["id"], "work_item_id": task["work_item_id"]} for task in body["tasks"]]
            receipt = json.dumps(saved_receipt)
        elif status in (409, 412, 422):
            state = "conflicted"
        if state != "pending":
            with open_store(root) as connection:
                connection.execute("UPDATE feature_publications SET state=?,receipt=? WHERE id=? AND state='pending'", (state, receipt, item["id"]))
            report[state] += 1
            report["pending"] -= 1
    return report
