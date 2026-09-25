"""Run a task in the CALLER's agent session instead of a subprocess. [TESTE] [NOLOG]

`headless` spawns the configured agent CLI per task. That is the only transport that works
in an ARC pod, for a non-Claude agent, or unattended — and it is the default everywhere.

It is also the wrong transport when the caller is *already* an agent session holding the
spec, the plan and the task list. There the subprocess starts cold: it re-reads ~100KB of
artifacts the caller has in context, cannot share the caller's prompt cache, and has no
lifecycle the caller can observe. Measured driving a 96-task feature: `/dk-stage`, the one
phase that was already a pure in-session skill, cost SECONDS, while comparable phases
spawning `claude -p` cost ~17 minutes — and one of them hung for 1h42m at 5.92s of CPU
without anything noticing, because a subprocess has no liveness contract.

WHY TWO PHASES, AND NOT A NULL INVOKER.

The tempting shortcut is to let the agent write the work and then run `implement_task` with
an invoker that does nothing. That silently breaks rollback. `implement_task` captures
`pre_untracked` / `pre_tracked` before the agent runs and treats them as pre-existing —
deliberately protected from the scoped rollback, because after the fact nothing distinguishes
a file the task wrote from one that had sat untracked for a year. (That guard exists because
an unrelated failing task once deleted an 8.6GB corpus.)

Work the agent did *before* calling dkify is indistinguishable from that. A failed gate would
report red and leave the work in the tree — precisely the half-state the envelope prevents.

So the snapshot has to be taken at the right instant, which is before the agent writes
anything, which is a separate call:

    begin_task()    snapshot pre-state, open the ledger run
    ... caller does the work, in its own session, uncommitted ...
    verify_task()   gates -> commit-on-green | scoped-rollback-on-red, tick, finalise

Everything after the snapshot is `implement_task`'s existing machinery, reached with
`pre_state` injected and an invoker that reports the work already present. No guarantee is
reimplemented here and none is relaxed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gitops

def _parse_stamp(value: str):
    """isoformat back to a datetime; the ledger stores datetimes, the snapshot stores text."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return utc_now()


def _stamp(value) -> str:
    """Ledger timestamps are datetimes; the snapshot is JSON. Normalise on the way out."""
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


SNAPSHOT_NAME = "interactive.json"
SCHEMA = "dk.interactive-task.v1"


class InteractiveError(RuntimeError):
    """The two-phase contract was not honoured."""


@dataclass
class Opened:
    run_id: str
    task_id: str
    feature: str
    description: str
    snapshot_path: Path


def snapshot_path(project_root: Path, run_id: str) -> Path:
    return Path(project_root) / ".dk" / "runs" / run_id / SNAPSHOT_NAME


