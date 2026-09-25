"""The Feature half of run synchronization: `dk.graph.v1` and `dk.stage-status.v1` (#400).

WHY THIS EXISTS

`dk.run.sync.v2` let a receiver upsert the Workspace a run came from, but not the Feature
it advanced: nothing on the wire carried the feature's dependency graph or its stage
checkpoint, and no exported schema described either. DK-OS (T078, `POST /v1/run-sync`)
had to defer its Feature upsert until both existed.

Everything here is DERIVED. The graph is rebuilt from the feature's own `tasks.md` with
`dkify.graph.build_graph` (the committed `.dk/graph/graph.json` may be stale, and a
stale graph on the wire would be a claim nobody checked), and the stage document comes
from `dkify.pipeline.stage.read_stage_status`. Nothing is hand-written, so nothing can
disagree with the files it describes.

TWO NAMES FOR TWO SHAPES. `.dk/graph/graph.json` also stamps `schema: dk.graph.v1`: it
is the project-wide build cache (typed nodes with free-form attrs, every edge kind). The
EXPORTED `dk.graph.v1` is the per-feature projection below — tasks, their `needs`
edges, waves and critical path — and `form` is required on it precisely so the two can
never be confused: the cache has no `form` key and fails this schema.

The schemas are written next to the builders so the two are one change; `tests/
test_feature_sync.py` validates real builder output against them and `python -m
dkify.schemas --check` holds the exported files to them.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path

from dkify.run_sync import HASH_PATTERN, content_hash

GRAPH_SCHEMA = "dk.graph.v1"
STAGE_STATUS_SCHEMA = "dk.stage-status.v1"
BASE_URI = "https://schemas.datakinetic.com/dkify"
DIALECT = "https://json-schema.org/draft/2020-12/schema"

#: Above either bound the graph goes on the wire in `form: summary` — counts and the
#: critical path, no node, edge or wave lists. Phase order is expressed as inferred
#: edges from every task in a phase to every task in the one before it, so edges grow
#: roughly quadratically with phase width and need their own bound.
MAX_NODES = 500
MAX_EDGES = 5000

TASK_ID = {"type": "string", "pattern": r"^T\d+$"}
TASK_IDS = {"type": "array", "items": TASK_ID}
_KIND_RE = re.compile(r"\[kind:(?P<kind>[^\]\n]+)\]")
_BACKTICK_RE = re.compile(r"`[^`\n]*`")
_NUMBER_RE = re.compile(r"^(?P<n>\d+)(?:-|$)")
_STATES = {"✅": "closed", "⏳": "open", "⏸": "deferred", "⛔": "blocked"}
_PIPELINE = ("init", "in-progress", "closing", "done")
_EXIT_TYPES = ("runtime-green", "code-only-safe")
SLUG_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$"


# ---------------------------------------------------------------- schemas

def _summary_schema() -> dict:
    count = {"type": "integer", "minimum": 0}
    keys = ("tasks", "done", "pending", "deferred", "blocked", "edges", "files", "waves",
            "critical_path_length", "errors", "warnings")
    return {"type": "object", "additionalProperties": False, "required": list(keys),
            "properties": {k: dict(count) for k in keys}}


def _graph_forms() -> list[dict]:
    node = {
        "type": "object", "additionalProperties": False,
        "required": ["id", "title", "kind", "lane", "status", "intent", "parallel", "files",
                     "phase", "stage"],
        "properties": {
            "id": TASK_ID,
            "title": {"type": "string", "maxLength": 200},
            "kind": {"type": ["string", "null"],
                     "description": "The row's `[kind:]` marker, or null when it has none."},
            "lane": {"type": ["string", "null"],
                     "description": "The row's `[model:alias]` lane marker, or null."},
            "status": {"enum": ["done", "pending", "deferred", "blocked"]},
            "intent": {"enum": ["change", "verify"]},
            "parallel": {"type": "boolean", "description": "The row carries `[P]`."},
            "files": {"type": "array", "items": {"type": "string"},
                      "description": "Declared output paths (the row's declaration clause)."},
            "phase": {"type": ["string", "null"]},
            "stage": {"type": ["integer", "null"], "minimum": 0,
                      "description": "The stage-status.md stage that lists this task, if any."},
        },
    }
    edge = {
        "type": "object", "additionalProperties": False,
        "required": ["from", "to", "type", "source"],
        "properties": {
            "from": TASK_ID, "to": TASK_ID,
            "type": {"const": "needs", "description": "`from` cannot start until `to` is done."},
            "source": {"enum": ["declared", "inferred"],
                       "description": "`declared` is a `[needs:]` marker; `inferred` is phase order."},
        },
    }
    common = {
        "schema": {"const": GRAPH_SCHEMA},
        "feature": {"type": "string", "pattern": SLUG_PATTERN},
        "critical_path": {**TASK_IDS, "description": "The longest `needs` chain, in work order (prerequisite first)."},
        "summary": _summary_schema(),
    }
    full = {
        "type": "object", "additionalProperties": False,
        "required": ["schema", "form", "feature", "nodes", "edges", "waves", "critical_path",
                     "summary"],
        "properties": {
            **common,
            "form": {"const": "full"},
            "nodes": {"type": "array", "items": node},
            "edges": {"type": "array", "items": edge},
            "waves": {"type": "array", "items": TASK_IDS,
                      "description": "Pending tasks in executable order; empty on a cycle."},
        },
    }
    summary = {
        "type": "object", "additionalProperties": False,
        "required": ["schema", "form", "feature", "critical_path", "summary", "max_nodes",
                     "max_edges"],
        "properties": {
            **common,
            "form": {"const": "summary"},
            "max_nodes": {"type": "integer", "minimum": 1},
            "max_edges": {"type": "integer", "minimum": 1},
        },
    }
    return [full, summary]


def graph_schema() -> dict:
    return {
        "$schema": DIALECT, "$id": f"{BASE_URI}/{GRAPH_SCHEMA}.json",
        "title": "dkify feature dependency graph",
        "description": (
            "One feature's task graph, derived from its tasks.md by dkify.graph. `form: full` "
            f"carries every node, `needs` edge and wave; above {MAX_NODES} nodes or "
            f"{MAX_EDGES} edges it is sent as `form: summary` (counts and critical path "
            "only). Not the shape of .dk/graph/graph.json, which is dkify's internal cache."
        ),
        "oneOf": _graph_forms(),
    }


def stage_status_schema() -> dict:
    gate = {
        "type": "object", "additionalProperties": False,
        "required": ["type", "condition", "state"],
        "properties": {
            "type": {"enum": ["prerequisite", *_EXIT_TYPES, "unspecified"],
                     "description": "Entry gates are `prerequisite`; an exit gate takes the "
                                    "stage's **Exit gate type**, else `unspecified`."},
            "condition": {"type": "string"},
            "state": {"enum": ["met", "pending", "unknown"],
                      "description": "Derived: a closed stage met both gates; a stage at or "
                                     "before the pointer met its entry gate."},
        },
    }
    stage = {
        "type": "object", "additionalProperties": False,
        "required": ["id", "title", "state", "task_ids", "deferred_task_ids", "entry_gates",
                     "exit_gates"],
        "properties": {
            "id": {"type": "integer", "minimum": 0,
                   "description": "The stage number. Stage numbers never change."},
            "title": {"type": "string"},
            "state": {"enum": ["closed", "open", "deferred", "blocked", "unknown"],
                      "description": "✅ closed · ⏳ open (in progress or next up) · ⏸ deferred "
                                     "· ⛔ blocked · no mark: unknown."},
            "task_ids": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "deferred_task_ids": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "entry_gates": {"type": "array", "items": gate},
            "exit_gates": {"type": "array", "items": gate},
        },
    }
    return {
        "$schema": DIALECT, "$id": f"{BASE_URI}/{STAGE_STATUS_SCHEMA}.json",
        "title": "dkify stage status (stage-status.md)",
        "description": "The /dk-stage checkpoint for one feature, parsed by "
                       "dkify.pipeline.stage.read_stage_status.",
        "type": "object", "additionalProperties": False,
        "required": ["schema", "feature", "pipeline_state", "pointer", "next_action",
                     "updated_at", "stages"],
        "properties": {
            "schema": {"const": STAGE_STATUS_SCHEMA},
            "feature": {"type": "string", "pattern": SLUG_PATTERN},
            "pipeline_state": {"enum": [*_PIPELINE, "unknown"]},
            "pointer": {"type": ["integer", "null"], "minimum": 0,
                        "description": "The current stage's id, or null when unstated."},
            "next_action": {"type": "string"},
            "updated_at": {"type": ["string", "null"], "format": "date-time",
                           "description": "**Last updated by** timestamp, else the title's "
                                          "`as of` date at 00:00Z; a zoneless time is UTC."},
            "stages": {"type": "array", "items": stage},
        },
    }


def _embedded(schema: dict) -> dict:
    """A document schema inlined into another: no `$schema`/`$id`, so it resolves in place."""
    return {k: v for k, v in schema.items() if k not in ("$schema", "$id")}


def feature_section_schema() -> dict:
    nullable_hash = {"type": ["string", "null"], "pattern": HASH_PATTERN}
    return {
        "type": "object", "additionalProperties": False,
        "description": (
            "Optional (#400). The feature the run advanced, derived at enqueue time. Outside "
            "`run`, so `content_hash` and `mutation_id` do not cover it; `feature.content_hash` "
            "is the RFC 8785 digest of this object without that key. Sent only to a "
            "destination advertising `runSyncFeature`."
        ),
        "required": ["slug", "number", "content_hash", "hashes", "graph", "stage_status"],
        "properties": {
            "slug": {"type": "string", "pattern": SLUG_PATTERN},
            "number": {"type": ["integer", "null"], "minimum": 0},
            "content_hash": {"type": "string", "pattern": HASH_PATTERN},
            "hashes": {
                "type": "object", "additionalProperties": False,
                "required": ["spec", "plan", "tasks"],
                "description": "sha256 of each file's raw bytes; null when the file is absent.",
                "properties": {k: dict(nullable_hash) for k in ("spec", "plan", "tasks")},
            },
            "graph": {"anyOf": [{"type": "null"}, _embedded(graph_schema())],
                      "description": "dk.graph.v1, or null before tasks.md exists."},
            "stage_status": {"anyOf": [{"type": "null"}, _embedded(stage_status_schema())],
                             "description": "dk.stage-status.v1, or null without stage-status.md."},
        },
    }


# ---------------------------------------------------------------- builders

def _raw_hash(path: Path) -> str | None:
    try:
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _task_id(node_id: str) -> str:
    return node_id.rsplit("/", 1)[-1]


def feature_graph(root: Path, slug: str, *, stages: dict[str, int] | None = None,
                  max_nodes: int = MAX_NODES, max_edges: int = MAX_EDGES) -> dict:
    """`dk.graph.v1` for one feature, rebuilt from its tasks.md."""
    from dkify.graph.build import build_graph, declared_paths
    from dkify.graph.fingerprint import parse_rows

    stages = stages or {}
    graph = build_graph(Path(root), feature=slug)
    prefix = f"task:{slug}/"
    tasks = [n for n in graph.nodes if n.type == "task" and n.id.startswith(prefix)]
    ids = {n.id for n in tasks}
    rows = {}
    for row in parse_rows((Path(root) / ".dk/specs" / slug / "tasks.md").read_text()):
        rows.setdefault(row.task_id, row.line)

    nodes = []
    for n in sorted(tasks, key=lambda n: (int(n.attrs["task_id"][1:]), n.id)):
        tid, line = n.attrs["task_id"], rows.get(n.attrs["task_id"], "")
        kind = _KIND_RE.search(_BACKTICK_RE.sub("", line))
        status = "done" if n.attrs.get("done") else n.attrs.get("status") or "pending"
        nodes.append({
            "id": tid, "title": n.label, "kind": kind.group("kind").strip() if kind else None,
            "lane": n.attrs.get("model"), "status": status,
            "intent": n.attrs.get("intent", "change"), "parallel": bool(n.attrs.get("parallel")),
            "files": declared_paths(line), "phase": n.attrs.get("phase") or None,
            "stage": stages.get(tid),
        })
    edges = [{"from": _task_id(e.frm), "to": _task_id(e.to), "type": "needs", "source": e.source}
             for e in sorted(graph.edges, key=lambda e: (e.frm, e.to))
             if e.type == "depends-on" and e.frm in ids and e.to.startswith(prefix)]
    waves = [[_task_id(t) for t in wave] for wave in graph.waves(feature=slug)]
    critical = [_task_id(t) for t in graph.critical_path() if t in ids]
    critical.reverse()  # longest() lists the dependent first; the wire lists work order
    levels = [d.level for d in graph.diagnostics]
    summary = {
        "tasks": len(nodes),
        "done": sum(n["status"] == "done" for n in nodes),
        "pending": sum(n["status"] == "pending" for n in nodes),
        "deferred": sum(n["status"] == "deferred" for n in nodes),
        "blocked": sum(n["status"] == "blocked" for n in nodes),
        "edges": len(edges),
        "files": len({f for n in nodes for f in n["files"]}),
        "waves": len(waves),
        "critical_path_length": len(critical),
        "errors": levels.count("error"),
        "warnings": levels.count("warn"),
    }
    doc = {"schema": GRAPH_SCHEMA, "feature": slug}
    if len(nodes) > max_nodes or len(edges) > max_edges:
        return {**doc, "form": "summary", "critical_path": critical, "summary": summary,
                "max_nodes": max_nodes, "max_edges": max_edges}
    return {**doc, "form": "full", "nodes": nodes, "edges": edges, "waves": waves,
            "critical_path": critical, "summary": summary}


def _updated_at(text: str) -> str | None:
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return f"{text}T00:00:00Z"
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.isoformat().replace("+00:00", "Z")


def stage_status_document(slug: str, status) -> dict:
    """`dk.stage-status.v1` from a parsed `StageStatus` (`read_stage_status`)."""
    pointer = status.current_stage
    stages = []
    for s in status.stages:
        closed = s.closed
        entered = closed or (pointer is not None and s.number <= pointer)
        entry_state = "met" if entered else ("pending" if pointer is not None else "unknown")
        exit_state = "met" if closed else "pending"
        exit_type = s.exit_gate_type.strip().strip("`")
        stages.append({
            "id": s.number, "title": s.title, "state": _STATES.get(s.mark, "unknown"),
            "task_ids": status.tasks_for(s.number), "deferred_task_ids": s.deferred(),
            "entry_gates": ([{"type": "prerequisite", "condition": s.entry_gate,
                              "state": entry_state}] if s.entry_gate else []),
            "exit_gates": ([{"type": exit_type if exit_type in _EXIT_TYPES else "unspecified",
                             "condition": s.exit_gate, "state": exit_state}]
                           if s.exit_gate or exit_type else []),
        })
    return {
        "schema": STAGE_STATUS_SCHEMA, "feature": slug,
        "pipeline_state": status.pipeline_state if status.pipeline_state in _PIPELINE else "unknown",
        "pointer": pointer, "next_action": status.next_action,
        "updated_at": _updated_at(status.updated), "stages": stages,
    }


def feature_section(root: Path, slug: str | None) -> dict | None:
    """The `feature` section of a `dk.run.sync.v2` envelope, or None when `slug` does not
    name a spec directory in this checkout. Never guessed: the run's own `feature`."""
    from dkify.pipeline.stage import read_stage_status

    if not slug or not re.fullmatch(SLUG_PATTERN, slug):
        return None
    feature_dir = Path(root) / ".dk" / "specs" / slug
    if not feature_dir.is_dir():
        return None
    status = read_stage_status(feature_dir)
    stage_doc = stage_status_document(slug, status) if status.exists else None
    membership: dict[str, int] = {}
    for stage in (stage_doc or {}).get("stages", []):
        for tid in stage["task_ids"]:
            membership.setdefault(tid, stage["id"])
    tasks = feature_dir / "tasks.md"
    number = _NUMBER_RE.match(slug)
    section = {
        "slug": slug,
        "number": int(number.group("n")) if number else None,
        "hashes": {name: _raw_hash(feature_dir / f"{name}.md") for name in ("spec", "plan", "tasks")},
        "graph": feature_graph(root, slug, stages=membership) if tasks.is_file() else None,
        "stage_status": stage_doc,
    }
    return {**section, "content_hash": content_hash(section)}
