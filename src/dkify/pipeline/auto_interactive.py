"""Interactive auto: next / verify, the same two-phase contract as implement.

`dkify auto run` is the HEADLESS transport: it spawns the configured agent CLI per
phase. In a project set to `execution.mode: interactive` that is the wrong verb —
the caller already is the agent, and Cursor's CLI (`cursor-agent`) does not share
the IDE session's login. Measured the same way implement was: a subprocess starts
cold and, for Cursor, often fails closed with "Authentication required".

The loop is therefore:

    dkify auto next --agent cursor "<brief>"
    ... execute the named /dk-* command from its canonical body, in this session ...
    dkify auto verify

The ledger still holds the pipeline. `next` must run before the phase writes, so a
later `verify` can tell the feature this phase created from ones that were already
on disk. That is the same reason implement snapshots before the work.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkify.graph.build import GRAPH_REL
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.ledger.store import _atomic_write
from dkify.pipeline import gitops
from dkify.pipeline.auto import (
    PipelineError,
    _CLARIFICATIONS,
    _commit_pipeline_artifacts,
    _completed,
    _feature_from,
    _is_stub_spec,
    load_pipeline,
)
from dkify.pipeline.clarification import feature_file, project_memory, unresolved


def _as_dt(value):
    if value is None or hasattr(value, "isoformat"):
        return value
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return utc_now()


class AutoInteractiveError(RuntimeError):
    """The two-phase auto contract was not honoured."""


@dataclass
class OpenedPhase:
    parent_run_id: str
    run_id: str
    command: str
    arguments: str
    slash: str


def _specs(root: Path) -> Path:
    return Path(root) / ".dk" / "specs"


def _input_path(ledger: Ledger, parent_id: str) -> Path:
    return ledger.run_dir(parent_id) / "pipeline-input.json"


def _read_input(ledger: Ledger, parent_id: str) -> dict[str, Any]:
    path = _input_path(ledger, parent_id)
    if not path.is_file():
        return {"schema": "dk.auto.input.v1", "brief": ""}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        raise AutoInteractiveError(
            f"Cannot read retained pipeline input at {path}; preserve it for recovery"
        )
    if data.get("schema") != "dk.auto.input.v1" or not isinstance(data.get("brief"), str):
        raise AutoInteractiveError("Invalid pipeline input")
    return data


def _write_input(ledger: Ledger, parent_id: str, retained: dict[str, Any]) -> None:
    _atomic_write(_input_path(ledger, parent_id), json.dumps(retained))


def open_phase_runs(project_root: Path, parent_run_id: str | None = None) -> list[dict]:
    """Child phase rows still `running` on the interactive transport."""
    ledger = Ledger(project_root)
    out = []
    if not ledger.index_path.is_file():
        return out
    for line in ledger.index_path.read_text().splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("outcome") != "running" or row.get("kind") != "phase":
            continue
        if parent_run_id and row.get("parent_run_id") != parent_run_id:
            continue
        record = ledger.load(row["run_id"])
        if not record:
            continue
        if (record.get("result") or {}).get("transport") != "interactive":
            continue
        out.append(record)
    return out


def _allocate_parent(project_root: Path, *, agent: str, brief: str, model: str | None = None) -> str:
    ledger = Ledger(project_root)
    parent_id = make_run_id("dk-auto", agent)
    ledger.save(Run(
        run_id=parent_id,
        command="dk-auto",
        kind="command",
        agent=agent,
        model_alias=model,
        started_at=utc_now(),
        dry_run=False,
        result={"transport": "interactive"},
    ))
    snapshot = {
        "branch": gitops.current_branch(project_root),
        "features": sorted(p.name for p in _specs(project_root).glob("*") if p.is_dir()),
    }
    _write_input(ledger, parent_id, {
        "schema": "dk.auto.input.v1",
        "brief": brief,
        "model": model,
        "before_specify": snapshot,
        "transport": "interactive",
    })
    return parent_id


def _active_parent(project_root: Path) -> str | None:
    ledger = Ledger(project_root)
    latest = ledger.latest(command="dk-auto")
    if latest is None:
        return None
    if latest.get("outcome") in ("done", "done_with_findings"):
        return None
    return latest["run_id"]


def _next_phase(project_root: Path, parent_id: str):
    pipeline = load_pipeline(project_root)
    ledger = Ledger(project_root)
    done = _completed(ledger, parent_id)
    feature = _feature_from(ledger, parent_id)
    for phase in pipeline.phases:
        if phase.command in done:
            continue
        if phase.guard == "feature_absent" and feature:
            continue
        return phase
    return None


def begin_phase(
    project_root: Path,
    *,
    agent: str,
    brief: str = "",
    parent_run_id: str | None = None,
    model: str | None = None,
) -> OpenedPhase:
    """Open the next incomplete pipeline phase for in-session execution."""
    root = Path(project_root)
    already = open_phase_runs(root)
    if already:
        rec = already[0]
        raise AutoInteractiveError(
            f"{rec.get('command')} is already open (run {rec.get('run_id')}). "
            "Finish it: dkify auto verify"
        )

    parent_id = parent_run_id or _active_parent(root)
    if parent_id is None:
        if not brief.strip():
            raise AutoInteractiveError(
                "No open pipeline run. Pass the brief: "
                "dkify auto next --agent <agent> \"<brief or file>\""
            )
        parent_id = _allocate_parent(root, agent=agent, brief=brief, model=model)
    else:
        ledger = Ledger(root)
        retained = _read_input(ledger, parent_id)
        if brief.strip() and not retained.get("brief"):
            retained["brief"] = brief
            _write_input(ledger, parent_id, retained)

    phase = _next_phase(root, parent_id)
    if phase is None:
        raise AutoInteractiveError(
            f"Pipeline {parent_id} has no remaining phases. "
            "Next: /dk-stage init   or   /dk-implement"
        )

    ledger = Ledger(root)
    retained = _read_input(ledger, parent_id)
    feature = _feature_from(ledger, parent_id)
    arguments = phase.arguments or (
        retained.get("brief") or brief if phase.command == "dk-specify" else (feature or "")
    )
    opened_at = utc_now()
    run_id = make_run_id(phase.command, agent)
    ledger.save(Run(
        run_id=run_id,
        command=phase.command,
        kind="phase",
        agent=agent,
        parent_run_id=parent_id,
        feature=feature,
        started_at=opened_at,
        outcome="running",
        result={"transport": "interactive", "arguments": arguments},
    ))
    slash = "/" + phase.command
    return OpenedPhase(
        parent_run_id=parent_id,
        run_id=run_id,
        command=phase.command,
        arguments=arguments,
        slash=slash,
    )


def _new_feature_name(project_root: Path, parent_id: str) -> str | None:
    ledger = Ledger(project_root)
    retained = _read_input(ledger, parent_id)
    before = set((retained.get("before_specify") or {}).get("features") or [])
    now = {p.name for p in _specs(project_root).glob("*") if p.is_dir()}
    created = sorted(now - before)
    if len(created) == 1:
        return created[0]
    if len(created) > 1:
        raise AutoInteractiveError(
            "Specify created more than one feature directory "
            f"({', '.join(created)}); name one with --feature"
        )
    return _feature_from(ledger, parent_id)


def _require_spec(project_root: Path, feature: str) -> Path:
    spec = feature_file(project_root, feature, "spec.md")
    if spec is None or not spec.is_file():
        raise AutoInteractiveError(f".dk/specs/{feature}/spec.md is missing")
    text = spec.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise AutoInteractiveError(f".dk/specs/{feature}/spec.md is empty")
    if _is_stub_spec(text):
        raise AutoInteractiveError(
            f".dk/specs/{feature}/spec.md is still the create-new-feature.sh stub; "
            "write the specification before verifying"
        )
    return spec


def _phase_artifact(project_root: Path, parent_id: str, command: str, feature: str | None,
                    note: str | None) -> Path | None:
    """The on-disk proof this phase ran. None is allowed only for analyze-with-note."""
    if command == "dk-specify":
        if not feature:
            raise AutoInteractiveError(
                "Specify did not leave a feature directory. Run /dk-specify "
                "(including create-new-feature.sh) then verify"
            )
        return _require_spec(project_root, feature)
    if not feature:
        raise AutoInteractiveError(f"{command} needs a feature; specify has not been verified")
    if command == "dk-clarify":
        spec = _require_spec(project_root, feature)
        pending = unresolved(Ledger(project_root), parent_id)
        if pending is not None:
            raise AutoInteractiveError(
                "clarify boundary unresolved; record the answer in spec.md "
                "under ## Clarifications"
            )
        if not _CLARIFICATIONS.search(spec.read_text(encoding="utf-8", errors="replace")):
            raise AutoInteractiveError("spec.md has no ## Clarifications section")
        return spec
    if command == "dk-plan":
        path = feature_file(project_root, feature, "plan.md")
        if path is None or not path.is_file():
            raise AutoInteractiveError(f".dk/specs/{feature}/plan.md is missing")
        return path
    if command == "dk-tasks":
        path = feature_file(project_root, feature, "tasks.md")
        if path is None or not path.is_file():
            raise AutoInteractiveError(f".dk/specs/{feature}/tasks.md is missing")
        return path
    if command == "dk-graph":
        path = Path(project_root) / GRAPH_REL
        if not path.is_file():
            raise AutoInteractiveError(f"{GRAPH_REL} is missing; run `dkify graph build`")
        return path
    if command == "dk-analyze":
        path = feature_file(project_root, feature, "analysis.md")
        if path is not None and path.is_file() and path.read_text(encoding="utf-8", errors="replace").strip():
            return path
        if note and note.strip():
            return None
        raise AutoInteractiveError(
            "Analyze left no analysis.md and no --note. Write "
            f".dk/specs/{feature}/analysis.md or pass --note"
        )
    raise AutoInteractiveError(f"unknown pipeline phase {command}")


def verify_phase(
    project_root: Path,
    run_id: str | None = None,
    *,
    feature: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Record the phase the caller just ran, from its artifact."""
    root = Path(project_root)
    ledger = Ledger(root)
    if not run_id:
        candidates = open_phase_runs(root)
        if not candidates:
            raise AutoInteractiveError("no open interactive phase — `dkify auto next` first")
        if len(candidates) > 1:
            names = ", ".join(f"{c.get('command')} {c.get('run_id')}" for c in candidates)
            raise AutoInteractiveError(f"more than one open phase; name it with --run: {names}")
        run_id = candidates[0]["run_id"]
    record = ledger.load(run_id)
    if record is None:
        raise AutoInteractiveError(f"no run {run_id}")
    if record.get("outcome") != "running":
        raise AutoInteractiveError(f"run {run_id} is {record.get('outcome')}, not an open phase")
    if (record.get("result") or {}).get("transport") != "interactive":
        raise AutoInteractiveError(f"run {run_id} is not an interactive auto phase")

    parent_id = record["parent_run_id"]
    command = record["command"]
    feature = feature or record.get("feature") or _new_feature_name(root, parent_id)
    artifact = _phase_artifact(root, parent_id, command, feature, note)

    now = utc_now()
    result = dict(record.get("result") or {})
    result["reported_outcome"] = "done"
    result["summary"] = note or "Verified from the calling session; no agent subprocess ran."
    result["payload"] = {**(result.get("payload") if isinstance(result.get("payload"), dict) else {}),
                         "feature": feature}
    artifacts = list(result.get("artifacts") or [])
    if artifact is not None:
        rel = artifact.relative_to(root).as_posix()
        artifacts.append(rel)
        files = list(dict.fromkeys([*(record.get("files_touched") or []), rel]))
    else:
        files = list(record.get("files_touched") or [])
        rel = None
    result["artifacts"] = list(dict.fromkeys(artifacts))

    run = Run(
        run_id=run_id,
        command=command,
        kind="phase",
        agent=record.get("agent"),
        parent_run_id=parent_id,
        feature=feature,
        started_at=_as_dt(record.get("started_at")),
        ended_at=now,
        outcome="done",
        files_touched=files,
        result=result,
    )
    ledger.save(run)
    if command == "dk-tasks":
        from dkify.pipeline.refinement import certify_refinement, RefinementRequired
        try:
            if not feature:
                raise RefinementRequired("Task phase reported success without feature artifacts")
            certify_refinement(root, feature, parent_run_id=parent_id)
        except RefinementRequired as exc:
            run.outcome = "blocked"
            run.result["reported_outcome"] = "blocked"
            run.blockers = [str(exc)]
            ledger.save(run)

    memory_paths = project_memory(
        root, feature, parent_id, command, run_id, run.outcome,
        run.blockers[0] if run.blockers else (note or ""),
    )
    run.files_touched = list(dict.fromkeys([*run.files_touched, *memory_paths]))
    run.result["artifacts"] = list(dict.fromkeys([*(run.result.get("artifacts") or []), *memory_paths]))
    ledger.save(run)
    if run.outcome in ("done", "done_with_findings"):
        _commit_pipeline_artifacts(root)

    parent_record = ledger.load(parent_id) or {}
    remaining = _next_phase(root, parent_id)
    parent_outcome = parent_record.get("outcome")
    if remaining is None and run.outcome in ("done", "done_with_findings"):
        from dkify.pipeline.refinement import certify_refinement, RefinementRequired
        try:
            if feature:
                certify_refinement(root, feature, parent_run_id=parent_id)
            parent_outcome = "done"
        except RefinementRequired as exc:
            parent_outcome = "blocked"
            parent_record.setdefault("blockers", []).append(str(exc))
    ledger.save(Run(
        run_id=parent_id,
        command="dk-auto",
        kind="command",
        agent=parent_record.get("agent") or record.get("agent"),
        feature=feature,
        started_at=_as_dt(parent_record.get("started_at")),
        ended_at=now if remaining is None else None,
        outcome=parent_outcome if remaining is None else "no_result",
        result={**(parent_record.get("result") or {}), "transport": "interactive",
                "last_phase": command, "last_run_id": run_id},
        blockers=parent_record.get("blockers") or [],
    ))
    return {
        "run_id": run_id,
        "parent_run_id": parent_id,
        "command": command,
        "feature": feature,
        "outcome": run.outcome,
        "artifact": rel,
        "next_command": remaining.command if remaining else None,
    }


def abandon_phase(project_root: Path, run_id: str, *, reason: str | None = None) -> dict:
    """Close an open interactive phase without verifying it. Leaves the tree alone."""
    ledger = Ledger(project_root)
    record = ledger.load(run_id)
    if record is None:
        raise AutoInteractiveError(f"no run {run_id}")
    if record.get("outcome") != "running":
        raise AutoInteractiveError(f"run {run_id} is {record.get('outcome')}, not an open phase")
    ledger.save(Run(
        run_id=run_id,
        command=record["command"],
        kind="phase",
        agent=record.get("agent"),
        parent_run_id=record.get("parent_run_id"),
        feature=record.get("feature"),
        started_at=_as_dt(record.get("started_at")),
        ended_at=utc_now(),
        outcome="cancelled",
        error=reason or "abandoned by the operator; the working tree was left untouched",
        result={**(record.get("result") or {}), "transport": "interactive", "abandoned": True},
    ))
    return record