def begin_task(project_root: Path, *, feature: str, task_id: str,
               agent: str = "claude", parent_run_id: str | None = None) -> Opened:
    """Snapshot the tree and open the ledger run. Call BEFORE writing anything.

    Refuses a task that is not a pending row in the verified sequence, using the same check
    `implement_task` makes, so interactive cannot reach a task headless would refuse.
    """
    from dkify.pipeline.implement import pending_tasks
    from dkify.pipeline.refinement import require_refinement

    root = Path(project_root)
    require_refinement(root, feature)
    canonical = dict(pending_tasks(root, feature))
    if task_id not in canonical:
        raise InteractiveError(
            f"{task_id} is not a pending row in the verified task sequence for {feature}"
        )

    opened_at = utc_now()
    run_id = make_run_id("dk-implement", agent)
    state: dict[str, Any] = {
        "schema": SCHEMA,
        "run_id": run_id,
        "feature": feature,
        "task_id": task_id,
        "agent": agent,
        "parent_run_id": parent_run_id,
        # isoformat, not the datetime: this file is JSON on disk and must survive a
        # round-trip through a process that did not create it.
        "opened_at": _stamp(utc_now()),
        "pre_sha": gitops.head_sha(root),
        "pre_untracked": sorted(gitops.untracked_files(root)),
        "pre_tracked": {k: list(v) for k, v in gitops.dirty_tracked_snapshot(root).items()},
    }
    # Fingerprints of the pre-existing untracked files, so `verify` counts an edit to one
    # as a change (the engine's content-based detector; see `implement_task`).
    from dkify.pipeline.implement import is_pipeline_path
    state["pre_content"] = gitops.content_fingerprints(
        root, [rel for rel in state["pre_untracked"] if not is_pipeline_path(rel)])
    path = snapshot_path(root, run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n")

    # Opened in the ledger immediately, so a session that dies mid-task leaves a `running`
    # row pointing at the snapshot rather than no trace at all.
    Ledger(root).save(Run(
        run_id=run_id, command="dk-implement", kind="task", agent=agent,
        parent_run_id=parent_run_id, feature=feature, task_id=task_id,
        started_at=opened_at, outcome="running",
        result={"transport": "interactive", "snapshot": str(path)},
    ))
    return Opened(run_id=run_id, task_id=task_id, feature=feature,
                  description=canonical[task_id], snapshot_path=path)


def load_snapshot(project_root: Path, run_id: str) -> dict:
    path = snapshot_path(Path(project_root), run_id)
    if not path.is_file():
        raise InteractiveError(
            f"no interactive snapshot for run {run_id} — `dkify implement begin` was not run, "
            "or was run in a different project"
        )
    state = json.loads(path.read_text())
    if state.get("schema") != SCHEMA:
        raise InteractiveError(f"snapshot for {run_id} is not {SCHEMA}")
    return state


RUNS_REL = "runs.jsonl"


def runs_log(project_root: Path, feature: str) -> Path:
    return Path(project_root) / ".dk" / "specs" / feature / RUNS_REL


def append_run_record(project_root: Path, feature: str, record: dict) -> Path:
    """One line per finished task, next to the spec, in git.

    The sqlite store stays authoritative — `resume`, `status` and the audit trail all read
    it, and that must not change or headless and interactive stop agreeing about what
    happened. But sqlite is opaque: it does not diff, does not show up in a PR, and does not
    survive a clone of the spec alone. Interactive mode is driven by a human watching a
    session, and the record of what ran belongs where the rest of the feature's evidence
    already lives.

    Append-only, one JSON object per line, so a concurrent writer cannot corrupt a previous
    record and a reviewer can read it with `tail`.
    """
    path = runs_log(Path(project_root), feature)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    return path


def verify_task(project_root: Path, *, run_id: str,
                artifacts: list[str] | None = None,
                note: str | None = None, **overrides):
    """Gate, commit or roll back, tick, finalise — against the snapshot `begin` took.

    Returns the same `TaskOutcome` the headless path returns, because it IS the headless
    path from the snapshot onwards.

    `artifacts` / `note` carry the caller's evidence. A task marked `[intent:verify]` produces
    a FINDING rather than a change, so `implement_task` requires `result.artifacts` or
    `result.payload` to be non-empty and rejects the task otherwise — a verify task that wrote
    nothing it can point at has not verified anything. Headless gets this from the agent's own
    result envelope; interactive has to be handed it, or every verify-intent task is rejected
    no matter what the caller actually established.
    """
    from dkify.pipeline.implement import implement_task

    root = Path(project_root)
    state = load_snapshot(root, run_id)

    # #230. The runs log is dkify's OWN append-only record, not the caller's work. `verify`
    # appends to it after every attempt — including a rejected one — so the previous task
    # leaves it dirty at `begin`, and a retried `verify` finds it changed since the snapshot.
    # Left in `pre_tracked`, that reads as "the user edited a file dkify was protecting" and
    # fails with a pre-existing-work conflict on a file nobody but dkify touched. It hit every
    # retry of a 44-task run. Only this one path is dropped: every other file dirty at
    # `begin` is still the user's, still excluded from the commit, still a conflict if it
    # moves. The log lives under PIPELINE_PATHS, so no scoped rollback ever erases it, and
    # the next green commit carries it — which is where its docstring says it belongs.
    own_log = f".dk/specs/{state['feature']}/{RUNS_REL}"
    pre_state = {**state, "pre_tracked": {
        rel: v for rel, v in (state.get("pre_tracked") or {}).items() if rel != own_log
    }}

    def _already_done(agent, command, *, project_root, **kwargs):
        """The work is in the tree; report it rather than producing it.

        `implement_task` needs a completed run to gate against. In interactive mode the
        caller already wrote the files, so this reports that fact in the shape the engine
        expects instead of invoking anything.
        """
        from dkify.runtime.invoke import Completed  # local: keeps the import graph honest
        from dkify.runtime.result import Artifact, Result

        # The SAME run id `begin` opened, not a fresh one. In headless mode the agent's run
        # IS the task's ledger row, so a new id here would finalise a second row and leave
        # the row `begin` opened stuck at `running` forever — a task that reads as still in
        # flight long after it committed. One interactive task, one row: opened `running`,
        # finalised `done`.
        child_id = state["run_id"]
        summary = note or "work produced in the calling agent's session"
        # EMPTY unless the caller supplied something. `implement_task` tests a verify task
        # with `bool(artifacts) or bool(payload)`, so seeding this with a constant like
        # {"transport": "interactive"} would make every [intent:verify] task pass while
        # having established nothing — the caller's evidence never consulted. Vacuous-green,
        # and the transport belongs in `result` where it is descriptive rather than in the
        # field that decides.
        payload = {"note": note} if note else {}
        # started_at is when `begin` OPENED the task, not when `verify` reached here. Stamping
        # both ends at verify time recorded every interactive task as taking 0 seconds, which
        # is not merely untidy: `dkify execute advise` reads these durations to decide between
        # swarm and implement, and a transport that always reports instant would win every
        # comparison it should sometimes lose.
        run = Run(
            run_id=child_id, command=command, kind="task",
            parent_run_id=kwargs.get("parent_run_id"), agent=agent,
            started_at=_parse_stamp(state["opened_at"]), ended_at=utc_now(), outcome="done",
            result={"transport": "interactive", "note": summary,
                    "artifacts": list(artifacts or []), "payload": payload},
        )
        Ledger(Path(project_root)).save(run)
        # `argv` is empty and says so: nothing was executed. A fabricated command line here
        # would put a process in the ledger that never ran.
        return Completed(
            run=run,
            result=Result(run_id=child_id, command=command, ok=True, outcome="done",
                          summary=summary,
                          artifacts=[Artifact(path=a) for a in (artifacts or [])],
                          payload=payload),
            argv=[],
        )

    # The reviewer is a separate agent and must actually run. `_already_done` would hand it
    # this task's own run and note, which is never a verdict, and the reviewer's save of that
    # run would overwrite this task's ledger row.
    from dkify.runtime.invoke import run_headless
    overrides.setdefault("review_invoke", run_headless)

    outcome = implement_task(
        root,
        agent=state.get("agent") or "claude",
        feature=state["feature"],
        task_id=state["task_id"],
        parent_run_id=state.get("parent_run_id"),
        run_id=run_id,
        invoke=_already_done,
        pre_state=pre_state,
        **overrides,
    )
    append_run_record(root, state["feature"], {
        "ts": _stamp(utc_now()),
        "run_id": run_id,
        "task_id": state["task_id"],
        "transport": "interactive",
        "outcome": outcome.status,
        "commit": outcome.commit_sha,
        "detail": outcome.detail or None,
    })
    return outcome


def open_runs(project_root: Path, feature: str | None = None) -> list[dict]:
    """Interactive runs that `begin` opened and `verify` has not closed.

    A run counts as open when the ledger still says `running` AND its snapshot is on disk.
    Both halves matter: the ledger alone would resurrect a run whose snapshot was cleaned up,
    and the snapshot alone would keep offering a task that already committed.
    """
    from dkify.ledger import Ledger

    root = Path(project_root)
    ledger = Ledger(root)
    out: list[dict] = []
    for row in ledger.index():
        if row.get("command") not in ("dk-implement", "dk.implement"):
            continue
        if row.get("outcome") != "running":
            continue
        if feature and row.get("feature") not in (None, feature):
            continue
        if not snapshot_path(root, row["run_id"]).is_file():
            continue
        try:
            out.append(load_snapshot(root, row["run_id"]))
        except InteractiveError:
            continue
    return out


def next_pending(project_root: Path, feature: str, *, stage_scoped: bool = True) -> str | None:
    """The task id `begin` should open next: first pending row, in the current stage.

    Stage order, not graph order. The graph answers "what MAY run now"; the stage plan answers
    "what are we shipping in this PR", and executing outside the current stage silently widens
    a PR that was sized deliberately.
    """
    from dkify.pipeline.implement import runnable_pending

    root = Path(project_root)
    # The ledger's reading, as `implement run`/`status` use it (#330): a deferred or blocked
    # task is never ticked, and offering it here would open work a plain run refuses.
    # A task whose declared dependency has not landed is not offered either (#335): `run`
    # would refuse it, and `begin` would snapshot a HEAD without the work it needs.
    from dkify.pipeline.implement import named_task_unmet

    runnable, _landed = runnable_pending(root, feature)
    pending = [t for t, _ in runnable if not named_task_unmet(root, feature, t)]
    if not pending:
        return None
    if stage_scoped:
        from dkify.pipeline.stage import read_stage_status

        status = read_stage_status(root / ".dk" / "specs" / feature)
        if status.exists:
            in_stage = set(status.tasks_for(status.current_stage))
            scoped = [t for t in pending if t in in_stage] if in_stage else []
            if scoped:
                return scoped[0]
    return pending[0]


def abandon_task(project_root: Path, run_id: str, *, reason: str | None = None) -> dict:
    """Close an open interactive run WITHOUT gating it, and discard its snapshot.

    `begin` opens a run; only `verify` closes one. So a begin that is never followed by a
    verify — the caller changed their mind, the session died, or `begin` was simply called
    twice and the first id lost — leaves a run `running` forever. `next` then refuses to open
    anything, and there is no verb that can clear it. That is a deadlock reachable by a typo.

    This does NOT touch the working tree. Whatever the caller wrote stays exactly where it is:
    deciding it is rubbish is a separate judgement from deciding the run is over, and this
    command is not entitled to make it.
    """
    from dkify.ledger import Ledger

    root = Path(project_root)
    state = load_snapshot(root, run_id)
    ledger = Ledger(root)
    record = ledger.load(run_id) or {}
    ledger.save(Run(
        run_id=run_id, command="dk-implement", kind="task",
        agent=state.get("agent") or "claude", feature=state.get("feature"),
        task_id=state.get("task_id"), parent_run_id=state.get("parent_run_id"),
        started_at=_parse_stamp(state["opened_at"]), ended_at=utc_now(),
        outcome="abandoned",
        error=reason or "abandoned by the operator; the working tree was left untouched",
        result={**(record.get("result") or {}), "transport": "interactive",
                "abandoned": True},
    ))
    snapshot_path(root, run_id).unlink(missing_ok=True)
    return state
