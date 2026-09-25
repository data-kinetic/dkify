"""Escalation chain — retry coordinator wrapping `executor.execute_task`.

Walks `escalation_chain.<kind>` cheap→premium on retryable failures, honors
[FAMLY] (skips chain entries sharing reviewer family), and links each prior
attempt's `Run.superseded_by` to the next attempt's run_id.

Reviewer escalation is OUT OF SCOPE — the chain is implementer-only,
validated at config load.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from dkd import retry_policy
from dkd.agent.executor import ExecuteResult, execute_task, patch_ledger_error
from dkd.config import DistributorConfig
from dkd.registry import RegistryError
from dkd.router import resolve_reviewer
from dkd.tasks import Task
from dkd.telemetry.recorder import open_recorder
from dkd.telemetry.schema import PriorAttemptSummary


def _summarize_attempt(
    idx: int, result: ExecuteResult, between: AttemptReset | None = None
) -> PriorAttemptSummary:
    """Distill an ExecuteResult into the feedback the next attempt sees.

    Reviewer score, nits, and raw_response_id are intentionally excluded —
    only blockers survive (per FR-013, D from clarify session). `between` is what
    happened to the attempt's work before the next one: its diff, whether the tree was
    really reset, and the ref its work was kept at.
    Top error pattern comes from the loop's streak detector when the prior
    attempt halted via stuck_loop or model_error.
    """
    blockers: tuple[str, ...] = ()
    if result.run.reviewer is not None:
        blockers = tuple(result.run.reviewer.blockers)
    return PriorAttemptSummary(
        attempt_index=idx,
        alias=result.run.model.alias,
        outcome=result.outcome,
        blockers=blockers,
        top_error_pattern=retry_policy.top_error_pattern(result.outcome),
        diff=(between.diff or None) if between else None,
        tree_reset=between.reset if between else None,
        reset_note=between.note if between else None,
        snapshot_ref=between.ref if between else None,
        unreverted=between.unreverted if between else (),
    )

# Which outcomes retry, and where the chain goes next, are the shared policy's
# (`dkd.retry_policy`, which the dkify engine loads too). Re-exported under the names
# this module always had.
_RETRYABLE_OUTCOMES = retry_policy.RETRYABLE_OUTCOMES
escalation_targets = retry_policy.escalation_targets


@dataclass(frozen=True)
class EscalationResult:
    final: ExecuteResult            # the last attempt's result
    attempts: tuple[ExecuteResult, ...] = field(default_factory=tuple)
    exhausted: bool = False
    skipped_aliases: tuple[str, ...] = ()  # chain entries skipped for [FAMLY]
    #: Why escalation stopped short of trying another model, when it did.
    stopped_reason: str | None = None


def _family(config: DistributorConfig, alias: str) -> str | None:
    """`alias`'s reviewer family; `KeyError` (drop the target) when it does not resolve."""
    try:
        return config.registry.get(alias).family
    except RegistryError as exc:
        raise KeyError(alias) from exc


def _replace_marker(task: Task, alias: str) -> Task:
    """Return a copy of `task` with `model_marker=alias`. Used to force the
    next attempt to a specific chain alias without touching tasks.md. `replace`, so
    fields added to Task later (kind_source) survive the copy."""
    return replace(task, model_marker=alias)


