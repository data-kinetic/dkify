"""The autonomous pipeline runner.

STATE LIVES IN THE LEDGER, NOT IN THE MODEL'S HEAD.

The parent run records the pipeline; each phase is a child run with `parent_run_id` set.
So "where did this get to?" is a directory read, and `resume` is: look at the children,
find the first phase with no successful record, and start there.

That is the whole difference from what this replaces. The old `dk.auto` maintained "an
in-memory JSON object throughout the run" and wrote it "at the very end", so a session
that died at phase four had produced four phases of artifacts and zero record of having
done so.

GUARDS EXIST BECAUSE ONE PHASE IS NOT IDEMPOTENT.

`dk.specify` runs `create-new-feature.sh`, which unconditionally increments the feature
number and cuts a branch. The old prompt's protection was a sentence — "Run this script
exactly once." — which a retry could not honour and a resume could not know about. Now
`guard: feature_absent` is checked against the ledger, so the second run of a pipeline
skips the phase that already happened.
"""

from __future__ import annotations

import re
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

import yaml

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gitops
from dkify.pipeline.clarification import autonomous_body, detail, feature_file, project_memory, unresolved

PIPELINE_REL = ".dk/pipelines/auto.yaml"

OnFail = Literal["abort", "continue", "retry"]


class PipelineError(RuntimeError):
    """The pipeline declaration itself is wrong."""


@dataclass(frozen=True)
class Phase:
    command: str
    on_fail: OnFail = "abort"
    max_retries: int = 0
    guard: str | None = None
    idempotent: bool = True
    arguments: str = ""
    loop_until: str | None = None
    max_loops: int = 1


@dataclass
class Pipeline:
    version: int = 1
    phases: list[Phase] = field(default_factory=list)


@dataclass
class PhaseOutcome:
    phase: Phase
    run_id: str | None
    status: Literal["done", "failed", "skipped", "blocked"]
    detail: str = ""
    model: str = ""


def load_pipeline(project_root: Path) -> Pipeline:
    path = Path(project_root) / PIPELINE_REL
    if not path.exists():
        raise PipelineError(
            f"{PIPELINE_REL} is missing. It is written by `dkify init`/`upgrade`."
        )
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise PipelineError(f"{PIPELINE_REL}: {exc}") from exc

    raw = data.get("phases")
    if not isinstance(raw, list) or not raw:
        raise PipelineError(f"{PIPELINE_REL}: declares no phases")

    phases = []
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict) or not entry.get("command"):
            raise PipelineError(f"{PIPELINE_REL}: phases[{i}] has no command")
        on_fail = str(entry.get("on_fail", "abort"))
        if on_fail not in ("abort", "continue", "retry"):
            raise PipelineError(
                f"{PIPELINE_REL}: phases[{i}].on_fail is {on_fail!r}; "
                f"valid: abort, continue, retry"
            )
        phases.append(Phase(
            command=str(entry["command"]),
            on_fail=on_fail,  # type: ignore[arg-type]
            max_retries=int(entry.get("max_retries", 0)),
            guard=entry.get("guard"),
            idempotent=bool(entry.get("idempotent", True)),
            arguments=str(entry.get("arguments", "")),
            loop_until=entry.get("loop_until"),
            max_loops=int(entry.get("max_loops", 1)),
        ))
    return Pipeline(version=int(data.get("version", 1)), phases=phases)


_FEATURE_DIR_RE = re.compile(r"\.dk/specs/(?P<name>[^/]+)/")


def _feature_from(ledger: Ledger, parent_run_id: str) -> str | None:
    """The feature this pipeline established, read back out of the ledger.

    Recorded rather than re-derived, because the alternative — `ls -td .dk/specs/*/ |
    head -1`, which is what `check-prerequisites.sh` falls back to off a feature branch —
    silently targets whichever directory was touched most recently.
    """
    for row in ledger.children(parent_run_id):
        record = ledger.load(row["run_id"]) or {}
        if record.get("outcome") != "done" or record.get("dry_run"):
            continue
        for path in record.get("files_touched") or []:
            m = _FEATURE_DIR_RE.search(str(path))
            if m:
                return m.group("name")
        result = record.get("result") or {}
        for path in result.get("artifacts") or []:
            m = _FEATURE_DIR_RE.search(str(path))
            if m:
                return m.group("name")
    return None


