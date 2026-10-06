"""The autonomous pipeline runner.

STATE LIVES IN THE LEDGER, NOT IN THE MODEL'S HEAD.

The parent run records the pipeline; each phase is a child run with `parent_run_id` set.
So "where did this get to?" is a directory read, and `resume` is: look at the children,
find the first phase with no successful record, and start there.

That is the whole difference from what this replaces. The old `dk-auto` maintained "an
in-memory JSON object throughout the run" and wrote it "at the very end", so a session
that died at phase four had produced four phases of artifacts and zero record of having
done so.

GUARDS EXIST BECAUSE ONE PHASE IS NOT IDEMPOTENT.

`dk-specify` runs `create-new-feature.sh`, which unconditionally increments the feature
number and cuts a branch. The old prompt's protection was a sentence — "Run this script
exactly once." — which a retry could not honour and a resume could not know about. Now
`guard: feature_absent` is checked against the ledger, so the second run of a pipeline
skips the phase that already happened.
"""

from __future__ import annotations

import hashlib
import os
import re
import json
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal


from dkify import attribution
from dkify.config import ConfigError, load as config_load
from dkify.config.types import Context as ConfigContext
from dkify.ledger import Ledger, Run, TokenUsage, make_run_id, utc_now
from dkify.pipeline import gitops
from dkify.pipeline.clarification import clarify_body, detail, feature_file, project_memory, unresolved

PIPELINE_REL = ".dk/pipelines/auto.yaml"

OnFail = Literal["abort", "continue", "retry"]


class PipelineError(RuntimeError):
    """The pipeline declaration itself is wrong."""


_PHASE_ARTIFACT = {
    "specify": "spec.md",
    "clarify": "spec.md",
    "plan": "plan.md",
    "tasks": "tasks.md",
    "graph": "graph.json",
}


def reconcile_phase(project_root: Path, run_id: str, phase: str, outcome: str,
                    reason: str, *, actor: str, attempt: str | None = None) -> str:
    """See `_reconcile_phase`; holds the working tree's pipeline lock throughout."""
    from dkify.pipeline import liveness
    lock = _hold_worktree(Ledger(project_root), run_id)
    try:
        return _reconcile_phase(project_root, run_id, phase, outcome, reason, actor=actor, attempt=attempt)
    finally:
        liveness.release(lock)


def _reconcile_phase(project_root: Path, run_id: str, phase: str, outcome: str,
                     reason: str, *, actor: str, attempt: str | None = None) -> str:
    """Apply an audited operator verdict to one phase attempt and repair projections.

    The latest attempt unless `attempt` names an earlier one: after a resume, the
    boundary an operator needs to clear is not always the newest row (#345).
    """
    allowed = {"done", "done_with_findings", "blocked", "no_result", "failed"}
    if outcome not in allowed:
        raise PipelineError(f"unsupported reconciliation outcome {outcome!r}")
    if not reason.strip():
        raise PipelineError("reconciliation requires a non-empty reason")
    ledger = Ledger(project_root)
    parent = ledger.load(run_id)
    # BOTH SPELLINGS, and the second one used to be a copy of the first. A pipeline
    # recorded before the 2.5.1 rename carries `dk.auto`, and with `("dk-auto",
    # "dk-auto")` it could never be reconciled — the operator escape hatch was shut
    # for exactly the runs old enough to need it. Silent, too: the tuple works for
    # every current run, so nothing failed until somebody reached for the old one.
    # `conductor.py` and `implement_cli.py` had the pair right; this was the odd one.
    if parent is None or parent.get("command") not in ("dk-auto", "dk.auto"):
        raise PipelineError(f"no dk-auto pipeline run {run_id}")
    _refuse_if_live(ledger, run_id)
    wanted = phase.removeprefix("dk.").removeprefix("dk-")
    attempts = []
    for row in ledger.children(run_id):
        command = str(row.get("command") or "")
        if command.removeprefix("dk.").removeprefix("dk-") == wanted:
            attempts.append(ledger.load(row["run_id"]) or row)
    if not attempts:
        raise PipelineError(f"run {run_id} has no {phase} attempt")
    if attempt:
        named = [a for a in attempts if a.get("run_id") == attempt]
        if not named:
            raise PipelineError(f"run {run_id} has no {phase} attempt {attempt}")
        record = named[0]
    else:
        record = attempts[-1]
    if outcome in ("done", "done_with_findings") and wanted in _PHASE_ARTIFACT:
        paths = [*(record.get("files_touched") or []),
                 *((record.get("result") or {}).get("artifacts") or [])]
        expected = _PHASE_ARTIFACT[wanted]
        if not any(Path(project_root, path).is_file() and Path(path).name == expected for path in paths):
            raise PipelineError(f"cannot reconcile {phase} as {outcome}: required {expected} is absent")
    stamp = utc_now().isoformat()
    result = dict(record.get("result") or {})
    result.setdefault("reconciliations", []).append({
        "actor": actor, "at": stamp, "reason": reason, "outcome": outcome, "action": "reconcile",
    })
    record["result"] = result
    record["outcome"] = outcome
    record["ended_at"] = record.get("ended_at") or stamp
    from dkify.store.runs import upsert_payload
    upsert_payload(project_root, record, source="reconcile")
    ledger.repair_projections(apply=True)
    if outcome in ("done", "done_with_findings"):
        # The artifact was just verified; protect it like a phase that finished (#351).
        _commit_pipeline_artifacts(
            project_root, phase=f"dk-{wanted} (reconciled)", run_id=str(record["run_id"]),
            pipeline_id=run_id, feature=_feature_from(ledger, run_id),
            reported=[*(record.get("files_touched") or []), *(result.get("artifacts") or [])],
            commands=(f"dk-{wanted}",))
    return str(record["run_id"])


def _refuse_if_live(ledger: Ledger, run_id: str) -> None:
    """An operator verdict is for a run nothing is walking; a live one is still writing
    the attempts it would override (#415 review)."""
    from dkify.pipeline import liveness
    owner = liveness.owner(ledger.run_dir(run_id))
    if owner is not None:
        raise PipelineError(f"run {run_id} is live ({liveness.describe(owner)}); "
                            "wait for it or stop it before overriding its phases; "
                            + liveness.RECOVER.format(path=liveness.lock_path(ledger.run_dir(run_id))))