def run_with_escalation(
    *,
    task: Task,
    config: DistributorConfig,
    repo_root: Path,
    runs_dir: Path,
    feature: str,
    allow_self_review: bool = False,
    do_commit: bool = True,
    principles_path: Path | None = None,
    budget=None,
    gate_root=None,
    escalate: bool = True,
    escalate_to: str | None = None,
    pinned: bool = False,
) -> EscalationResult:
    """Execute `task`. On retryable failure, retry on the row's `[fallback:]` lane, then
    walk `escalation_chain.<kind>` — one rung at a time, never down (#414) — until success,
    exhaustion, or a non-retryable outcome.

    `pinned` (`--force-model`) and `escalate=False` (`--no-escalate`) make it one attempt;
    `escalate_to` (`--escalate-to`) replaces the fallback and the chain with that one lane.

    Each successful retry updates each prior attempt's `Run.superseded_by`
    file in `runs_dir/<prior_run_id>.json` so the audit trail is reachable
    from telemetry alone.

    Every retry starts from the TASK's pre-state, captured once before attempt 1: the
    previous attempt's diff is saved (to `runs_dir/<run_id>.attempt.diff` and into the
    next prompt, beside the reviewer's blockers) and the tree is reset. A task in its own
    worktree (`gate_root` set and different from `repo_root`) is reset fully; in place,
    the reset only touches what the task itself created or modified — see
    `dkd.git.rollback.reset_to_task_state`.
    """
    from dkd.budget import Budget
    from dkd.git.rollback import capture_task_state
    from dkd.score import load_default_prices
    budget = budget or Budget(config.policy.budget_usd_per_run, load_default_prices(repo_root))
    chain = list(config.escalation_chain.get(task.kind, ()))
    attempts: list[ExecuteResult] = []
    current_task = task
    isolated = gate_root is not None and Path(gate_root).resolve() != Path(repo_root).resolve()
    # Telemetry and routing evidence live in the MAIN checkout, never a task worktree.
    main_root = Path(gate_root) if gate_root is not None else repo_root
    between: dict[str, AttemptReset] = {}

    # Determine the reviewer family up front (used to skip chain entries
    # sharing it). If reviewer resolution fails, escalation cannot proceed
    # — fall through to the single execute_task call which will surface
    # the error in its own telemetry.
    reviewer_family: str | None = None
    try:
        # Resolve reviewer based on the *original* task — even if the task's
        # marker is replaced for retries, the reviewer choice doesn't escalate.
        # (Reviewer chain is reserved for v2 per D010.)
        from dkd.router import resolve_for_project as resolve_impl

        impl_decision = resolve_impl(task, config, main_root)
        rev = resolve_reviewer(
            task, impl_decision, config, allow_self_review=allow_self_review
        )
        reviewer_family = config.registry.get(rev.alias).family
    except RegistryError:
        reviewer_family = None  # downstream call will surface a clearer error

    # The task's own pre-state: every retry is reset to THIS, not to the last attempt's.
    try:
        from dkify.graph.build import declared_paths
        declared = tuple(declared_paths(task.description or ""))
    except ImportError:
        declared = ()
    task_state = capture_task_state(repo_root, declared=declared)

    # Run the first attempt as-is (honors any explicit [model:...] marker).
    first = execute_task(
        task=current_task,
        config=config,
        repo_root=repo_root,
        runs_dir=runs_dir,
        feature=feature,
        allow_self_review=allow_self_review,
        do_commit=do_commit,
        principles_path=principles_path,
        budget=budget,
        gate_root=gate_root,
    )
    attempts.append(first)
    if first.outcome == "done" or first.outcome not in _RETRYABLE_OUTCOMES:
        return EscalationResult(final=first, attempts=tuple(attempts))
    if pinned or not escalate:
        return EscalationResult(
            final=first, attempts=tuple(attempts), exhausted=True,
            stopped_reason=("--force-model pins this run; an operator override never "
                            "escalates") if pinned else "--no-escalate: one attempt per task")

    # Build the retry queue: the fallback, then the chain entries above it — honoring
    # [FAMLY], and never below the alias just used.
    used_alias = first.impl_decision.alias
    targets, stopped_reason = retry_targets(task, config, chain, used_alias,
                                            escalate_to=escalate_to)
    queue, skipped, stopped_reason = retry_policy.plan_queue(
        targets, used_alias=used_alias, kind=task.kind, reviewer_family=reviewer_family,
        family_of=lambda alias: _family(config, alias), stopped_reason=stopped_reason)

    for next_alias in queue:
        prior = attempts[-1]
        next_task = _replace_marker(task, next_alias)
        attempt_num = len(attempts) + 1
        prior_ids = tuple(a.run_id for a in attempts)
        if task_state is not None:
            between[prior.run_id] = _reset_between_attempts(
                repo_root, task_state, runs_dir=runs_dir, run_id=prior.run_id,
                feature=feature, isolated=isolated, main_root=main_root)
        # 003: build prior_attempts for the next attempt's user prompt.
        prior_attempts = tuple(
            _summarize_attempt(idx + 1, a, between.get(a.run_id))
            for idx, a in enumerate(attempts)
        )
        result = execute_task(
            task=next_task,
            config=config,
            repo_root=repo_root,
            runs_dir=runs_dir,
            feature=feature,
            allow_self_review=allow_self_review,
            do_commit=do_commit,
            principles_path=principles_path,
            budget=budget,
            gate_root=gate_root,
            escalation_attempt=attempt_num,
            total_attempts=attempt_num,
            prior_attempts=prior_attempts,
            prior_run_ids=prior_ids,
        )
        attempts.append(result)

        # Link prior -> this attempt's run_id and bump prior.escalation_attempt.
        _patch_superseded_by(
            runs_dir,
            prior_run_id=prior.run_id,
            superseded_by=result.run_id,
        )

        if result.outcome == "done" or result.outcome not in _RETRYABLE_OUTCOMES:
            return EscalationResult(
                final=result,
                attempts=tuple(attempts),
                skipped_aliases=tuple(skipped),
            )

    # Chain exhausted — final attempt's outcome is preserved as-is, but we
    # report `exhausted=True` so downstream code (CLI) can surface it clearly.
    final = attempts[-1]
    return EscalationResult(
        final=final,
        attempts=tuple(attempts),
        exhausted=True,
        skipped_aliases=tuple(skipped),
        stopped_reason=stopped_reason,
    )


