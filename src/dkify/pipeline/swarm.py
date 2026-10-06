"""Parallel implementation across worktrees.

WHAT THIS REPLACES, point by point.

  Wave planning was a keyword scan. The command told the agent to find schema tasks by
  searching descriptions for "schema", pull them forward, and read the rest of the
  ordering out of a PROSE paragraph. Now it comes from `dkify graph waves`, where a wave
  is tasks whose dependencies are satisfied AND which do not write the same files.

  The worker cap was 2, hardcoded in the prompt. It was 2 because the file-overlap check
  was a textual heuristic nobody trusted. The graph makes the check sound, so the cap
  becomes a configured number rather than a superstition.

  IPC was grepping `SWARM_RESULT:{...}` out of `/tmp/swarm-<name>.log`, with "mine the
  worktree branch's git log" as the fallback. Now each worker writes its own ledger
  record, and liveness comes from the process handle rather than a PID file.

  Pre-flight FORCE-COMMITTED the user's working tree — "Do NOT ask the user — just commit
  automatically." That is a destructive, unasked-for act on uncommitted work. Now it is a
  named stash, recorded in the ledger and restored on completion.

  Merge conflicts were resolved by the model — "resolve the conflict by combining both
  workers' changes", committed `--no-edit`. Now they are surfaced by default.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from dkify import attribution
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gates as gates_mod
from dkify.pipeline import gitops
from dkify.pipeline.escalation import (
    escalation_settings,
    escalation_warnings,
    implement_task_escalating,
)
from dkify.pipeline.implement import (
    _commit_blockers,
    mark_done,
    pending_tasks,
    record_unrecorded,
    register_attempt,
    settle_attempt,
)

#: Deliberately not 2. The old cap existed because the overlap check could not be
#: trusted; with the graph deciding, the limit is machine capacity.
DEFAULT_MAX_WORKERS = 4


@dataclass
class WorkerOutcome:
    task_id: str
    run_id: str | None
    status: str            # done | failed | merged | conflict
    branch: str | None = None
    detail: str = ""


@dataclass
class WaveOutcome:
    index: int
    workers: list[WorkerOutcome] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.conflicts and all(w.status in ("done", "merged") for w in self.workers)


def plan_waves(
    project_root: Path,
    *,
    feature: str | None = None,
    max_workers: int,
    stage_scoped: bool = False,
) -> list[list[str]]:
    """Ask the graph. Raises if it cannot answer, rather than guessing.

    A cycle means the task list contradicts itself; a stale graph means the plan would
    describe a tasks.md that no longer exists. Both used to be invisible.
    """
    from dkify.graph import load_graph, staleness

    graph = load_graph(project_root)
    if graph is None:
        raise RuntimeError("no dependency graph — run `dkify graph build` first")
    stale = staleness(project_root, graph)
    if stale:
        raise RuntimeError(
            f"the graph is stale ({', '.join(stale[:3])}) — run `dkify graph build` first"
        )
    errors = [d.message for d in graph.diagnostics if d.level == "error"]
    if errors:
        raise RuntimeError("invalid dependency graph: " + "; ".join(errors))
    if graph.cycles():
        raise RuntimeError("the dependency graph has a cycle; `dkify graph cycles` names it")

    waves = graph.waves(feature=feature, max_size=max_workers)
    plan = [[t.split("/")[-1] for t in wave] for wave in waves]
    if feature:
        # The graph knows tasks.md, not the ledger: a deferred or blocked task is still
        # `[ ]` there, so a swarm or dkd walk re-ran it (#427 review). Plan only what
        # `implement.task_view` calls runnable — the reading every other view shares.
        from dkify.pipeline.implement import task_view

        runnable = set(task_view(project_root, feature).runnable_ids)
        plan = [[t for t in wave if t in runnable] for wave in plan]
        plan = [wave for wave in plan if wave]

    if stage_scoped and feature:
        from dkify.pipeline.stage import read_stage_status

        status = read_stage_status(Path(project_root) / ".dk" / "specs" / feature)
        if status.exists:
            in_stage = set(status.tasks_for(status.current_stage))
            if in_stage:
                plan = [[t for t in wave if t in in_stage] for wave in plan]
                plan = [wave for wave in plan if wave]
    return plan


def _tick_merged(root: Path, feature: str, task_id: str) -> None:
    """Tick the row in `tasks.md`, the way `implement_task` does when its gates pass.

    WHY THIS EXISTS. `dk-implement` called `mark_done` and `dk-swarm` did not, so a swarm
    left every task it had merged still reading `[ ]`. The planner skips `[x]`, so the two
    disagreed about what was done and the checkpoint was the one being trusted: a resumed
    `--stage` run proposed re-executing tasks whose work was already merged, on top of that
    work. It is not a resume-only fault — a clean run ends the same way.

    Committed here, immediately, and scoped to `tasks.md` alone. Two reasons it cannot wait
    until the end: `run_swarm` stashes the caller's working tree on entry and restores it in
    a `finally`, so an uncommitted tick sitting in the tree meets that restore and can
    conflict with it; and a tick that is lost when a later wave fails would put the file back
    into exactly the disagreement this fixes.
    """
    path = root / ".dk" / "specs" / feature / "tasks.md"
    if not mark_done(root, feature, task_id):
        return
    gitops.commit(
        root,
        f"{task_id}: tick merged\n\n{attribution.trailer(root)}\n",
        author=attribution.identity(root),
        paths=[str(path)],
    )


def _mirror_worker(root: Path, worktree: Path, record: dict) -> None:
    """Copy one superseded escalation attempt from a lane's ledger into the main one,
    shaped like the lane's final record (a `worker`, with its worktree) — called from the
    lane's thread before its next attempt starts, so an interrupt leaves it recorded."""
    from dkify.store.runs import upsert_payload

    upsert_payload(root, {**record, "kind": "worker", "worktree": str(worktree)},
                   source="swarm-worker")
    for child in Ledger(worktree).children(record["run_id"]):
        loaded = Ledger(worktree).load(child["run_id"])
        if loaded is not None:
            upsert_payload(root, loaded, source="swarm-reviewer")