def _hold_worktree(ledger: Ledger, run_id: str):
    """Take this working tree's pipeline lock, or refuse (#415 review).

    One walk at a time per working tree — `run`, `resume`, `reconcile`, `adopt` — because
    specify cuts a feature number and switches branch, and a verdict rewrites attempts
    a walk may be writing. Exclusive and non-blocking, taken before the ledger is read,
    so there is no window between checking and taking it.
    """
    from dkify.pipeline import liveness
    try:
        return liveness.acquire(ledger.root, run_id, liveness.TREE_LOCK_NAME)
    except liveness.RunIsLive as exc:
        holder = exc.owner.get("run_id") or "another run"
        raise PipelineError(
            f"run {holder} is live in this working tree ({liveness.describe(exc.owner)}); one pipeline "
            "runs per working tree. Wait for it, stop it, or use a separate git worktree; "
            + liveness.RECOVER.format(path=liveness.lock_path(ledger.root, liveness.TREE_LOCK_NAME))) from None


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
    #: Who answers this phase's questions (#243); None defers to the run, then config.
    decisions: str | None = None


@dataclass
class Pipeline:
    version: int = 1
    phases: list[Phase] = field(default_factory=list)
    #: Legacy spellings accepted and normalized on load (FR-006). Carried rather
    #: than raised so `doctor` can report them (T032) and `upgrade` can rewrite
    #: them (T070) without re-reading the file.
    deprecations: list = field(default_factory=list)


@dataclass
class PhaseOutcome:
    phase: Phase
    run_id: str | None
    status: Literal["done", "done_with_findings", "failed", "skipped", "blocked"]
    detail: str = ""
    model: str = ""
    #: What the phase's run cost, as its agent reported it; None when nothing ran or the
    #: agent reports no cost (#347).
    cost_usd: float | None = None


def load_pipeline(project_root: Path) -> Pipeline:
    """The declared pipeline, validated by the registry (T020).

    Everything this used to do by hand — parse the file, check `phases` is a
    non-empty list, reject an `on_fail` outside the three it understands, coerce
    `max_retries` with `int()` — `AUTO_SCHEMA` now declares. So this function is
    a read plus a shape change, and the validation lives in one place where
    `dkify config validate` and the `doctor` check (T032) see the same rules
    rather than each reimplementing them.

    WHAT CHANGED FOR A CALLER, precisely (plan risk 2 asks for this per loader):

    * A key `auto.yaml` does not declare is now an **error** rather than being
      ignored (D104). That is the point of the migration; it is also the only
      way a user-visible behaviour changes here.
    * A value of the wrong *type* is an error rather than being coerced. The old
      `int(entry.get("max_retries", 0))` accepted `"2"` and `2.9`; the schema
      does not. Nothing in the scaffold or the tests wrote either.
    * Defaults are unchanged and now stated once, in `AUTO_SCHEMA`, instead of
      being spread across seven `.get()` calls.
    * Error messages gained the key path (`phases[0].command`) and, where the
      file is on disk, its line.

    `PipelineError` is still what escapes, because that is what every caller
    catches and what `auto_cli` turns into an exit code.
    """
    path = Path(project_root) / PIPELINE_REL
    if not path.exists():
        # Checked here rather than left to the schema's `phases` being required:
        # "the file is missing, here is what writes it" is a better answer than
        # "phases is required and absent" for the one case that is not a typo.
        raise PipelineError(
            f"{PIPELINE_REL} is missing. It is written by `dkify init`/`upgrade`."
        )

    ctx = ConfigContext(project_root=Path(project_root))
    try:
        document = config_load(PIPELINE_REL, project_root, ctx=ctx)
    except ConfigError as exc:
        raise PipelineError(str(exc)) from exc

    phases = [
        Phase(
            command=entry["command"],
            on_fail=entry["on_fail"],  # type: ignore[arg-type]
            max_retries=entry["max_retries"],
            guard=entry["guard"],
            idempotent=entry["idempotent"],
            arguments=entry["arguments"],
            loop_until=entry["loop_until"],
            max_loops=entry["max_loops"],
            decisions=entry["decisions"],
        )
        for entry in document.data["phases"]
    ]
    from dkify.command_names import same_command
    from dkify.command_registry import reader_registry
    registry = reader_registry(Path(project_root))
    for phase in phases:
        if phase.decisions and not same_command(phase.command, "dk-clarify", registry):
            # Only clarify reads it; accepting it elsewhere would promise a person answers
            # a phase that never asks (#415 review).
            raise PipelineError(
                f"{PIPELINE_REL}: `decisions` applies only to dk-clarify, not {phase.command}")
    for note in document.deprecations:
        # FR-006. Structured on the Pipeline for `doctor` to report (T032); also
        # emitted so a developer running the loader directly sees it now.
        warnings.warn(note.message, DeprecationWarning, stacklevel=2)
    return Pipeline(
        version=document.data["version"],
        phases=phases,
        deprecations=list(document.deprecations),
    )


_FEATURE_DIR_RE = re.compile(r"\.dk/specs/(?P<name>[^/]+)/")


def _feature_from(ledger: Ledger, parent_run_id: str) -> str | None:
    """The feature this pipeline established, read back out of the ledger.

    Recorded rather than re-derived, because the alternative — `ls -td .dk/specs/*/ |
    head -1`, which is what `check-prerequisites.sh` falls back to off a feature branch —
    silently targets whichever directory was touched most recently.
    """
    for row in ledger.children(parent_run_id):
        record = ledger.load(row["run_id"]) or {}
        if record.get("dry_run"):
            continue
        result = record.get("result") or {}
        payload = result.get("payload") or {}
        if isinstance(payload, dict) and payload.get("feature"):
            return str(payload["feature"])
        for path in record.get("files_touched") or []:
            m = _FEATURE_DIR_RE.search(str(path))
            if m:
                return m.group("name")
        for path in result.get("artifacts") or []:
            m = _FEATURE_DIR_RE.search(str(path))
            if m:
                return m.group("name")
    return None


def _completed(ledger: Ledger, parent_run_id: str) -> set[str]:
    """Commands that already finished successfully under this pipeline run."""
    from dkify.command_names import command_id
    from dkify.command_registry import reader_registry
    # Keyed as a phase names its command: resolved through the registry, so an app ID
    # stays as written and a legacy alias reads as the ID it maps to.
    registry = reader_registry(ledger.project_root)
    latest = {}
    for row in ledger.children(parent_run_id):
        if not row.get("dry_run"):
            latest[command_id(str(row.get("command") or ""), registry, strict=False)] = row
    # An unmet `loop_until` verdict is never a completed phase, whatever outcome the row
    # carries: a crash between loops must not let resume walk past outstanding findings.
    # The index row has no `result`, so the full record is read for the success rows.
    def _loop_unmet(row: dict) -> bool:
        record = ledger.load(row["run_id"]) if row.get("run_id") else None
        return (((record or row).get("result") or {}).get("loop_until") or {}).get("met") is False
    out = {command for command, row in latest.items()
           if row.get("outcome") in ("done", "done_with_findings") and not _loop_unmet(row)}
    if unresolved(ledger, parent_run_id):
        out.discard("dk-clarify")
        # Later artifacts do not authorize skipping past an unresolved predecessor.
        out.difference_update({"dk-plan", "dk-tasks", "dk-graph", "dk-analyze"})
    return out