def _rank(alias: str) -> int | None:
    from dkd.lanes import rank

    return rank(alias)


def retry_targets(task: Task, config: DistributorConfig, chain, used_alias: str, *,
                  escalate_to: str | None = None) -> tuple[list[str], str | None]:
    """Where a failed `task` retries, in order, and why nowhere when nowhere (#414).

    `--escalate-to` alone when given. Else the row's `[fallback:]` lane first — when it is
    above the lane that failed — then the chain's entries above it; without a usable
    fallback, the chain's entries above the lane that failed. One rung at a time, never
    down: where both ranks are known, every target is strictly above the one before."""
    def named(alias: str, what: str) -> tuple[str | None, str | None]:
        try:
            target = config.registry.get(alias).alias
        except RegistryError as exc:
            return None, f"{what} {alias!r} cannot be used: {exc}"
        own, theirs = _rank(used_alias), _rank(target)
        if target == used_alias or (own is not None and theirs is not None and theirs <= own):
            return None, f"{what} {target!r} is not above {used_alias!r}; escalation never steps down"
        return target, None

    if escalate_to:
        target, why = named(escalate_to, "--escalate-to")
        return ([target], None) if target else ([], why)
    if task.fallback_marker:
        target, why = named(task.fallback_marker, "[fallback:]")
        if target:
            if target in chain:
                rest, _ = escalation_targets(chain, target, task.kind)
            else:
                rest, _ = retry_policy.first_above(chain, target, task.kind, _rank)
            return [target, *retry_policy.never_down(rest, target, _rank)], None
        if "never steps down" not in (why or ""):
            return [], why  # named but unusable: say so, never guess another lane
    targets, reason = escalation_targets(chain, used_alias, task.kind)
    return retry_policy.never_down(targets, used_alias, _rank), reason


@dataclass(frozen=True)
class AttemptReset:
    """What happened to one finished attempt's work before the next attempt ran."""

    diff: str
    reset: bool            # the tree really is back at the task's pre-state
    note: str | None       # why not, when it is not
    ref: str | None        # where the work was kept (`refs/dkd/attempts/<run_id>`)
    #: Files the reset left alone although they changed (pre-existing, in place).
    unreverted: tuple[str, ...] = ()


#: The engine's rejection text promises retention; after a reset the retained copy is the
#: attempt ref, not the tree, so the record is corrected to say where it really is.
_RETAINED_TEXT = "rejected work retained for `dkify implement recover`"


