"""The Feature half of run synchronization: `dk.graph.v1` and `dk.stage-status.v1`/`.v2` (#400).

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

ONE NAME, ONE SHAPE. The exported `dk.graph.v1` describes the document dkify already
writes to `.dk/graph/graph.json` (`Graph.to_dict`), plus the optional computed fields the
wire adds (`form`, `waves`, `critical_path`, `summary`, from `to_dict(derived=True)`).
Above a size bound the wire carries `form: summary` instead, as the same schema's
documented alternative. Likewise `dk.stage-status.v1` is `StageStatus.to_dict`.

The schemas are written next to the builders so the two are one change; `tests/
test_feature_sync.py` validates real builder output against them and `python -m
dkify.schemas --check` holds the exported files to them.
"""

from __future__ import annotations

import hashlib
import re
import typing
from pathlib import Path

from dkify.graph.model import SCHEMA as GRAPH_SCHEMA, EdgeType, NodeType, Source
from dkify.pipeline import stage as _stage
from dkify.run_sync import HASH_PATTERN, content_hash

STAGE_STATUS_SCHEMA = _stage.SCHEMA
BASE_URI = "https://schemas.datakinetic.com/dkify"
DIALECT = "https://json-schema.org/draft/2020-12/schema"

#: Above either bound the graph goes on the wire in `form: summary` — counts and the
#: critical path, no node, edge or wave lists. Phase order is expressed as inferred
#: edges from every task in a phase to every task in the one before it, so edges grow
#: roughly quadratically with phase width and need their own bound.
MAX_NODES = 500
MAX_EDGES = 5000

_NUMBER_RE = re.compile(r"^(?P<n>\d+)(?:-|$)")
SLUG_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$"
_IDS = {"type": "array", "items": {"type": "string"}}


# ---------------------------------------------------------------- schemas

def _graph_forms() -> list[dict]:
    count = {"type": "integer", "minimum": 0}
    keys = ("tasks", "done", "pending", "deferred", "blocked", "edges", "files", "waves",
            "critical_path_length", "errors", "warnings")
    summary = {"type": "object", "additionalProperties": False, "required": list(keys),
               "properties": {k: dict(count) for k in keys}}
    task_attrs = {
        "type": "object",
        # Open on purpose: attrs is per node type (triage intents carry provenance,
        # batches an artifact). The keys a task node carries are typed here.
        "additionalProperties": True,
        "properties": {
            "feature": {"type": "string"}, "task_id": {"type": "string", "pattern": r"^T\d+$"},
            "done": {"type": "boolean"}, "parallel": {"type": "boolean"},
            "phase": {"type": "string"}, "intent": {"enum": ["change", "verify"]},
            "story": {"type": "string"},
            "model": {"type": "string", "description": "The row's `[model:alias]` lane."},
            "status": {"enum": ["deferred", "blocked"], "description": "Held rows only."},
        },
    }
    node = {
        "type": "object", "additionalProperties": False, "required": ["id", "type", "label"],
        "properties": {"id": {"type": "string", "minLength": 1},
                       "type": {"enum": list(typing.get_args(NodeType))},
                       "label": {"type": "string"}, "attrs": task_attrs},
    }
    edge = {
        "type": "object", "additionalProperties": False,
        "required": ["from", "to", "type", "source"],
        "properties": {"from": {"type": "string"}, "to": {"type": "string"},
                       "type": {"enum": list(typing.get_args(EdgeType)),
                                "description": "`depends-on`: `from` cannot start until `to` is done."},
                       "source": {"enum": list(typing.get_args(Source))},
                       "why": {"type": "string"}},
    }
    diagnostic = {
        "type": "object", "additionalProperties": False, "required": ["level", "code", "message"],
        "properties": {"level": {"enum": ["error", "warn", "info"]}, "code": {"type": "string"},
                       "message": {"type": "string"}, "nodes": _IDS},
    }
    common = {
        "schema": {"const": GRAPH_SCHEMA},
        "scope": {"type": "string"},
        "built_from": {"type": "object", "additionalProperties": {"type": "string"},
                       "description": "Input path -> digest; staleness is computed against these."},
        "critical_path": {**_IDS, "description": "The longest `depends-on` chain, dependent "
                                                 "first and its deepest prerequisite last."},
        "summary": summary,
    }
    full = {
        "type": "object", "additionalProperties": False,
        "required": ["schema", "scope", "built_from", "nodes", "edges", "diagnostics"],
        "properties": {
            **common,
            "form": {"const": "full", "description": "Optional; absent in .dk/graph/graph.json."},
            "nodes": {"type": "array", "items": node},
            "edges": {"type": "array", "items": edge},
            "diagnostics": {"type": "array", "items": diagnostic},
            "waves": {"type": "array", "items": _IDS,
                      "description": "Optional. Pending task ids in executable order; empty on a cycle."},
        },
    }
    small = {
        "type": "object", "additionalProperties": False,
        "required": ["schema", "form", "scope", "built_from", "critical_path", "summary",
                     "max_nodes", "max_edges"],
        "properties": {**common, "form": {"const": "summary"},
                       "max_nodes": {"type": "integer", "minimum": 1},
                       "max_edges": {"type": "integer", "minimum": 1}},
    }
    return [full, small]