#: The heading `/dk-clarify` maintains in spec.md (templates/commands/dk-clarify.md,
#: step 5) and that `clarification._section` writes under. Its presence is the only
#: on-disk evidence that clarify ran, because spec.md is ALSO specify's artifact.
_CLARIFICATIONS = re.compile(r"(?m)^## Clarifications[ \t]*$")

#: The phases `adopt_feature` may record, in the order it may record them. NOT derived
#: from `_PHASE_ARTIFACT`: that maps graph to `graph.json`, which the graph phase writes
#: to `.dk/graph/`. A graph.json sitting in a feature directory is a stray, not proof
#: the phase ran, and adopting it would let resume skip the graph that does not exist.
_ADOPTABLE = ("dk-specify", "dk-clarify", "dk-plan", "dk-tasks")

#: The trailer `create-new-feature.sh:132` writes as the last line of the stub spec.md
#: it generates before the agent (or the operator) has touched the file at all.
_STUB_TRAILER = re.compile(r"^\*Generated by dk on ")


class AdoptResult(list):
    """The commands `adopt_feature` adopted, in order (a plain list to callers that
    only ever compared it to one). Also carries where adoption stopped short of the
    end of the pipeline and why, so a caller can tell "recorded everything there was
    to record" from "stopped because a phase needs an operator's attention" (#244
    finding 2 and finding 5) -- `adopted == []` alone cannot distinguish those.
    """

    def __init__(self, adopted, *, stopped_at: str | None = None, reason: str | None = None,
                 artifacts: dict[str, str] | None = None):
        super().__init__(adopted)
        self.stopped_at = stopped_at
        self.reason = reason
        #: command -> the artifact (project-relative) that let it be adopted (#350).
        self.artifacts = artifacts or {}


def adopt_feature(project_root: Path, run_id: str, feature_dir: str, *,
                  reason: str, actor: str) -> AdoptResult:
    """See `_adopt_feature`; holds the working tree's pipeline lock throughout."""
    from dkify.pipeline import liveness
    lock = _hold_worktree(Ledger(project_root), run_id)
    try:
        return _adopt_feature(project_root, run_id, feature_dir, reason=reason, actor=actor)
    finally:
        liveness.release(lock)


def _adopt_feature(project_root: Path, run_id: str, feature_dir: str, *,
                   reason: str, actor: str) -> AdoptResult:
    """Record an existing feature directory as this run's feature (#244).

    An interrupted `dk-specify` can leave `.dk/specs/<feature>/` behind with no
    `payload.feature` and no `files_touched`, so `_feature_from` never finds it and
    `resume` refuses to cut a second feature. This writes the feature into the run's
    latest specify attempt (or an audited new one), then records each following phase
    whose artifact already exists as done, in pipeline order, stopping at the first
    one that is not safe to adopt. Graph is never adopted. Returns an `AdoptResult`:
    the commands it adopted, in order, plus where (if anywhere) it stopped short and
    why.

    A phase whose latest non-dry attempt is `blocked` is never silently overridden by
    an artifact merely existing on disk -- `blocked` means something (a clarify
    boundary, a certification gate) asked an operator a question, and adopting past it
    would answer that question without anyone actually answering it. `dkify auto
    reconcile` is the audited way to override a blocked verdict; adopt is not.

    Every check runs before the first write, so a typo adopts nothing.
    """
    if not reason.strip():
        raise PipelineError("adoption requires a non-empty reason")
    project_root = Path(project_root)
    ledger = Ledger(project_root)
    parent = ledger.load(run_id)
    if parent is None or parent.get("command") not in ("dk-auto", "dk.auto"):
        raise PipelineError(f"no dk-auto pipeline run {run_id}")
    _refuse_if_live(ledger, run_id)
    feature = _adoptable_feature(project_root, feature_dir)
    existing = _feature_from(ledger, run_id)
    if existing and existing != feature:
        raise PipelineError(f"run {run_id} already has feature {existing}; refusing to adopt {feature}")
    phases = load_pipeline(project_root).phases
    done = _completed(ledger, run_id)
    now = utc_now()
    adopted: list[str] = []
    artifacts: dict[str, str] = {}
    stopped_at: str | None = None
    stop_reason: str | None = None
    for phase in phases:
        if phase.command in done and existing == feature:
            continue
        if phase.command in _ADOPTABLE:
            attempt = _latest_attempt(ledger, run_id, phase.command)
            if attempt is not None and attempt.get("outcome") == "blocked":
                stopped_at = phase.command
                stop_reason = f"its last attempt is blocked ({detail(attempt) or 'no detail recorded'})"
                break
        artifact, why_not = _adoptable_artifact(project_root, ledger, run_id, feature, phase.command)
        if artifact is None:
            if why_not:
                stopped_at = phase.command
                stop_reason = why_not
            break
        _record_adoption(project_root, ledger, run_id, phase.command, feature, artifact,
                         reason=reason, actor=actor, now=now)
        adopted.append(phase.command)
        artifacts[phase.command] = artifact.relative_to(project_root).as_posix()
    if adopted:
        _commit_pipeline_artifacts(project_root, phase=f"{', '.join(adopted)} (adopted)", run_id=None,
                                   pipeline_id=run_id, feature=feature, reported=list(artifacts.values()),
                                   commands=tuple(adopted))
        # The run's feature is now known; say so on the parent, which `auto status` reads
        # for its header (#350).
        parent = ledger.load(run_id) or parent
        if not parent.get("feature"):
            from dkify.execution.worker import retained_run
            record = retained_run(parent)
            record.feature = feature
            ledger.save(record, export=False)
        ledger.repair_projections(apply=True)
    return AdoptResult(adopted, stopped_at=stopped_at, reason=stop_reason, artifacts=artifacts)


def verdict_label(record: dict) -> str | None:
    """`adopted` or `reconciled` when an operator's verdict stands on this attempt (#350).

    Entries written before `action` was recorded are reconciliations: adopt always
    wrote its action, reconcile did not.
    """
    marks = (record.get("result") or {}).get("reconciliations") or []
    if not marks:
        return None
    return "adopted" if marks[-1].get("action") == "adopt" else "reconciled"


def _completed_detail(ledger: Ledger, run_id: str, command: str) -> str:
    """Why resume skips a completed phase, in the words `auto status` uses."""
    label = verdict_label(_latest_attempt(ledger, run_id, command) or {})
    return f"already completed in this run ({label} by an operator)" if label else "already completed in this run"


def _latest_attempt(ledger: Ledger, run_id: str, command: str) -> dict | None:
    """The most recent non-dry attempt at `command` under `run_id`, or None."""
    attempts = [ledger.load(row["run_id"]) or row for row in ledger.matching(ledger.children(run_id), command)
                if not row.get("dry_run")]
    return attempts[-1] if attempts else None