def _completed(ledger: Ledger, parent_run_id: str) -> set[str]:
    """Commands that already finished successfully under this pipeline run."""
    latest = {}
    for row in ledger.children(parent_run_id):
        if not row.get("dry_run"):
            latest[row.get("command")] = row
    out = {command for command, row in latest.items() if row.get("outcome") == "done"}
    if unresolved(ledger, parent_run_id):
        out.discard("dk.clarify")
        # Later artifacts do not authorize skipping past an unresolved predecessor.
        out.difference_update({"dk.plan", "dk.tasks", "dk.graph", "dk.analyze"})
    return out


#: SEV-1: pipeline state that a phase produces and that must be committed so a later
#: red-gate rollback's scoped clean can never destroy it. Mirrors implement's keep-set.
_PIPELINE_ARTIFACT_DIRS = (
    ".dk/specs/",
    ".dk/graph/",
    ".dk/memory/",
    ".dk/plans/",
    ".dk/bugs/",
    ".dk/packs/",
)

_ARTIFACT_COMMIT_AUTHOR = "Dkify by Data Kinetic <dkify@datakinetic.com>"


def _commit_pipeline_artifacts(project_root: Path) -> None:
    """Commit untracked/changed pipeline artifacts after a phase completes.

    A phase (dk.specify/clarify/plan/tasks/graph) writes load-bearing planning output —
    spec.md, plan.md, tasks.md, graph.json, decisions.md, memory context — that nothing
    else in the pipeline commits. Committing them here means a later red task's rollback
    (which is intentionally scoped to the task's own files) can never be the thing that
    erases the feature's plan. No-op when there is nothing new to commit.
    """
    try:
        gitops.commit(
            project_root,
            "dk.auto: checkpoint pipeline artifacts after phase\n\n"
            "BUY THE TICKET. TAKE THE RIDE.\n\n"
            f"Co-Authored-By: Dkify <dkify@datakinetic.com>",
            author=_ARTIFACT_COMMIT_AUTHOR,
            paths=list(_PIPELINE_ARTIFACT_DIRS),
        )
    except Exception:
        # Committing is a safety net, never a hard failure: a commit problem must not
        # abort the pipeline phase that just succeeded.
        pass