def graph_schema() -> dict:
    return {
        "$schema": DIALECT, "$id": f"{BASE_URI}/{GRAPH_SCHEMA}.json",
        "title": "dkify dependency graph (.dk/graph/graph.json)",
        "description": (
            "The document dkify.graph writes to .dk/graph/graph.json. On the run-sync wire it "
            "is one feature's build with the optional computed fields (form, waves, "
            f"critical_path, summary); above {MAX_NODES} nodes or {MAX_EDGES} edges it is sent "
            "as `form: summary` instead — counts and critical path only."
        ),
        "oneOf": _graph_forms(),
    }


def stage_status_schema(version: int = 1) -> dict:
    """`dk.stage-status.v1`, or with `version=2` its strict superset `dk.stage-status.v2`
    (030 FR-025): each stage adds `closure`, `closure_reason` and `evidence`, and the
    document adds `default_branch`. v1 is built first and v2 only extends it, so a field
    cannot change meaning between the two."""
    if version not in (1, 2):
        raise ValueError(f"dk.stage-status v{version} is not defined")
    gate = {
        "type": "object", "additionalProperties": False,
        "required": ["type", "condition", "state"],
        "properties": {
            "type": {"enum": list(_stage.GATE_TYPES),
                     "description": "Entry gates are `prerequisite`; an exit gate takes the "
                                    "stage's **Exit gate type**, else `unspecified`."},
            "condition": {"type": "string"},
            "state": {"enum": list(_stage.GATE_STATES),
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
            "state": {"enum": [*_stage.STAGE_STATES.values(), "unknown"],
                      "description": "✅ closed · ⏳ open (in progress or next up) · ⏸ deferred "
                                     "· ⛔ blocked · no mark: unknown."},
            "task_ids": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "deferred_task_ids": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "entry_gates": {"type": "array", "items": gate},
            "exit_gates": {"type": "array", "items": gate},
        },
    }
    v1 = {
        "$schema": DIALECT, "$id": f"{BASE_URI}/{STAGE_STATUS_SCHEMA}.json",
        "title": "dkify stage status (stage-status.md)",
        "description": "The /dk-stage checkpoint for one feature: "
                       "dkify.pipeline.stage.read_stage_status(...).to_dict(feature).",
        "type": "object", "additionalProperties": False,
        "required": ["schema", "feature", "pipeline_state", "pointer", "next_action",
                     "updated_at", "stages"],
        "properties": {
            "schema": {"const": STAGE_STATUS_SCHEMA},
            "feature": {"type": "string", "pattern": SLUG_PATTERN},
            "pipeline_state": {"enum": [*_stage.PIPELINE_STATES, "unknown"]},
            "pointer": {"type": ["integer", "null"], "minimum": 0,
                        "description": "The current stage's id, or null when unstated."},
            "next_action": {"type": "string"},
            "updated_at": {"type": ["string", "null"], "format": "date-time",
                           "description": "**Last updated by** timestamp, else the title's "
                                          "`as of` date at 00:00Z; a zoneless time is UTC."},
            "stages": {"type": "array", "items": stage},
        },
    }
    return v1 if version == 1 else _stage_status_v2(v1, stage)


def _stage_status_v2(v1: dict, stage: dict) -> dict:
    from dkify.stage_evidence import CLOSURES, REASON_MAX

    evidence = {
        "type": "object", "additionalProperties": False,
        "required": ["sha", "ci_url", "ci_conclusion", "recorded_at", "source"],
        "description": "The stage's `**Closed by**:` line, parsed. Never synthesized.",
        "properties": {
            "sha": {"type": "string", "pattern": "^[0-9a-f]{40}$"},
            "ci_url": {"type": "string", "pattern": "^https://"},
            "ci_conclusion": {"type": "string", "pattern": "^[a-z_]+$",
                              "description": "GitHub's run conclusion, passed through: success, "
                                             "failure, cancelled, timed_out, skipped, neutral, "
                                             "action_required, stale."},
            "recorded_at": {"type": "string", "format": "date-time"},
            "source": {"enum": list(_stage.EVIDENCE_SOURCES)},
        },
    }
    stage_v2 = {
        **stage,
        "required": [*stage["required"], "closure", "closure_reason", "evidence"],
        "properties": {
            **stage["properties"],
            "closure": {"enum": list(CLOSURES),
                        "description": "Derived from the ✅ claim and its evidence; `state` still "
                                       "follows the mark alone."},
            "closure_reason": {"type": ["string", "null"], "maxLength": REASON_MAX,
                               "description": "Why the stage is not verified; null when it is, "
                                              "or when it is open without evidence."},
            "evidence": {"anyOf": [{"type": "null"}, evidence]},
        },
    }
    return {
        **v1,
        "$id": f"{BASE_URI}/{_stage.SCHEMA_V2}.json",
        "title": "dkify stage status with closure (stage-status.md + git)",
        "description": "dk.stage-status.v1 plus each stage's closure judged from its evidence: "
                       "dkify.pipeline.stage.read_stage_status(...).to_dict_v2(feature).",
        "required": [*v1["required"], "default_branch"],
        "properties": {
            **v1["properties"],
            "schema": {"const": _stage.SCHEMA_V2},
            "default_branch": {"type": ["string", "null"],
                               "description": "The ref ancestry was judged against: --branch, "
                                              "else stage_evidence.branch, else origin/HEAD, "
                                              "else main; null without git."},
            "stages": {"type": "array", "items": stage_v2},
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


def feature_graph(root: Path, slug: str, *, max_nodes: int = MAX_NODES,
                  max_edges: int = MAX_EDGES) -> dict:
    """`dk.graph.v1` for one feature: exactly what `dkify graph build --feature <slug>`
    writes to `.dk/graph/graph.json`, plus the derived fields — or the summary form."""
    from dkify.graph.build import build_graph

    graph = build_graph(Path(root), feature=slug)
    if len(graph.nodes) > max_nodes or len(graph.edges) > max_edges:
        return graph.summary_dict(max_nodes=max_nodes, max_edges=max_edges)
    return graph.to_dict(derived=True)


def feature_section(root: Path, slug: str | None) -> dict | None:
    """The `feature` section of a `dk.run.sync.v2` envelope, or None when `slug` does not
    name a spec directory in this checkout. Never guessed: the run's own `feature`."""
    if not slug or not re.fullmatch(SLUG_PATTERN, slug):
        return None
    feature_dir = Path(root) / ".dk" / "specs" / slug
    if not feature_dir.is_dir():
        return None
    status = _stage.read_stage_status(feature_dir)
    tasks = feature_dir / "tasks.md"
    number = _NUMBER_RE.match(slug)
    section = {
        "slug": slug,
        "number": int(number.group("n")) if number else None,
        "hashes": {name: _raw_hash(feature_dir / f"{name}.md") for name in ("spec", "plan", "tasks")},
        "graph": feature_graph(root, slug) if tasks.is_file() else None,
        "stage_status": status.to_dict(slug) if status.exists else None,
    }
    return {**section, "content_hash": content_hash(section)}