def _reset_between_attempts(
    repo_root: Path, state, *, runs_dir: Path, run_id: str, feature: str, isolated: bool,
    main_root: Path,
) -> AttemptReset:
    """Keep the finished attempt's work, diff it, then reset to the task's pre-state.

    1. `snapshot_attempt` commits the work to `refs/dkd/attempts/<run_id>`.
    2. `attempt_diff` diffs that against the pre-task snapshot (also written to
       `<run_id>.attempt.diff` beside the telemetry) for the next prompt.
    3. `reset_to_task_state` resets; a refusal is reported, never raised, and the next
       prompt says the tree was NOT reset.
    4. The attempt's record (telemetry summary, ledger) says where its work now is.
    """
    from dkd.git.rollback import (
        attempt_diff,
        reset_to_task_state,
        snapshot_attempt,
        unreverted_after_reset,
    )

    snap = snapshot_attempt(repo_root, state, run_id)
    diff = attempt_diff(repo_root, state, snap.tree if snap else None)
    if diff:
        try:
            runs_dir.mkdir(parents=True, exist_ok=True)
            (runs_dir / f"{run_id}.attempt.diff").write_text(diff, encoding="utf-8")
        except OSError:
            pass
    keep: set[str] = set()
    try:
        keep.add(runs_dir.resolve().relative_to(Path(repo_root).resolve()).as_posix() + "/")
    except ValueError:
        pass  # telemetry outside this tree (a worktree task) needs no protecting here
    note = reset_to_task_state(repo_root, state, feature=feature, isolated=isolated, keep=keep)
    reset = note is None
    unreverted = tuple(unreverted_after_reset(repo_root, state)) if reset else ()
    if snap:
        where = f"work retained at {snap.ref}"
        if snap.skipped:
            where += (" (untracked file(s) over the D022 limits not snapshotted: "
                      + ", ".join(snap.skipped) + ")")
    elif reset:
        where = "work NOT retained (snapshot failed)"
    else:
        where = "work left in the tree (reset refused)"
    retained = f"{where}; the tree was {'reset' if reset else 'NOT reset'} for the next attempt"
    _patch_attempt_error(runs_dir, run_id, retained,
                         roots=tuple(dict.fromkeys([Path(repo_root), Path(main_root)])))
    with open_recorder(runs_dir, run_id) as rec:
        rec.event("retry_reset", isolated=isolated, performed=reset, note=note,
                  snapshot_ref=snap.ref if snap else None, diff_chars=len(diff))
    return AttemptReset(diff=diff, reset=reset, note=note, ref=snap.ref if snap else None,
                        unreverted=unreverted)


def _patch_attempt_error(runs_dir: Path, run_id: str, retained: str, *, roots) -> None:
    """Replace the engine's "retained for recover" claim with where the work really is."""
    import json

    def fixed(error: str | None) -> str:
        error = error or ""
        if _RETAINED_TEXT in error:
            return error.replace(_RETAINED_TEXT, "rejected " + retained)
        return (error + "; " if error else "") + retained

    summary_path = runs_dir / f"{run_id}.json"
    if summary_path.is_file():
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            data["error"] = fixed(data.get("error"))
            summary_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            pass
    for root in roots:
        patch_ledger_error(root, run_id, fixed)


def _patch_superseded_by(
    runs_dir: Path, *, prior_run_id: str, superseded_by: str
) -> None:
    """Update `<prior_run_id>.json` setting `superseded_by` and emit a
    transcript event so the linkage is reachable from forensics alone.

    Best-effort: if the prior file is missing or unreadable, we log to the
    new attempt's transcript via open_recorder and move on.
    """
    import json

    summary_path = runs_dir / f"{prior_run_id}.json"
    if summary_path.is_file():
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            data["superseded_by"] = superseded_by
            summary_path.write_text(
                json.dumps(data, indent=2),
                encoding="utf-8",
            )
        except (OSError, json.JSONDecodeError):
            pass

    with open_recorder(runs_dir, prior_run_id) as rec:
        rec.event(
            "superseded",
            superseded_by=superseded_by,
        )