def run_pipeline(
    project_root: Path,
    *,
    agent: str,
    brief: str = "",
    model: str | None = None,
    answer: str = "",
    budget_usd: float | None = None,
    resume_run_id: str | None = None,
    dry_run: bool = False,
    invoke: Callable | None = None,
    on_phase: Callable[[Phase, str], None] | None = None,
) -> tuple[str, list[PhaseOutcome]]:
    """Walk the pipeline, recording each phase as it goes.

    `invoke` is injectable so the runner can be tested without a binary. It defaults to
    the real headless invoker.
    """
    from dkify.runtime.invoke import run_headless
    from dkify.agents.runtime import UnsupportedInvocation
    from dkify.agents.models import UnknownAlias

    invoke = invoke or run_headless
    pipeline = load_pipeline(project_root)
    ledger = Ledger(project_root)

    saved = None
    if resume_run_id:
        record = ledger.load(resume_run_id)
        if record is None:
            raise PipelineError(f"no run {resume_run_id} in {ledger.root}")
        if record.get("command") != "dk.auto":
            raise PipelineError("Only dk.auto runs can be resumed as a pipeline")
        parent_id = resume_run_id
        input_path = ledger.run_dir(parent_id) / "pipeline-input.json"
        if input_path.exists():
            try:
                saved = json.loads(input_path.read_text())
                if saved.get("schema") != "dk.auto.input.v1" or not isinstance(saved.get("brief"), str):
                    raise ValueError("Invalid pipeline input")
                if not brief:
                    brief = saved["brief"]
            except (OSError, ValueError, AttributeError) as exc:
                raise PipelineError("Cannot read retained pipeline input; preserve it for recovery") from exc
        already = _completed(ledger, parent_id)
        if model is None:
            model = (saved or {}).get("model") or record.get("model_alias")
    else:
        parent_id = make_run_id("dk.auto", agent)
        parent = Run(
            run_id=parent_id,
            command="dk.auto",
            kind="command",
            agent=agent,
            model_alias=model,
            budget_usd=budget_usd,
            started_at=utc_now(),
            dry_run=dry_run,
        )
        ledger.save(parent)
        already = set()

    # Private local execution input, not a result/telemetry field. Atomic writes
    # use a mode0600 temporary file and happen before any child can start. [NOLOG]
    from dkify.ledger.store import _atomic_write
    input_path = ledger.run_dir(parent_id) / "pipeline-input.json"
    snapshot = {
        "branch": gitops.current_branch(project_root),
        "features": sorted(p.name for p in (project_root / ".dk/specs").glob("*") if p.is_dir()),
    }
    retained = saved or {"schema": "dk.auto.input.v1", "brief": brief, "before_specify": snapshot if not resume_run_id else None}
    retained["brief"] = brief
    retained["model"] = model
    pending_answer = unresolved(ledger, parent_id)
    if answer:
        if not resume_run_id or not pending_answer:
            raise PipelineError("--answer requires a retained blocked clarification in this pipeline")
        retained.setdefault("clarification_answers", []).append(
            {"blocked_run_id": pending_answer["run_id"], "answer": answer, "submitted_at": utc_now().isoformat()})
    # Never silently reuse an answer on a later retry or a different question.
    retained.pop("clarification_answer", None)
    _atomic_write(input_path, json.dumps(retained))

    outcomes: list[PhaseOutcome] = []
    feature = _feature_from(ledger, parent_id)

    for phase in pipeline.phases:
        if phase.command in already:
            outcomes.append(PhaseOutcome(phase, None, "skipped", "already completed in this run"))
            continue
        if phase.guard == "feature_absent" and feature:
            # The guard that stops a resume from cutting a second feature branch.
            outcomes.append(PhaseOutcome(phase, None, "skipped", f"feature {feature} already exists"))
            continue

        if phase.command == "dk.specify" and resume_run_id and not feature:
            uncertain = any(r.get("command") == "dk.specify" and not r.get("dry_run")
                            for r in ledger.children(parent_id))
            before = (saved or {}).get("before_specify")
            if uncertain and (before is None or before != snapshot):
                raise PipelineError(
                    "Specify has unacknowledged prior work. Preserve and reconcile its existing "
                    "branch/feature and result before retrying; no new specify process was started."
                )

        if on_phase:
            on_phase(phase, "start")

        if dry_run:
            outcomes.append(PhaseOutcome(phase, None, "skipped", "dry run"))
            continue

        arguments = phase.arguments or (brief if phase.command == "dk.specify" else (feature or ""))
        if resume_run_id and phase.command == "dk.specify" and not arguments.strip():
            raise PipelineError(
                "This run has no retained specify brief. Resume with --brief <original brief or file>; "
                "inspect and preserve any existing feature branch before retrying."
            )

        pending = unresolved(ledger, parent_id) if phase.command == "dk.clarify" else None
        spec_path = feature_file(project_root, feature, "spec.md")
        before_spec = spec_path.read_bytes() if spec_path and spec_path.exists() else None
        invoke_context = {}
        if phase.command == "dk.clarify":
            invoke_context["body"] = autonomous_body(project_root, pending, answer)

        attempts = phase.max_retries + 1 if phase.on_fail == "retry" else 1
        loops = max(1, phase.max_loops if phase.loop_until else 1)
        outcome: PhaseOutcome | None = None

        for _loop in range(loops):
            for attempt in range(attempts):
                try:
                    completed = invoke(
                        agent,
                        phase.command,
                        project_root=project_root,
                        arguments=arguments,
                        model=model,
                        budget_usd=budget_usd,
                        parent_run_id=parent_id,
                        **invoke_context,
                    )
                    run = completed.run
                except (UnsupportedInvocation, UnknownAlias) as exc:
                    # A refused launch is a visible boundary, not an abandoned parent.
                    completed = None
                    run = Run(run_id=make_run_id(phase.command, agent), command=phase.command,
                              parent_run_id=parent_id, agent=agent, outcome="blocked",
                              started_at=utc_now(), ended_at=utc_now(), blockers=[str(exc)],
                              result={"outcome": "blocked", "summary": "Phase preflight refused; no agent process started."})
                    ledger.save(run)
                if pending and run.outcome == "done":
                    payload = getattr(getattr(completed, "result", None), "payload", None) or run.result.get("payload") or {}
                    changed = bool(spec_path and spec_path.exists() and spec_path.read_bytes() != before_spec)
                    if not (type(payload.get("questions_resolved")) is int
                            and payload["questions_resolved"] > 0
                            and isinstance(payload.get("resolved_blockers"), list)
                            and pending["run_id"] in payload["resolved_blockers"] and changed):
                        run.outcome = "blocked"
                        run.result["outcome"] = "blocked"
                        run.blockers = ["Prior clarification boundary remains unresolved: " + detail(pending)]
                        run.result["summary"] = "Recovery requires a recorded answer and changed spec, not a zero-question review."
                        ledger.save(run)
                    else:
                        # Written only by the parent AFTER checking the spec change. The
                        # model cannot supply this top-level validation through payload.
                        run.result["clarification_validation"] = {"resolved_run_id": pending["run_id"]}
                        ledger.save(run)
                if run.outcome in ("done", "blocked"):
                    outcome = PhaseOutcome(phase, run.run_id, "done" if run.outcome == "done" else "blocked",
                                           detail(run.to_dict()), run.model_id or run.model_alias or "")
                    break
                outcome = PhaseOutcome(
                    phase, run.run_id, "failed",
                    run.error or run.outcome,
                )
                if phase.command == "dk.specify" and (
                    gitops.current_branch(project_root) != snapshot["branch"]
                    or sorted(p.name for p in (project_root / ".dk/specs").glob("*") if p.is_dir())
                    != snapshot["features"]
                ):
                    outcome.status = "blocked"
                    outcome.detail = "Specify left unacknowledged branch/feature work; reconcile before retrying."
                    break
                if attempt + 1 < attempts:
                    continue
            if outcome and outcome.status in ("done", "blocked"):
                break

        assert outcome is not None
        outcomes.append(outcome)
        if on_phase:
            on_phase(phase, outcome.status)

        # SEV-1 guard: commit the pipeline artifacts a phase produced (specs/graph/memory)
        # so a later red-gate rollback's scoped clean can never destroy them. dk.auto
        # phases generate load-bearing planning output that nothing else commits; without
        # this, a fixture-deleted tree (git clean) lost feature 002's entire spec/plan.

        if feature is None:
            feature = _feature_from(ledger, parent_id)

        if phase.command == "dk.tasks" and outcome.status == "done":
            from dkify.pipeline.refinement import certify_refinement, RefinementRequired
            try:
                if not feature:
                    raise RefinementRequired("Task phase reported success without feature artifacts")
                certify_refinement(project_root, feature, parent_run_id=parent_id)
            except RefinementRequired as exc:
                outcome.status = "blocked"
                outcome.detail = str(exc)
                run.outcome = "blocked"
                run.result["outcome"] = "blocked"
                run.blockers = [str(exc)]

        memory_paths = project_memory(project_root, feature, parent_id, phase.command, run.run_id,
                       outcome.status, detail(unresolved(ledger, parent_id)) if phase.command == "dk.clarify" and outcome.status == "blocked" else outcome.detail,
                       pending["run_id"] if pending and outcome.status == "done" else None)
        run.files_touched = list(dict.fromkeys([*run.files_touched, *memory_paths]))
        run.result["artifacts"] = list(dict.fromkeys([*(run.result.get("artifacts") or []), *memory_paths]))
        ledger.save(run)
        if outcome.status == "done":
            _commit_pipeline_artifacts(project_root)
        if pending and outcome.status == "done":
            retained.pop("clarification_answer", None)
            _atomic_write(input_path, json.dumps(retained))
            answer = ""

        if outcome.status == "blocked" or (outcome.status == "failed" and phase.on_fail == "abort"):
            break

    # Close the parent. Written last AND at start, so a killed pipeline still has a row
    # saying what was attempted.
    parent_record = ledger.load(parent_id) or {}
    parent = Run(
        run_id=parent_id,
        command="dk.auto",
        kind="command",
        agent=agent,
        model_alias=model,
        budget_usd=budget_usd,
        feature=feature,
        started_at=utc_now() if not parent_record.get("started_at") else None,
        ended_at=utc_now(),
        dry_run=dry_run,
        outcome="done" if all(o.status in ("done", "skipped") for o in outcomes) else "blocked",
        blockers=[o.detail or f"{o.phase.command}: {o.status}" for o in outcomes if o.status in ("failed", "blocked")],
        result={**(parent_record.get("result") or {}), "phases": [
            {"command": o.phase.command, "run_id": o.run_id, "status": o.status, "detail": o.detail, "model": o.model}
            for o in outcomes]},
    )
    if parent_record.get("started_at"):
        from datetime import datetime

        parent.started_at = datetime.fromisoformat(parent_record["started_at"])
    ledger.save(parent)

    return parent_id, outcomes