def _adoptable_feature(project_root: Path, feature_dir: str) -> str:
    """The feature name, once `feature_dir` is proven to be a real directory
    directly under `.dk/specs/` with a spec.md in it."""
    specs = Path(os.path.normpath(project_root / ".dk" / "specs"))
    raw = Path(feature_dir)
    if raw.is_absolute():
        candidate = raw
    elif len(raw.parts) > 1:
        candidate = project_root / raw
    else:
        candidate = specs / raw
    candidate = Path(os.path.normpath(candidate))
    if candidate.parent != specs:
        raise PipelineError(f"{feature_dir} is not a feature directory directly under .dk/specs/")
    name = candidate.name
    # Same rules as the memory writer: a valid name, and no symlink anywhere between
    # the file and the project root.
    spec = feature_file(project_root, name, "spec.md")
    if spec is None:
        raise PipelineError(
            f"{feature_dir} is a symlink or not a valid feature name; adopt a real directory under .dk/specs/")
    if not spec.parent.is_dir():
        raise PipelineError(f"no feature directory .dk/specs/{name}; check the name. Nothing was adopted.")
    if not spec.is_file():
        raise PipelineError(f".dk/specs/{name} has no spec.md; write it before adopting")
    text = spec.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise PipelineError(f".dk/specs/{name}/spec.md is empty; write the spec before adopting")
    if _is_stub_spec(text):
        raise PipelineError(
            f".dk/specs/{name}/spec.md is still the stub create-new-feature.sh generated; "
            "write the spec before adopting")
    return name


#: The header `create-new-feature.sh:~123` writes as the first line of the stub
#: spec.md it generates, before the agent (or the operator) has touched the file.
_STUB_HEADER = re.compile(r"^# Feature: ")


def _is_stub_spec(text: str) -> bool:
    """True only for the untouched stub `create-new-feature.sh:~120-135` writes: first
    non-blank line `# Feature: <name>`, last non-blank line the `*Generated by dk on`
    trailer. A spec.md merely existing is not proof `/dk-specify` ran -- the script
    writes this stub before the agent (or anyone) does anything, so an interrupted
    specify leaves exactly this behind (#244 finding 1). A hand-written spec that
    happens to skip `## ` sections -- plain `#` sub-headings, a bare bullet list -- is
    a real spec, not a stub, and must not be refused as one; only the exact
    header/trailer shape create-new-feature.sh writes counts (#244 follow-up). Callers
    check empty/whitespace-only separately, so an empty file is not "the stub" here."""
    non_blank = [line.strip() for line in text.splitlines() if line.strip()]
    if not non_blank:
        return False
    return bool(_STUB_HEADER.match(non_blank[0])) and bool(_STUB_TRAILER.match(non_blank[-1]))


def _adoptable_artifact(project_root: Path, ledger: Ledger, run_id: str,
                        feature: str, command: str) -> tuple[Path | None, str | None]:
    """The artifact that lets `command` count as done, and None to stop adopting.

    The second element explains why adoption stopped, for the operator -- except for
    `command` not in `_ADOPTABLE` (graph and beyond), which is not a problem to report;
    it is where adoption always, by design, runs out of phases it may adopt.
    """
    if command not in _ADOPTABLE:
        return None, None
    name = _PHASE_ARTIFACT[command.removeprefix("dk-")]
    path = feature_file(project_root, feature, name)
    if path is None or not path.is_file():
        return None, f"required {name} is missing"
    if command == "dk-clarify":
        # spec.md existing proves specify, not clarify. Require the section clarify
        # maintains, and never paper over a boundary clarify left open.
        pending = unresolved(ledger, run_id)
        if pending is not None:
            return None, f"clarify boundary unresolved ({detail(pending) or 'no detail recorded'})"
        if not _CLARIFICATIONS.search(path.read_text(encoding="utf-8", errors="replace")):
            return None, "spec.md has no ## Clarifications section"
    return path, None


def _record_adoption(project_root: Path, ledger: Ledger, run_id: str, command: str,
                     feature: str, artifact: Path, *, reason: str, actor: str, now) -> None:
    """Mark the latest `command` attempt done, or create an audited adopted one.

    Written the way `reconcile_phase` writes: `upsert_payload`, with the verdict
    appended to `result.reconciliations`. The caller repairs projections once.

    `now` is the single instant used for every timestamp this call writes -- the new
    attempt's `started_at` included -- so an adopted attempt can never show a
    `started_at` later than its own `ended_at` (#244 finding 3).
    """
    from dkify.store.runs import upsert_payload
    stamp = now.isoformat()
    attempts = [ledger.load(row["run_id"]) or row for row in ledger.matching(ledger.children(run_id), command)
                if not row.get("dry_run")]
    if attempts:
        record = attempts[-1]
    else:
        record = Run(run_id=make_run_id(command), command=command, kind="phase",
                     parent_run_id=run_id, started_at=now).to_dict()
    rel = artifact.relative_to(project_root).as_posix()
    result = dict(record.get("result") or {})
    # Set only what a real attempt did not already report, so `auto status` can tell
    # an adopted phase from one an agent actually ran (#244 finding 6). An attempt that
    # exists DID start an agent; it is never described as one that did not (#350).
    result.setdefault("reported_outcome", "adopted")
    result.setdefault("summary", (
        f"Adopted by an operator over attempt {record['run_id']}, which started but recorded no result: {reason}"
        if attempts else f"Adopted by an operator; no agent process ran: {reason}"))
    payload = result.get("payload")
    result["payload"] = {**(payload if isinstance(payload, dict) else {}), "feature": feature}
    result["artifacts"] = list(dict.fromkeys([*(result.get("artifacts") or []), rel]))
    result["reconciliations"] = [*(result.get("reconciliations") or []), {
        "actor": actor, "at": stamp, "reason": reason, "outcome": "done", "action": "adopt",
        "artifact": rel, "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
    }]
    record["result"] = result
    record["outcome"] = "done"
    record["ended_at"] = record.get("ended_at") or stamp
    upsert_payload(project_root, record, source="adopt")


#: Pipeline-owned files outside a feature directory that phases edit and do not always
#: report (#351): plan adds principle tags to `.dk/tags.yaml`. Always a candidate.
_PIPELINE_SHARED_FILES = (".dk/tags.yaml",)
#: Pipeline files outside a feature directory that are staged only for the phase that
#: writes them: the graph phase's output (always passed for dk-graph, reported or not).
_PIPELINE_REPORTED_FILES = (".dk/graph/graph.json",)