def run_swarm(
    project_root: Path,
    *,
    agent: str,
    feature: str,
    max_workers: int = DEFAULT_MAX_WORKERS,
    model: str | None = None,
    budget_usd: float | None = None,
    conflict_strategy: str = "surface",
    stage_scoped: bool = False,
    invoke: Callable | None = None,
    on_event: Callable[[str, str], None] | None = None,
    reviewer: str | None = None,
    allow_self_review: bool = False,
    no_review: bool = False,
    parent_run_id: str | None = None,
    escalate_to: str | None = None,
    no_escalate: bool = False,
) -> tuple[str, list[WaveOutcome]]:
    """Run each wave's tasks in isolated worktrees, then merge them back.

    `model` is `--force-model`; `escalate_to` / `no_escalate` are the other #414 flags."""
    from dkify.runtime.invoke import run_headless

    invoke = invoke or run_headless
    root = Path(project_root)
    from dkify.pipeline.refinement import require_refinement
    require_refinement(root, feature)
    ledger = Ledger(root)

    # [PARLL]. Was "Max 2 workers per wave" — a sentence inside a prompt, unreadable by
    # anything and unchangeable without editing the command body.
    from dkify.tags import load_tags
    from dkify.tags.budgets import max_workers as _cap

    tagfile = load_tags(root)
    # Named rather than inferred: this IS the dk-swarm path, so a PARLL budget scoped
    # to other commands must not clamp it and one scoped to this must.
    max_workers = _cap(tagfile, max_workers, command="dk-swarm")

    waves = plan_waves(root, feature=feature, max_workers=max_workers,
                       stage_scoped=stage_scoped)
    # #414: refuse lanes the agent cannot resolve before any worktree or agent exists.
    from dkify.pipeline.model_choice import preflight
    preflight(root, feature=feature, task_ids=[t for wave in waves for t in wave],
              agent=agent, force_model=model, escalate_to=escalate_to)
    # #424: `execution.worktree_setup`, read (and refused if malformed) before anything runs.
    from dkify.pipeline import worktree_setup
    setup = worktree_setup.settings(root)

    parent_id = make_run_id("dk-swarm", agent)
    ledger.save(Run(
        run_id=parent_id, command="dk-swarm", kind="command", agent=agent,
        parent_run_id=parent_run_id,
        feature=feature, model_alias=model, budget_usd=budget_usd, started_at=utc_now(),
    ))

    # Refuse missing tools before a worker can spend or write anything. [TESTE]
    unresolved = gates_mod.preflight(gates_mod.load_gates(root), root)
    if unresolved:
        detail = "gate_unavailable: " + "; ".join(unresolved)
        ledger.save(Run(
            run_id=parent_id, command="dk-swarm", kind="command", agent=agent,
            parent_run_id=parent_run_id,
            feature=feature, started_at=utc_now(), ended_at=utc_now(),
            outcome="gate_unavailable", error=detail,
        ))
        return parent_id, [WaveOutcome(index=1, workers=[
            WorkerOutcome(t, None, "gate_unavailable", detail=detail)
            for t in (waves[0] if waves else [])
        ])]
    descriptions = dict(pending_tasks(root, feature))
    escalation = escalation_settings(root, escalate_to=escalate_to, no_escalate=no_escalate)
    for warning in escalation_warnings(root, escalation):
        if on_event:
            on_event("warn", warning)

    # Pre-flight: SET ASIDE, do not commit. Recorded in the ledger so that a process which
    # dies before restoring leaves a trail pointing at the stash rather than an
    # unexplained missing working tree.
    stash = gitops.stash_working_tree(root, f"dkify swarm pre-flight {parent_id}")
    if stash and on_event:
        on_event("stash", f"working tree set aside: {stash.message}")

    outcomes: list[WaveOutcome] = []
    registered: dict[str, Path] = {}  # task -> its lane's registration, until its record lands
    try:
        for index, wave in enumerate(waves, 1):
            if on_event:
                on_event("wave", f"{index}/{len(waves)}: {', '.join(wave)}")
            outcome = WaveOutcome(index=index)

            # A wave is, by construction, a set of tasks the graph proved independent: no two
            # write the same file. That proof is the whole reason to compute waves — and it
            # bought nothing while this loop ran them one at a time. `--max-workers` capped the
            # SIZE of a wave and then the wave executed serially, so 96 tasks in 33 waves cost
            # the same as 96 sequential tasks, plus worktree and merge-commit overhead. `swarm`
            # was strictly worse than `implement`.
            #
            # Three phases, and the split is load-bearing:
            #
            #   1. worktrees, SERIALLY — `git worktree add` writes shared metadata under
            #      .git/worktrees and takes repository locks; concurrent adds race.
            #   2. the agents, IN PARALLEL — the only slow part, and the only part already
            #      isolated, since each works inside its own checkout.
            #   3. integration, SERIALLY and in wave order — ledger upserts, `git merge` into
            #      the root, tasks.md ticks and worktree removal all touch shared state. Two
            #      concurrent merges into one branch is the corruption this file refuses to
            #      resolve when it happens between tasks; it must not be introduced between
            #      threads. Wave order, not completion order, so a run is reproducible.
            prepared: list[tuple[str, str, Path]] = []
            for task_id in wave:
                branch = f"dkify/wt/{parent_id}-{task_id}"
                wt_path = root / ".dk" / "runs" / parent_id / "worktrees" / task_id
                # DKOSPLAT-102: on record BEFORE the worktree exists or a lane starts.
                registered[task_id] = register_attempt(
                    root, parent_run_id=parent_id, agent=agent, feature=feature,
                    task_id=task_id, worktree=wt_path, branch=branch, kind="worker")
                try:
                    gitops.worktree_add(root, wt_path, branch)
                except gitops.GitError as exc:
                    settle_attempt(registered.pop(task_id))  # no worktree: nothing to recover
                    outcome.workers.append(
                        WorkerOutcome(task_id, None, "failed", detail=str(exc))
                    )
                    continue
                prepared.append((task_id, branch, wt_path))

            def _work(task_id: str, branch: str, wt_path: Path):
                """One engine owns task outcomes, gates, review, scoped rollback and commits.

                Failed workers remain addressable: infrastructure failure never removes an
                uncommitted checkout, and blocked work never merges as success. An exception
                is returned rather than raised so one worker cannot take down the wave.

                The worktree setup (#424) runs here, in the lane, so lanes set up in
                parallel. A failed setup is the lane's environment failure: no agent runs.
                """
                try:
                    if setup is not None:
                        prepared = worktree_setup.run_in_worktree(
                            root, wt_path, setup, run_id=parent_id, task_id=task_id)
                        if not prepared.ok:
                            return worktree_setup.record_failure(
                                root, prepared, agent=agent, feature=feature,
                                task_id=task_id, parent_run_id=parent_id, worktree=wt_path,
                                branch=branch, kind="worker"), None
                    # Escalation happens INSIDE the lane: every attempt runs in this
                    # lane's worktree, so lanes escalate independently of each other.
                    return implement_task_escalating(
                        wt_path, agent=agent, feature=feature, task_id=task_id,
                        settings=escalation,
                        mirror=lambda record: _mirror_worker(root, wt_path, record),
                        description=descriptions.get(task_id, ""), model=model,
                        budget_usd=budget_usd, parent_run_id=parent_id, invoke=invoke,
                        gate_root=root, reviewer=reviewer,
                        allow_self_review=allow_self_review, no_review=no_review,
                        # Swarm owns the ticks (#384): `_tick_merged` ticks the row on
                        # the target after the merge, as dkd's wave bookkeeping does.
                        tick=False,
                    ), None
                except Exception as exc:  # noqa: BLE001 — surfaced per task, never swallowed
                    return None, exc

            results: dict[str, tuple] = {}
            lanes = max(1, min(max_workers, len(prepared)))
            if lanes == 1 or len(prepared) == 1:
                # No pool for a single task: one worker in a ThreadPoolExecutor buys nothing
                # and makes a stack trace harder to read.
                for task_id, branch, wt_path in prepared:
                    results[task_id] = _work(task_id, branch, wt_path)
            else:
                if on_event:
                    on_event("dispatch", f"{len(prepared)} task(s) across {lanes} lane(s)")
                from dkify.runtime import agent_process
                pool = ThreadPoolExecutor(max_workers=lanes, thread_name_prefix=f"dkify-w{index}")
                try:
                    futures = {pool.submit(_work, t, b, w): t for t, b, w in prepared}
                    try:
                        for future in as_completed(futures):
                            results[futures[future]] = future.result()
                    except BaseException:
                        # Only this thread gets the Ctrl-C; the lanes' agents run in their
                        # own sessions and never see it. Stop them now, before the
                        # shutdown-wait, or it blocks until every agent finishes on its own
                        # (#349 fix round 1).
                        agent_process.terminate_all()
                        raise
                finally:
                    # Lift the start-block only once the lanes have drained: a second
                    # Ctrl-C that aborts this wait escapes BEFORE release(), so a lane
                    # still queued or escalating cannot start an agent the stop refused.
                    pool.shutdown(wait=True)
                    agent_process.release()

            for task_id, branch, wt_path in prepared:
                result, failure = results[task_id]
                if failure is not None:
                    outcome.workers.append(WorkerOutcome(
                        task_id, None, "failed",
                        detail=f"{type(failure).__name__}: {failure}; worktree retained: {wt_path}"
                    ))
                    continue
                if result.cause == "environment":
                    # #424: a failed worktree setup wrote its blocker to the TARGET's
                    # blockers.md. Committed now, like a tick, and for the same reason: an
                    # uncommitted write there meets the pre-flight stash restore below.
                    _commit_blockers(root, feature, task_id, result.run_id)
                record = Ledger(wt_path).load(result.run_id) if result.run_id else None
                if record is not None:
                    from dkify.store.runs import upsert_payload
                    # Preserve the worker's full envelope and outcome in the parent store.
                    record["kind"] = "worker"
                    record["worktree"] = str(wt_path)
                    # Where `dkify implement recover` finds the lane's retained work (#362),
                    # merged over any attempt the engine saved before a rollback (#259).
                    record["result"] = record.get("result") or {}
                    record["result"]["recovery"] = {
                        **(record["result"].get("recovery") or {}),
                        "branch": branch, "worktree": str(wt_path),
                    }
                    upsert_payload(root, record, source="swarm-worker")
                    for child in Ledger(wt_path).children(result.run_id):
                        child_record = Ledger(wt_path).load(child["run_id"])
                        if child_record is not None:
                            upsert_payload(root, child_record, source="swarm-reviewer")
                if result.run_id and ledger.load(result.run_id) is not None:
                    settle_attempt(registered.pop(task_id))  # its own record names the worktree
                if result.status == "done" and result.commit_sha is None:
                    # An approved `done` with nothing to commit — a row already satisfied
                    # (#310) or an `[intent:verify]` row. The lane ran with tick=False, so
                    # there is no lane commit to merge; the engine's verdict is the landing.
                    # Tick it on the target like a merged lane, and drop the empty worktree.
                    _tick_merged(root, feature, task_id)
                    gitops.worktree_remove(root, wt_path, force=True)
                    outcome.workers.append(WorkerOutcome(
                        task_id, result.run_id, "merged", branch,
                        "landed with no changes to merge"))
                    continue
                if result.status != "done" or result.commit_sha is None:
                    status = result.status if result.status in (
                        "deferred", "gate_unavailable", "reviewer_unavailable", "reviewer_rejected"
                    ) else "failed"
                    detail = f"{result.status}: {result.detail}; worktree retained: {wt_path}"
                    outcome.workers.append(WorkerOutcome(task_id, result.run_id, status, branch, detail))
                    continue

                # tasks.md is the target's, never the lane's (#384). Every lane of a wave
                # branches from one tip, so a lane that ticks its own row — the agent can,
                # whatever `tick=False` told the engine — carries a copy of tasks.md that
                # conflicts with the next lane's. The lane's copy is left out of the merge
                # and swarm ticks the row itself below, in a tasks.md-only commit.
                ok, conflicted = gitops.merge(
                    root, branch,
                    f"Swarm: merge {task_id} (wave {index})\n\nRun-Id: {parent_id}\n\n"
                    + attribution.trailer(root),
                    keep_ours=(f".dk/specs/{feature}/tasks.md",),
                    identity=attribution.name_email(root),
                )
                if ok:
                    _tick_merged(root, feature, task_id)
                    gitops.worktree_remove(root, wt_path, force=False)
                    outcome.workers.append(WorkerOutcome(task_id, result.run_id, "merged", branch))
                else:
                    # SURFACED, not resolved. An LLM merge of two concurrent edits to one
                    # file, unreviewed and committed --no-edit, is how the old command
                    # handled this.
                    gitops.merge_abort(root)
                    outcome.conflicts.extend(conflicted)
                    outcome.workers.append(
                        WorkerOutcome(task_id, result.run_id, "conflict", branch,
                                      f"conflicts: {', '.join(conflicted)}")
                    )

            # A lane that returned without a record (it raised) still holds its registration:
            # its retained worktree gets the ledger child `recover` reads.
            record_unrecorded(root, parent_id, reason="the lane returned no record")
            outcomes.append(outcome)
            if not outcome.ok:
                if on_event:
                    on_event("halt", f"wave {index} did not complete cleanly")
                break
    except BaseException as exc:
        # DKOSPLAT-102: whatever stopped the swarm, every lane it had prepared gets a
        # child that names its worktree and branch.
        record_unrecorded(root, parent_id,
                          reason=f"{type(exc).__name__} before the lane was recorded")
        raise
    finally:
        try:
            gitops.restore_stash(root, stash)
            if stash and on_event:
                on_event("stash", "working tree restored")
        except gitops.GitError as exc:
            if on_event:
                on_event("warn", str(exc))

    ledger.save(Run(
        run_id=parent_id, command="dk-swarm", kind="command", agent=agent,
        parent_run_id=parent_run_id,
        feature=feature, started_at=utc_now(), ended_at=utc_now(),
        outcome=("done" if all(o.ok for o in outcomes) else
                 "conflict" if any(o.conflicts for o in outcomes) else "blocked"),
    ))
    return parent_id, outcomes
