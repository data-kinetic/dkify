"""Importable intent graphs, with provenance and no executable task conversion. [TESTE]

Issue identity is repository + issue number across imports. Batches only order
refinement; they never appear in Graph.waves(), which schedules canonical tasks.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import yaml

from dkify.graph.model import Diagnostic, Edge, Graph, Node

SCHEMA = "dk.triage.v1"
KINDS = ("issue", "brief", "transcript", "request", "bug")


class TriageError(RuntimeError):
    pass


def _keys(value: object, allowed: set[str], required: set[str], context: str) -> dict:
    if not isinstance(value, dict) or set(value) - allowed or required - set(value):
        raise TriageError(f"{context}: missing or unsupported fields")
    return value


def _strings(value: object, context: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(v, str) or not v for v in value
    ):
        raise TriageError(f"{context}: expected a list of nonempty identifiers")
    if len(value) != len(set(value)):
        raise TriageError(f"{context}: duplicate identifiers")
    return value


def parse_triage(text: str) -> dict:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise TriageError("Invalid triage YAML") from exc
    _keys(
        data,
        {"schema", "id", "source_revision", "verified_by", "intents", "batches"},
        {"schema", "id", "source_revision", "verified_by", "intents"},
        "triage",
    )
    if data["schema"] != SCHEMA or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", str(data["id"])
    ):
        raise TriageError("Expected dk.triage.v1 and a safe artifact id")
    for key in ("source_revision", "verified_by"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise TriageError(f"triage.{key} must record the source provenance")
    if not isinstance(data["intents"], list) or not data["intents"]:
        raise TriageError("triage.intents must be a nonempty list")
    aliases = set()
    identities = set()
    for item in data["intents"]:
        _keys(
            item,
            {
                "id",
                "kind",
                "title",
                "source",
                "body",
                "repository",
                "number",
                "needs",
                "severity",
            },
            {"id", "kind", "title", "source"},
            "intent",
        )
        for key in ("id", "title", "source"):
            if not isinstance(item[key], str) or not item[key].strip():
                raise TriageError(f"intent.{key} must be nonempty text")
        if item["kind"] not in KINDS:
            raise TriageError("Intent kind cannot be task; refinement is required")
        if item["kind"] == "issue" and (
            not re.fullmatch(r"[^/\s]+/[^/\s]+", str(item.get("repository", "")))
            or type(item.get("number")) is not int
            or item["number"] <= 0
        ):
            raise TriageError(
                "Issues require repository owner/name and a positive number"
            )
        if "body" in item and not isinstance(item["body"], str):
            raise TriageError("Intent body must be text")
        _strings(item.get("needs", []), "intent.needs")
        if "severity" in item:
            _keys(
                item["severity"],
                {"level", "source_revision", "verified_by", "evidence"},
                {"level", "source_revision", "verified_by", "evidence"},
                "severity",
            )
            if any(
                not isinstance(v, str) or not v.strip()
                for v in item["severity"].values()
            ):
                raise TriageError(
                    "Severity requires verified source revision and evidence"
                )
        identity = intent_id(item)
        if item["id"] in aliases or identity in identities:
            raise TriageError("Duplicate intent in one artifact")
        aliases.add(item["id"])
        identities.add(identity)
    batches = data.get("batches", [])
    if not isinstance(batches, list):
        raise TriageError("batches must be a list")
    batch_ids = set()
    members = set()
    for batch in batches:
        _keys(batch, {"id", "title", "intents", "needs"}, {"id", "intents"}, "batch")
        if (
            not isinstance(batch["id"], str)
            or not batch["id"]
            or batch["id"] in batch_ids
        ):
            raise TriageError("Batch ids must be nonempty and unique")
        refs = _strings(batch["intents"], "batch.intents")
        if not refs or set(refs) - aliases or set(refs) & members:
            raise TriageError(
                "Each batch needs known intents; an intent may belong to only one batch"
            )
        members.update(refs)
        batch_ids.add(batch["id"])
        _strings(batch.get("needs", []), "batch.needs")
    for item in data["intents"]:
        if set(item.get("needs", [])) - aliases:
            raise TriageError("Intent dependency points to an unknown intent")
    for batch in batches:
        if set(batch.get("needs", [])) - batch_ids:
            raise TriageError("Batch dependency points to an unknown batch")
    if batches and members != aliases:
        raise TriageError("Batches must cover every intent exactly once")
    return data


def intent_id(item: dict) -> str:
    if item["kind"] == "issue":
        return f"issue:{item['repository'].lower()}#{item['number']}"
    digest = hashlib.sha256(item["source"].encode()).hexdigest()[:20]
    return f"intent:{item['kind']}:{digest}"


def add_triage(graph: Graph, data: dict, source_path: str) -> None:
    alias = {item["id"]: intent_id(item) for item in data["intents"]}
    edges = {edge.key() for edge in graph.edges}

    def edge(frm: str, to: str, kind: str) -> None:
        value = Edge(frm, to, kind, "declared")
        if value.key() not in edges:
            edges.add(value.key())
            graph.edges.append(value)

    for item in data["intents"]:
        identity = alias[item["id"]]
        provenance = {
            "artifact": source_path,
            "source": item["source"],
            "source_revision": data["source_revision"],
            "verified_by": data["verified_by"],
        }
        content = {k: v for k, v in item.items() if k not in ("id", "needs")}
        digest = hashlib.sha256(
            json.dumps(content, sort_keys=True).encode()
        ).hexdigest()
        existing = graph.node(identity)
        if existing:
            if existing.attrs.get("content_digest") != digest:
                graph.diagnostics.append(
                    Diagnostic(
                        "error",
                        "TRIAGE-CONFLICT",
                        f"{identity} has conflicting imported content; reconcile the sources",
                        [identity],
                    )
                )
            if provenance not in existing.attrs["provenance"]:
                existing.attrs["provenance"].append(provenance)
        else:
            graph.nodes.append(
                Node(
                    identity,
                    "issue" if item["kind"] == "issue" else "intent",
                    item["title"],
                    {
                        "kind": item["kind"],
                        "body": item.get("body", ""),
                        "source": item["source"],
                        "content_digest": digest,
                        "executable": False,
                        "provenance": [provenance],
                        **(
                            {"severity": item["severity"]} if "severity" in item else {}
                        ),
                    },
                )
            )
        for dependency in item.get("needs", []):
            edge(identity, alias[dependency], "depends-on")
    memberships = {}
    batches = {
        batch["id"]: f"batch:{data['id']}/{batch['id']}"
        for batch in data.get("batches", [])
    }
    for batch in data.get("batches", []):
        identity = batches[batch["id"]]
        if not graph.node(identity):
            graph.nodes.append(
                Node(
                    identity,
                    "batch",
                    batch.get("title", batch["id"]),
                    {"executable": False, "artifact": source_path},
                )
            )
        for member in batch["intents"]:
            memberships[alias[member]] = identity
            edge(alias[member], identity, "belongs-to")
        for dependency in batch.get("needs", []):
            edge(identity, batches[dependency], "depends-on")
    # Issue-level blockers order their containing batches as well.
    for item in data["intents"]:
        for dependency in item.get("needs", []):
            frm, to = (
                memberships.get(alias[item["id"]]),
                memberships.get(alias[dependency]),
            )
            if frm and to and frm != to:
                edge(frm, to, "depends-on")


def triage_waves(graph: Graph) -> list[list[str]]:
    if any(
        d.level == "error" and d.code.startswith("TRIAGE") for d in graph.diagnostics
    ):
        raise TriageError(
            "Triage has invalid or conflicting inputs; inspect graph diagnostics"
        )
    nodes = graph.of_type("batch") or [
        n for n in graph.nodes if n.type in ("issue", "intent")
    ]
    pending = {n.id for n in nodes}
    complete = set()
    waves = []
    while pending:
        ready = sorted(n for n in pending if graph.dependencies(n) <= complete)
        if not ready:
            raise TriageError("Triage has a cycle or an unresolved dependency")
        waves.append(ready)
        pending -= set(ready)
        complete.update(ready)
    return waves


def import_triage(root: Path, path: Path) -> Path:
    data = parse_triage(path.read_text())
    target = Path(root) / ".dk/triage" / (data["id"] + ".yaml")
    rendered = yaml.safe_dump(data, sort_keys=False)
    if target.exists():
        if parse_triage(target.read_text()) != data:
            raise TriageError(
                "This triage id already exists with different content; reconcile it explicitly"
            )
        return target
    graph = Graph()
    add_triage(graph, data, target.relative_to(root).as_posix())
    triage_waves(graph)  # refuse cycles before importing
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered)
    return target


# Exported wire shape; semantic reference/cycle validation remains in parse_triage.
_TEXT = {"type": "string", "minLength": 1}
_REFS = {"type": "array", "items": _TEXT, "uniqueItems": True}
JSON_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://schemas.datakinetic.com/dkify/dk.triage.v1.json",
    "title": "dkify triage intent artifact",
    "type": "object",
    "additionalProperties": False,
    "required": ["schema", "id", "source_revision", "verified_by", "intents"],
    "properties": {
        "schema": {"const": SCHEMA},
        "id": {"type": "string", "pattern": "^[a-zA-Z0-9][a-zA-Z0-9_.-]*$"},
        "source_revision": _TEXT,
        "verified_by": _TEXT,
        "intents": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "kind", "title", "source"],
                "properties": {
                    "id": _TEXT,
                    "kind": {"enum": list(KINDS)},
                    "title": _TEXT,
                    "source": _TEXT,
                    "body": {"type": "string"},
                    "needs": _REFS,
                    "repository": {"type": "string", "pattern": "^[^/\\s]+/[^/\\s]+$"},
                    "number": {"type": "integer", "minimum": 1},
                    "severity": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": [
                            "level",
                            "source_revision",
                            "verified_by",
                            "evidence",
                        ],
                        "properties": {
                            k: _TEXT
                            for k in (
                                "level",
                                "source_revision",
                                "verified_by",
                                "evidence",
                            )
                        },
                    },
                },
                "allOf": [
                    {
                        "if": {"properties": {"kind": {"const": "issue"}}},
                        "then": {"required": ["repository", "number"]},
                    }
                ],
            },
        },
        "batches": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "intents"],
                "properties": {
                    "id": _TEXT,
                    "title": {"type": "string"},
                    "intents": {**_REFS, "minItems": 1},
                    "needs": _REFS,
                },
            },
        },
    },
}
