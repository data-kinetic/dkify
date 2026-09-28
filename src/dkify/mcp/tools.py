"""What the MCP server exposes, as plain functions over a project root.

Separated from the transport so every tool is testable without a JSON-RPC handshake, and
so the same answers can be reached from Python without a subprocess.

WHY THESE SIX. Each one replaces a place where the harness asks a model to run a shell
script and then to parse its output correctly — a step that is skipped, or mis-parsed,
often enough to be a real failure mode. `dk_feature_context` is the sharpest example: the
model is currently told to run `check-prerequisites.sh`, which falls back to

    ls -td .dk/specs/*/ | head -1

when it cannot read a feature from the branch name. That silently targets whichever
directory was touched most recently, so working off a feature branch quietly plans against
the wrong feature. The tool below returns which rule matched, so "guessed" is a value the
caller can see rather than an assumption it cannot.

The bash scripts stay. An agent with no MCP surface still needs them, and a tool the model
declines to call must degrade to the thing it declines to call.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

SPECS_REL = ".dk/specs"


def _git(project_root: Path, *args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(project_root), *args],
            capture_output=True, text=True, check=False, timeout=10,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def feature_context(project_root: Path, feature: str | None = None) -> dict[str, Any]:
    """Which feature this project is working on, and HOW that was decided.

    `source` is the whole point. `branch` means the answer came from the branch name and
    is trustworthy; `latest` means nothing said which feature this is and the newest
    directory was taken, which is a guess and reads like an answer everywhere else.
    """
    specs = Path(project_root) / SPECS_REL
    available = sorted(p.name for p in specs.iterdir() if p.is_dir()) if specs.is_dir() else []
    branch = _git(project_root, "branch", "--show-current")

    resolved, source = None, "none"
    if feature:
        resolved, source = (feature, "requested") if feature in available else (None, "unknown")
    elif branch.startswith("feature/") and branch[len("feature/"):] in available:
        resolved, source = branch[len("feature/"):], "branch"
    elif len(available) == 1:
        # Not a guess: there is only one answer it could be.
        resolved, source = available[0], "only"
    elif available:
        resolved, source = available[-1], "latest"

    out: dict[str, Any] = {
        "branch": branch or None,
        "feature": resolved,
        "source": source,
        "available": available,
    }
    if source == "latest":
        out["warning"] = (
            "no feature branch and more than one spec directory — this is the "
            "highest-numbered one, not necessarily the one you mean. Pass `feature` "
            "explicitly, or switch to feature/<name>."
        )
    if source == "unknown":
        out["warning"] = f"no spec directory named {feature!r}"
    if resolved:
        d = specs / resolved
        out["feature_dir"] = str(d)
        out["documents"] = {
            name: (d / name).is_file()
            for name in ("spec.md", "plan.md", "tasks.md", "research.md", "data-model.md")
        }
        out["has_stage_status"] = (d / "stage-status.md").is_file()
    return out


def _resolve(project_root: Path, feature: str | None) -> tuple[str | None, dict[str, Any]]:
    ctx = feature_context(project_root, feature)
    return ctx.get("feature"), ctx


def stage_status(project_root: Path, feature: str | None = None) -> dict[str, Any]:
    """`stage-status.md`, parsed.

    `read-stage-status.sh` was written to give a model JSON instead of markdown and no
    command ever called it, so every consumer went back to reading the table by eye.
    """
    from dkify.pipeline.stage import read_stage_status

    name, ctx = _resolve(project_root, feature)
    if not name:
        return {"feature": None, "exists": False, "context": ctx}

    status = read_stage_status(Path(project_root) / SPECS_REL / name)
    return {
        "feature": name,
        "exists": status.exists,
        "pipeline_state": status.pipeline_state,
        "current_stage": status.current_stage,
        "next_action": status.next_action,
        "stages": [
            {
                "number": s.number,
                "title": s.title,
                "mark": s.mark,
                "closed": s.closed,
                "task_range": s.task_range,
                "deferred": s.deferred(),
                "tasks": status.tasks_for(s.number),
            }
            for s in status.stages
        ],
    }


def tasks(project_root: Path, feature: str | None = None,
          pending_only: bool = False) -> dict[str, Any]:
    """The task list as data: id, status, story, dependencies, files."""
    from dkify.graph.build import parse_tasks
    from dkify.graph.fingerprint import HELD

    name, ctx = _resolve(project_root, feature)
    if not name:
        return {"feature": None, "tasks": [], "context": ctx}

    path = Path(project_root) / SPECS_REL / name / "tasks.md"
    if not path.is_file():
        return {"feature": name, "tasks": [], "warning": "no tasks.md — run /dk-tasks"}

    text = path.read_text()
    nodes, edges, diags = parse_tasks(text, feature=name)
    by_id: dict[str, dict[str, Any]] = {}
    for node in nodes:
        if node.type != "task":
            continue
        status = node.attrs.get("status")
        by_id[node.id] = {
            "id": node.id.split("/")[-1],
            "label": node.label,
            "done": bool(node.attrs.get("done")),
            "story": node.attrs.get("story"),
            "phase": node.attrs.get("phase"),
            "model": node.attrs.get("model"),
            "parallel": bool(node.attrs.get("parallel")),
            # A deferred/blocked row is visible as such (DK-OS item 18/A), so an MCP agent
            # can tell it apart from open work rather than dispatching it or re-deriving
            # `status in HELD` from the row text itself.
            "status": status,
            "held": status in HELD,
            "needs": [],
            "writes": [],
        }
    for edge in edges:
        row = by_id.get(edge.frm)
        if row is None:
            continue
        if edge.type == "depends-on":
            row["needs"].append(edge.to.split("/")[-1])
        elif edge.type == "touches-file":
            row["writes"].append(edge.to.removeprefix("file:"))

    rows = list(by_id.values())
    if pending_only:
        # Pending means what a plain run dispatches: `implement.task_view`, the one reading
        # `implement run`/`status`/`next` and the conductor share (#427 review).
        from dkify.pipeline.implement import task_view
        runnable = set(task_view(project_root, name).runnable_ids)
        rows = [r for r in rows if r["id"] in runnable]
    return {
        "feature": name,
        "tasks": rows,
        "diagnostics": [{"level": d.level, "code": d.code, "message": d.message} for d in diags],
    }


def graph_query(project_root: Path, query: str = "waves", feature: str | None = None,
                path: str | None = None, task: str | None = None) -> dict[str, Any]:
    """One of the graph's questions, answered against the committed graph.

    Refuses on a STALE graph rather than answering from it. Every planner in the harness
    used to re-derive its own dependency model from prose, badly and differently; a graph
    that silently answers from inputs that have since changed would be the same failure
    with better formatting.
    """
    from dkify.graph.build import load_graph, staleness

    root = Path(project_root)
    graph = load_graph(root)
    if graph is None:
        return {"error": "no readable .dk/graph/graph.json — run `dkify graph build`"}

    stale = staleness(root, graph)
    if stale:
        return {
            "error": "the graph is out of date",
            "stale_inputs": stale,
            "fix": "dkify graph build",
        }

    if query == "waves":
        waves = graph.waves(feature=feature)
        return {"waves": [[n.split("/")[-1] for n in w] for w in waves], "count": len(waves)}
    if query == "cycles":
        return {"cycles": [[n.split("/")[-1] for n in c] for c in graph.cycles()]}
    if query == "orphans":
        return {"orphans": [n.split("/")[-1] for n in graph.orphans()]}
    if query == "critical-path":
        return {"critical_path": [n.split("/")[-1] for n in graph.critical_path()]}
    if query == "blast-radius":
        if not path:
            return {"error": "blast-radius needs `path`"}
        return {"path": path, "tasks": [n.split("/")[-1] for n in graph.blast_radius(path)]}
    if query == "why":
        if not task:
            return {"error": "why needs `task`"}
        node_id = next(
            (n.id for n in graph.of_type("task") if n.id.split("/")[-1] == task), None
        )
        if node_id is None:
            return {"error": f"no task {task!r} in the graph"}
        return {
            "task": task,
            "waits_on": [e.to.split("/")[-1] for e in graph.edges
                         if e.frm == node_id and e.type in ("depends-on", "conflicts-with")],
            "blocks": [e.frm.split("/")[-1] for e in graph.edges
                       if e.to == node_id and e.type in ("depends-on", "conflicts-with")],
        }
    return {"error": f"unknown query {query!r}",
            "known": ["waves", "cycles", "orphans", "critical-path", "blast-radius", "why"]}


def tag_check(project_root: Path, changed_only: bool = False,
              severity: str = "error") -> dict[str, Any]:
    """Run the project's active tag checks and report each result.

    The model can ask what it is about to be judged against, which is the whole argument
    for tags being executable rather than a prose column.
    """
    from dkify.tags.check import failures as failing
    from dkify.tags.check import run_tags
    from dkify.tags.model import load_tags

    root = Path(project_root)
    tagfile = load_tags(root)
    if not tagfile.tags:
        return {"results": [], "note": "no .dk/tags.yaml, or it declares no tags"}

    changed = None
    if changed_only:
        out = _git(root, "diff", "--name-only", "HEAD")
        changed = [p for p in out.splitlines() if p.strip()]

    results = run_tags(tagfile, root, changed=changed)
    failed = failing(results, severity)
    return {
        "results": [
            {
                "tag": r.tag_id,
                "status": r.status,
                "severity": r.severity,
                "message": r.message,
                "files": list(r.files)[:20],
            }
            for r in results
        ],
        "failed": sorted({r.tag_id for r in failed}),
        "ok": not failed,
    }


def mesh_digest(project_root: Path) -> dict[str, Any]:
    """The session brief in one call, or a plain statement that the mesh is off."""
    from dkify.config import read_config
    from dkify.mesh import mesh_config, mesh_root
    from dkify.mesh.backends import MeshError, resolve_backend

    root = Path(project_root)
    settings = mesh_config(root)
    if settings["mode"] == "off":
        return {"mode": "off", "note": "mesh is disabled for this project"}

    try:
        backend = resolve_backend(
            read_config(root),
            mesh_root=mesh_root(),
            project=str(read_config(root).get("name") or ""),
            project_root=root,
        )
        health = backend.health()
        if health != "ok":
            return {"mode": settings["mode"], "error": health}
        d = backend.digest(
            settings["tag"],
            project=str(read_config(root).get("name") or ""),
            stale_days=settings["stale_days"],
            expiry_days=settings["handoff_expiry_days"],
        )
    except MeshError as exc:
        return {"mode": settings["mode"], "error": str(exc)}

    return {
        "mode": settings["mode"],
        "tag": d.tag,
        "projects": d.projects,
        "stale_projects": list(d.stale_projects),
        "open_handoffs": d.open_handoffs,
        "expired_handoffs": d.expired_handoffs,
        "handoffs_to_me": d.handoffs_to_me,
        "recent_decisions": [{"slug": s, "title": t} for s, t in d.recent_decisions],
        "stale_read": d.stale_read,
    }


#: name -> (function, description, JSON-Schema for the arguments)
#:
#: Declared as data so `tools/list` and `tools/call` read the same table. A server whose
#: advertised schema and dispatch table can disagree advertises a tool it cannot run.
_FEATURE_ARG = {
    "type": "string",
    "description": "Feature directory name, e.g. `003-auth`. Defaults to the current one.",
}

TOOLS: dict[str, tuple[Any, str, dict]] = {
    "dk_feature_context": (
        feature_context,
        "Which feature this project is on, how that was decided, and which documents "
        "exist. Use this instead of guessing from the newest directory.",
        {"type": "object", "properties": {"feature": _FEATURE_ARG}},
    ),
    "dk_stage_status": (
        stage_status,
        "The parsed stage plan: pipeline state, current stage, per-stage marks, task "
        "ranges and deferrals.",
        {"type": "object", "properties": {"feature": _FEATURE_ARG}},
    ),
    "dk_tasks": (
        tasks,
        "The task list as data — id, status, story, declared dependencies, files each "
        "task writes.",
        {
            "type": "object",
            "properties": {
                "feature": _FEATURE_ARG,
                "pending_only": {"type": "boolean", "description": "Omit completed tasks."},
            },
        },
    ),
    "dk_graph_query": (
        graph_query,
        "Query the dependency graph: waves, cycles, orphans, critical-path, "
        "blast-radius (needs `path`), why (needs `task`). Refuses on a stale graph.",
        {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "enum": ["waves", "cycles", "orphans", "critical-path",
                             "blast-radius", "why"],
                },
                "feature": _FEATURE_ARG,
                "path": {"type": "string", "description": "For blast-radius."},
                "task": {"type": "string", "description": "For why, e.g. `T012`."},
            },
        },
    ),
    "dk_tag_check": (
        tag_check,
        "Run the project's active principle tags and report what passed, failed or was "
        "skipped. These are the constraints the work is judged against.",
        {
            "type": "object",
            "properties": {
                "changed_only": {
                    "type": "boolean",
                    "description": "Only files git reports as changed against HEAD.",
                },
                "severity": {"type": "string", "enum": ["error", "warn", "info"]},
            },
        },
    ),
    "dk_mesh_digest": (
        mesh_digest,
        "Cross-project mesh brief: peers, stale statuses, open and expired handoffs, "
        "recent decisions.",
        {"type": "object", "properties": {}},
    ),
}


def list_tools() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": desc, "inputSchema": schema}
        for name, (_fn, desc, schema) in sorted(TOOLS.items())
    ]


def call_tool(name: str, arguments: dict[str, Any], *, project_root: Path) -> dict[str, Any]:
    """Dispatch one tool call. Raises KeyError for an unknown name."""
    from dkify.pin import evaluate
    import sys

    verdict = evaluate(project_root)
    if verdict.kind == "refuse":
        return {"error": verdict.message}
    if verdict.kind == "warn":
        print(verdict.message, file=sys.stderr)
    fn, _desc, schema = TOOLS[name]
    allowed = set((schema.get("properties") or {}).keys())
    kwargs = {k: v for k, v in (arguments or {}).items() if k in allowed}
    return fn(project_root, **kwargs)