def _checkpoint_paths(project_root: Path, feature: str | None, reported, commands=()) -> list[str]:
    """What a checkpoint may stage: each phase's own artifact (`_PHASE_ARTIFACT`: spec.md,
    plan.md, tasks.md in the feature directory; graph.json for the graph phase), reported
    or not; each FILE the phase reported inside its feature directory (the memory files
    `project_memory` wrote are reported there too); and `.dk/tags.yaml`. Nothing else.

    Never a directory, and never a reported path outside those: an agent that reports
    `src/app.py` or `src` must not get a user's uncommitted work committed under a
    "dk-auto: checkpoint" message, and neither must a `.dk/plans/` note (#351, #415).
    """
    root = Path(project_root).resolve()
    scope = f".dk/specs/{feature}/" if feature and feature_file(project_root, feature, "spec.md") else None
    candidates = []
    for command in commands:
        # Protected whether or not the agent listed it: an unreported plan.md is still
        # the plan (#415 review round 2).
        name = _PHASE_ARTIFACT.get(str(command).removeprefix("dk-"))
        if command == "dk-graph":
            candidates.extend(_PIPELINE_REPORTED_FILES)
        elif name and scope:
            candidates.append(scope + name)
    for raw in reported:
        path = Path(str(raw))
        try:
            rel = (path.resolve() if path.is_absolute() else (root / path).resolve()).relative_to(root)
        except (OSError, ValueError):
            continue   # outside the project: not a pipeline artifact
        posix = rel.as_posix()
        if (root / rel).is_dir():
            continue
        if (scope and posix.startswith(scope)) or posix in _PIPELINE_REPORTED_FILES:
            candidates.append(posix)
    candidates.extend(_PIPELINE_SHARED_FILES)
    return list(dict.fromkeys(candidates))


def _commit_pipeline_artifacts(project_root: Path, *, phase: str, run_id: str | None,
                               pipeline_id: str, feature: str | None, reported=(),
                               commands=()) -> None:
    """Commit what a phase produced, so a later task rollback can never erase it.

    A phase (dk-specify/clarify/plan/tasks/graph) writes load-bearing planning output —
    spec.md, plan.md, tasks.md, graph.json, memory context — that nothing else in the
    pipeline commits. A later red task's rollback is scoped to that task's own files, so
    committing here means it can never be the thing that erases the feature's plan.

    Only the exact files `_checkpoint_paths` names that git would add: `ls-files` drops
    what does not exist or is ignored, because one pathspec git does not know
    (`.dk/graph/` before the graph phase) failed every checkpoint commit before it (#351).
    A failure — git missing included — never fails the phase, but it is reported: a
    safety net that is silently absent is not one.
    """
    root = Path(project_root)
    try:
        if gitops._git(root, "rev-parse", "--is-inside-work-tree", check=False).returncode != 0:
            return   # not a repository: there is no rollback to protect against
        candidates = _checkpoint_paths(root, feature, reported, commands)
        listed = gitops._git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                             "--", *candidates).stdout
        # Exact names only: a pathspec git reads as a directory must not widen the set.
        files = sorted({p for p in listed.split("\0") if p} & set(candidates))
        gitops.commit(
            root,
            f"dk-auto: checkpoint {phase} artifacts\n\n"
            f"Pipeline: {pipeline_id}\n" + (f"Phase run: {run_id}\n" if run_id else "") + "\n"
            + attribution.trailer(root),
            author=attribution.identity(root),
            # The user's own committer when git has one, as implement and swarm do; the
            # project's identity only where git has none (a CI runner), where every
            # checkpoint used to fail (#415 CI, review round 2).
            committer=attribution.name_email(root) if gitops.git_identity_ok(root) else None,
            paths=files,
        )
    except Exception as exc:
        import sys
        # The last line is git's reason; the first is only the command line.
        lines = [line for line in str(exc).strip().splitlines() if line.strip()]
        why = (lines[-1] if lines else type(exc).__name__)[:200]
        try:
            sys.stderr.write(f"dkify auto: warning: checkpoint after {phase} was not committed: {why}\n")
        except (OSError, ValueError):
            pass


def _refresh_stale_graph(project_root: Path, *, pipeline_id: str, feature: str | None) -> bool:
    """Rebuild `.dk/graph/graph.json` if a later phase staled it, and commit it. Returns rebuilt.

    The graph phase runs before `dk-analyze`, so a `--fix` re-loop that edits tasks.md
    structurally leaves the graph describing the old file — and every planner refuses a
    stale graph. Committed through the same checkpoint that committed tasks.md, so the
    two land together in history. No graph at all is left alone: that is the graph
    phase's job, not certification's.
    """
    from dkify.graph import build_graph, load_graph, save_graph, staleness

    try:
        graph = load_graph(project_root)
        if graph is None or not staleness(project_root, graph):
            return False
        save_graph(project_root, build_graph(project_root))
    except (OSError, UnicodeDecodeError, ValueError):
        # An unreadable input stays stale and every planner says so; certification
        # reports its own problems with the same files.
        return False
    _commit_pipeline_artifacts(project_root, phase="dk-graph (refreshed)", run_id=None,
                               pipeline_id=pipeline_id, feature=feature, commands=("dk-graph",))
    return True


def _raised_attempt(ledger: Ledger, parent_id: str, command: str, agent: str,
                    before: set, exc: Exception) -> Run:
    """The record of an attempt whose invocation raised, closed as `model_error`.

    The real invoker closes its own record before re-raising; one that raised before it
    wrote anything gets a record here, so the attempt is never missing from the ledger.
    """
    from dkify.execution.worker import retained_run
    from dkify.runtime.agent_process import describe
    fresh = [row for row in ledger.matching(ledger.children(parent_id), command)
             if row.get("run_id") not in before]
    record = (ledger.load(fresh[-1]["run_id"]) or fresh[-1]) if fresh else None
    run = retained_run(record) if record else Run(
        run_id=make_run_id(command, agent), command=command, parent_run_id=parent_id,
        agent=agent, started_at=utc_now())
    if run.ended_at is None or run.outcome == "no_result":
        run.outcome = "model_error"
        run.error = run.error or describe(exc)
        run.ended_at = run.ended_at or utc_now()
    ledger.save(run)
    return run


def run_pipeline(project_root: Path, *, agent: str, model: str | None = None,
                 budget_usd: float | None = None, **kwargs) -> tuple[str, list[PhaseOutcome]]:
    """Walk the pipeline, recording each phase as it goes.

    `invoke` is injectable so the runner can be tested without a binary. It defaults to
    the real headless invoker.

    #349: no way out of here leaves the pipeline open. SIGTERM and SIGHUP are raised as
    `Interrupted`, the way SIGINT raises KeyboardInterrupt, so they unwind like any
    error; and whatever escapes closes the parent record with an outcome, `ended_at` and
    the reason before it is re-raised. The reported run died from a signal with its
    parent still `no_result`/`ended_at=null`, which `auto status` then offered to resume
    while the orphaned agent was still writing.
    """
    from dkify.runtime.agent_process import Interrupted, interrupts, shielded
    state: dict = {}
    # The close runs INSIDE `interrupts()`, so the handlers stay ours until it is done,
    # and all of it — load, rebuild, save — under `shielded()`: a second signal can
    # neither kill the process nor skip the close (Bugbot on #363). A second signal that
    # lands before the shield is up raises here instead; the close is idempotent, so it
    # simply runs again.
    from dkify.pipeline import liveness
    with interrupts():
        try:
            return _run_pipeline(project_root, agent=agent, model=model, budget_usd=budget_usd,
                                 state=state, **kwargs)
        except BaseException as exc:
            if state.get("parent_id") and not state.get("closed"):
                while True:
                    try:
                        with shielded():
                            _close_stopped_pipeline(Ledger(project_root), state, agent=agent,
                                                    model=model, budget_usd=budget_usd, exc=exc)
                        break
                    except (KeyboardInterrupt, Interrupted):
                        continue
            raise
        finally:
            # Held until the parent is closed, whichever way: `auto status` reads a
            # released lock with no `ended_at` as a pipeline that died (#344).
            liveness.release(state.pop("lock", None))
            liveness.release(state.pop("tree_lock", None))


def _close_stopped_pipeline(ledger: Ledger, state: dict, *, agent: str, model: str | None,
                            budget_usd: float | None, exc: BaseException) -> None:
    """Give a pipeline that stopped early a terminal record: outcome, end, and why."""
    from dkify.runtime.agent_process import describe, is_interrupt
    parent_id = state["parent_id"]
    outcome = "interrupted" if is_interrupt(exc) else "failed"
    reason = describe(exc)
    try:
        # Written whatever the record says already: this process owns the attempt that
        # stopped, and a resume's stop must replace the first run's (Bugbot on #363).
        # The caller skips this once the pipeline has closed itself.
        record = ledger.load(parent_id) or {}
        from dkify.execution.worker import retained_run
        parent = retained_run(record) if record else Run(
            run_id=parent_id, command="dk-auto", agent=agent, model_alias=model,
            budget_usd=budget_usd, started_at=utc_now())
        outcomes: list[PhaseOutcome] = state.get("outcomes") or []
        phases = [{"command": o.phase.command, "run_id": o.run_id, "status": o.status,
                   "detail": o.detail, "model": o.model} for o in outcomes]
        current = state.get("current")
        if current is not None and all(o.phase is not current for o in outcomes):
            phases.append({"command": current.command, "run_id": None, "status": outcome,
                           "detail": reason, "model": ""})
        parent.outcome = outcome
        parent.error = reason
        parent.ended_at = utc_now()
        parent.feature = parent.feature or state.get("feature")
        parent.blockers = [*parent.blockers, f"{current.command if current else 'dk-auto'}: {reason}"]
        parent.result = {**parent.result, "phases": phases}
        ledger.save(parent)
    except Exception as failure:  # never mask why the pipeline stopped
        exc.add_note(f"dkify auto: could not close pipeline run {parent_id}: {failure}")


def _own_resumed(ledger: Ledger, parent_id: str, state: dict) -> None:
    """Take over a resumed parent as its first phase starts: reopen it, and from here on a
    stop records this resume's reason over the earlier run's (Bugbot on #363).

    Published to the close path before the reopen is written, so a signal during the
    write still closes it; never before the resume's refusals have all passed, so a
    refused resume leaves the parent exactly as it was.
    """
    from dkify.execution.worker import retained_run
    state["parent_id"] = parent_id
    reopened = retained_run(ledger.load(parent_id) or {"run_id": parent_id, "command": "dk-auto"})
    reopened.ended_at = None
    reopened.outcome = "no_result"
    reopened.error = None
    ledger.save(reopened)


def _run_pipeline(
    project_root: Path,
    *,
    agent: str,
    brief: str = "",
    model: str | None = None,
    answer: str = "",
    budget_usd: float | None = None,
    resume_run_id: str | None = None,
    dry_run: bool = False,
    decisions: str | None = None,
    invoke: Callable | None = None,
    on_phase: Callable[[Phase, str], None] | None = None,
    on_outcome: Callable[[PhaseOutcome], None] | None = None,
    state: dict,
) -> tuple[str, list[PhaseOutcome]]:
    from dkify.runtime.invoke import run_headless
    from dkify.agents.runtime import UnsupportedInvocation
    from dkify.agents.models import UnknownAlias

    invoke = invoke or run_headless
    pipeline = load_pipeline(project_root)

    # Planning is a pure query. It allocates no identity and creates no durable state.
    if dry_run:
        return "", [PhaseOutcome(phase, None, "skipped", "dry run") for phase in pipeline.phases]

    ledger = Ledger(project_root)
    from dkify.pipeline import liveness

    # Before anything is read: exactly one walk per working tree, held until the parent
    # is closed (released with the run's own lock in `run_pipeline`).
    parent_id = resume_run_id or make_run_id("dk-auto", agent)
    state["tree_lock"] = _hold_worktree(ledger, parent_id)

    saved = None
    if resume_run_id:
        record = ledger.load(resume_run_id)
        if record is None:
            raise PipelineError(f"no run {resume_run_id} in {ledger.root}")
        if not ledger.matching([record], "dk-auto"):
            raise PipelineError("Only dk-auto runs can be resumed as a pipeline")
        parent_id = resume_run_id
        # One process walks a run at a time (#344). Taken before anything is read for the
        # walk, so a second resume, or a resume of a run still going, starts nothing.
        try:
            state["lock"] = liveness.acquire(ledger.run_dir(parent_id), parent_id)
        except liveness.RunIsLive as exc:
            raise PipelineError(f"{exc}; `dkify auto status {parent_id}` shows where it is") from None
        record = ledger.load(resume_run_id) or record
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
        # NOT owned yet: every refusal below (a bad --answer, unacknowledged specify
        # work, a missing brief) must leave a closed parent exactly as it was. The resume
        # takes the parent over only when it starts its first phase (`_own_resumed`).
    else:
        state["lock"] = liveness.acquire(ledger.run_dir(parent_id), parent_id)
        # Owned before it is written: a signal in the snapshot, git probe or input write
        # below must still close it (Bugbot on #363).
        state["parent_id"] = parent_id
        parent = Run(
            run_id=parent_id,
            command="dk-auto",
            kind="command",
            agent=agent,
            model_alias=model,
            budget_usd=budget_usd,
            started_at=utc_now(),
            dry_run=False,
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
    # `--ask/--no-ask` is for the run, resumes included, until a resume says otherwise.
    if decisions:
        retained["decisions"] = decisions
    run_decisions = retained.get("decisions")
    from dkify.config import decisions_mode
    project_decisions = decisions_mode(project_root)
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
    state.update(outcomes=outcomes, feature=feature)

    def finished(outcome: PhaseOutcome) -> None:
        outcomes.append(outcome)
        if on_outcome:
            on_outcome(outcome)

    for phase in pipeline.phases:
        state["current"] = phase
        if phase.command in already:
            finished(PhaseOutcome(phase, None, "skipped", _completed_detail(ledger, parent_id, phase.command)))
            continue
        if phase.guard == "feature_absent" and feature:
            # The guard that stops a resume from cutting a second feature branch.
            finished(PhaseOutcome(phase, None, "skipped", f"feature {feature} already exists"))
            continue

        if phase.command == "dk-specify" and resume_run_id and not feature:
            uncertain = any(r.get("command") == "dk-specify" and not r.get("dry_run")
                            for r in ledger.children(parent_id))
            before = (saved or {}).get("before_specify")
            if uncertain and (before is None or before != snapshot):
                raise PipelineError(
                    "Specify has unacknowledged prior work; no new specify process was started. "
                    "To keep the feature it created, write its spec.md, then run "
                    f"`dkify auto adopt {parent_id} --feature .dk/specs/<dir> --reason '<why>'` "
                    "and resume. Otherwise preserve its branch, feature and result for reconciliation."
                )

        if on_phase:
            on_phase(phase, "start")

        arguments = phase.arguments or (brief if phase.command == "dk-specify" else (feature or ""))
        if resume_run_id and phase.command == "dk-specify" and not arguments.strip():
            raise PipelineError(
                "This run has no retained specify brief. Resume with --brief <original brief or file>; "
                "inspect and preserve any existing feature branch before retrying."
            )

        pending = unresolved(ledger, parent_id) if phase.command == "dk-clarify" else None
        spec_path = feature_file(project_root, feature, "spec.md")
        before_spec = spec_path.read_bytes() if spec_path and spec_path.exists() else None
        invoke_context = {}
        mode = run_decisions or phase.decisions or project_decisions
        if phase.command == "dk-clarify":
            invoke_context["body"] = clarify_body(project_root, pending, answer, mode)

        if resume_run_id and not state.get("parent_id"):
            _own_resumed(ledger, parent_id, state)

        attempts = phase.max_retries + 1 if phase.on_fail == "retry" else 1
        loops = max(1, phase.max_loops if phase.loop_until else 1)
        outcome: PhaseOutcome | None = None

        for _loop in range(loops):
            # A re-loop that cannot change anything only doubles the spend: the second and
            # later `no_high` iterations ask analyze to apply its fixes. The final
            # certification phase re-certifies what --fix edits.
            loop_arguments = arguments
            if _loop and phase.loop_until == "no_high" and "--fix" not in arguments.split():
                loop_arguments = f"{arguments} --fix".strip()
            for attempt in range(attempts):
                before = {row["run_id"] for row in ledger.children(parent_id)}
                try:
                    completed = invoke(
                        agent,
                        phase.command,
                        project_root=project_root,
                        arguments=loop_arguments,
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
                              result={"reported_outcome": "blocked", "summary": "Phase preflight refused; no agent process started."})
                    ledger.save(run)
                except Exception as exc:
                    # #349: an attempt that raised is a failed attempt, recorded as one, and
                    # `on_fail` decides what happens next — a retry included — instead of
                    # the whole pipeline dying with it.
                    completed = None
                    run = _raised_attempt(ledger, parent_id, phase.command, agent, before, exc)
                if phase.command == "dk-clarify":
                    # Who was asked to answer, on the attempt's own record (#243); saved
                    # with the phase's closing write below.
                    run.result["decisions"] = mode
                if pending and run.outcome == "done":
                    payload = getattr(getattr(completed, "result", None), "payload", None) or run.result.get("payload") or {}
                    changed = bool(spec_path and spec_path.exists() and spec_path.read_bytes() != before_spec)
                    if not (type(payload.get("questions_resolved")) is int
                            and payload["questions_resolved"] > 0
                            and isinstance(payload.get("resolved_blockers"), list)
                            and pending["run_id"] in payload["resolved_blockers"] and changed):
                        run.outcome = "blocked"
                        run.result["reported_outcome"] = "blocked"
                        run.blockers = [("Prior clarification boundary remains unresolved: " + detail(pending))
                                        if detail(pending) else
                                        (f"Prior clarification attempt {pending['run_id']} ended with no result "
                                         "and asked no question; reconcile it with `dkify auto reconcile "
                                         f"--phase dk-clarify --attempt {pending['run_id']}`.")]
                        run.result["summary"] = "Recovery requires a recorded answer and changed spec, not a zero-question review."
                        ledger.save(run)
                    else:
                        # Written only by the parent AFTER checking the spec change. The
                        # model cannot supply this top-level validation through payload.
                        run.result["clarification_validation"] = {"resolved_run_id": pending["run_id"]}
                        ledger.save(run)
                if run.outcome in ("done", "done_with_findings", "blocked"):
                    status = run.outcome
                    if run.outcome != "blocked" and phase.loop_until == "no_high":
                        # dk.findings.v1. An absent or malformed report is UNMET, never a
                        # pass; the agent's own `done_with_findings` is gated the same way.
                        from dkify.pipeline.findings import evaluate_no_high
                        payload = (getattr(getattr(completed, "result", None), "payload", None)
                                   or (run.result or {}).get("payload"))
                        verdict = evaluate_no_high(payload, root=project_root, feature=feature)
                        run.result["loop_until"] = {"condition": "no_high", "met": verdict.met,
                                                    "reason": verdict.reason,
                                                    "findings": list(verdict.findings)}
                        if verdict.met:
                            status = run.outcome = "done_with_findings" if verdict.findings else "done"
                        elif _loop + 1 >= loops:
                            status = run.outcome = "blocked"
                            run.blockers = [*run.blockers, verdict.reason]
                        else:
                            # NOT a success outcome: if the process dies before the next
                            # loop saves its row, this is the latest analyze row, and resume
                            # must re-run analyze rather than read it as completed.
                            # `gate_failed` is on the wire enum and means what happened.
                            status, run.outcome = "failed", "gate_failed"
                            run.result["loop_until"]["retrying"] = True
                            run.error = verdict.reason
                        ledger.save(run)
                    outcome = PhaseOutcome(phase, run.run_id, status,
                                           detail(run.to_dict()), run.model_id or run.model_alias or "",
                                           run.cost_actual_usd)
                    if status != "failed":
                        break
                outcome = PhaseOutcome(
                    phase, run.run_id, "failed",
                    run.error or run.outcome, run.model_id or run.model_alias or "",
                    run.cost_actual_usd,
                )
                if phase.command == "dk-specify" and (
                    gitops.current_branch(project_root) != snapshot["branch"]
                    or sorted(p.name for p in (project_root / ".dk/specs").glob("*") if p.is_dir())
                    != snapshot["features"]
                ):
                    outcome.status = "blocked"
                    outcome.detail = (
                        "Specify left unacknowledged branch/feature work. To keep it: "
                        f"dkify auto adopt {parent_id} --feature .dk/specs/<dir> --reason '<why>'"
                    )
                    break
                if attempt + 1 < attempts:
                    continue
            if outcome and outcome.status in ("done", "done_with_findings", "blocked"):
                break

        assert outcome is not None
        outcomes.append(outcome)
        if on_phase:
            on_phase(phase, outcome.status)

        # SEV-1 guard: commit the pipeline artifacts a phase produced (specs/graph/memory)
        # so a later red-gate rollback's scoped clean can never destroy them. dk-auto
        # phases generate load-bearing planning output that nothing else commits; without
        # this, a fixture-deleted tree (git clean) lost feature 002's entire spec/plan.

        if feature is None:
            feature = state["feature"] = _feature_from(ledger, parent_id)

        if phase.command == "dk-tasks" and outcome.status == "done":
            from dkify.pipeline.refinement import certify_refinement, RefinementRequired
            try:
                if not feature:
                    raise RefinementRequired("Task phase reported success without feature artifacts")
                certify_refinement(project_root, feature, parent_run_id=parent_id)
            except RefinementRequired as exc:
                outcome.status = "blocked"
                outcome.detail = str(exc)
                run.outcome = "blocked"
                run.result["reported_outcome"] = "blocked"
                run.blockers = [str(exc)]
        if on_outcome:
            # After the tasks certificate, which can still turn a done phase blocked.
            on_outcome(outcome)

        memory_paths = project_memory(project_root, feature, parent_id, phase.command, run.run_id,
                       outcome.status, detail(unresolved(ledger, parent_id)) if phase.command == "dk-clarify" and outcome.status == "blocked" else outcome.detail,
                       # `done_with_findings` is a success everywhere else in this file — it
                       # commits artifacts (line above), pops the retained answer (below), and
                       # counts toward certification. Spelling only `done` here made it the one
                       # status that resolved a boundary in the ledger while leaving
                       # `memory/blockers.md` and `spec.md` claiming it was still pending, so the
                       # markdown contradicted the run record and no command could clear it.
                       pending["run_id"] if pending and outcome.status in ("done", "done_with_findings") else None)
        run.files_touched = list(dict.fromkeys([*run.files_touched, *memory_paths]))
        run.result["artifacts"] = list(dict.fromkeys([*(run.result.get("artifacts") or []), *memory_paths]))
        ledger.save(run)
        if outcome.status in ("done", "done_with_findings"):
            _commit_pipeline_artifacts(project_root, phase=phase.command, run_id=run.run_id,
                                       pipeline_id=parent_id, feature=feature,
                                       reported=[*run.files_touched, *(run.result.get("artifacts") or [])],
                                       # Its own artifact, reported or not; for the graph
                                       # phase a fresh graph is never stale, so nothing
                                       # else would commit it (Bugbot on #415).
                                       commands=(phase.command,))
        if pending and outcome.status in ("done", "done_with_findings"):
            retained.pop("clarification_answer", None)
            _atomic_write(input_path, json.dumps(retained))
            answer = ""

        if outcome.status == "blocked" or (outcome.status == "failed" and phase.on_fail == "abort"):
            break

    # Certification is a real final phase because graph/analyze may have repaired the
    # artifacts after the first tasks-time certificate.
    if feature and all(o.status in ("done", "done_with_findings", "skipped") for o in outcomes):
        from dkify.pipeline.refinement import certify_refinement, RefinementRequired
        _refresh_stale_graph(project_root, pipeline_id=parent_id, feature=feature)
        try:
            certify_refinement(project_root, feature, parent_run_id=parent_id)
        except RefinementRequired as exc:
            finished(PhaseOutcome(Phase("dk-refinement-certify"), None, "blocked", str(exc)))

    # Close the parent. Written last AND at start, so a killed pipeline still has a row
    # saying what was attempted.
    parent_record = ledger.load(parent_id) or {}
    parent = Run(
        run_id=parent_id,
        command="dk-auto",
        kind="command",
        agent=agent,
        model_alias=model,
        budget_usd=budget_usd,
        feature=feature,
        started_at=utc_now() if not parent_record.get("started_at") else None,
        ended_at=utc_now(),
        dry_run=False,
        outcome=("done_with_findings" if any(o.status == "done_with_findings" for o in outcomes)
                 and all(o.status in ("done", "done_with_findings", "skipped") for o in outcomes)
                 else "done" if all(o.status in ("done", "skipped") for o in outcomes)
                 else "blocked"),
        blockers=[o.detail or f"{o.phase.command}: {o.status}" for o in outcomes if o.status in ("failed", "blocked")],
        result={**(parent_record.get("result") or {}), "phases": [
            {"command": o.phase.command, "run_id": o.run_id, "status": o.status, "detail": o.detail, "model": o.model}
            for o in outcomes]},
    )
    children = [ledger.load(row["run_id"]) or row for row in ledger.children(parent_id)]
    parent.turns = sum(int(child.get("turns") or 0) for child in children) or None
    parent.cost_estimate_usd = sum(float(child.get("cost_estimate_usd") or 0) for child in children) or None
    parent.cost_actual_usd = sum(float(child.get("cost_actual_usd") or 0) for child in children) or None
    # All five counts under the pre-existing `None → 0` rule (FR-006); changing that rule is
    # a tracked follow-up, not this feature.
    token_fields = ("prompt", "completion", "thinking", "cache_read", "cache_write")
    token_totals = {
        key: sum(int((child.get("tokens") or {}).get(key) or 0) for child in children)
        for key in token_fields
    }
    if any(token_totals.values()):
        parent.tokens = TokenUsage(**token_totals)
    # A parent spans several sessions, so no single compaction list is true of it.
    parent.compactions = None
    parent.extensions = list({
        json.dumps(stamp, sort_keys=True): stamp
        for child in children for stamp in child.get("extensions") or []
    }.values())
    parent.files_touched = list(dict.fromkeys(
        path for child in children for path in child.get("files_touched") or []
    ))
    parent.result["artifacts"] = list(dict.fromkeys(
        path for child in children
        for path in ((child.get("result") or {}).get("artifacts") or [])
    ))
    if parent_record.get("started_at"):
        from datetime import datetime

        parent.started_at = datetime.fromisoformat(parent_record["started_at"])
    # The terminal write and the `closed` mark are one step as far as a signal can tell
    # (Bugbot on #363): a signal between them would send the stop path over a finished
    # `done`/`blocked` parent and rewrite it `interrupted`, which `auto status` then
    # offers to resume. A signal before the shield is up still finds the parent open and
    # closes it as stopped; one during the write is ignored, as in every closing write.
    from dkify.runtime.agent_process import shielded
    with shielded():
        ledger.save(parent)
        state["closed"] = True

    return parent_id, outcomes
