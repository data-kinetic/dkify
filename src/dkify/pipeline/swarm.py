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

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.implement import mark_done
from dkify.pipeline import gates as gates_mod
from dkify.pipeline import gitops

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
    if graph.cycles():
        raise RuntimeError("the dependency graph has a cycle; `dkify graph cycles` names it")

    waves = graph.waves(feature=feature, max_size=max_workers)
    plan = [[t.split("/")[-1] for t in wave] for wave in waves]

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

    WHY THIS EXISTS. `dk.implement` called `mark_done` and `dk.swarm` did not, so a swarm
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
        f"{task_id}: tick merged\n",
        author="Dkify by Data Kinetic <dkify@datakinetic.com>",
        paths=[str(path)],
    )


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
) -> tuple[str, list[WaveOutcome]]:
    """Run each wave's tasks in isolated worktrees, then merge them back."""
    from dkify.runtime.invoke import run_headless

    invoke = invoke or run_headless
    root = Path(project_root)
    ledger = Ledger(root)

    # [PARLL]. Was "Max 2 workers per wave" — a sentence inside a prompt, unreadable by
    # anything and unchangeable without editing the command body.
    from dkify.tags import load_tags
    from dkify.tags.budgets import max_workers as _cap

    tagfile = load_tags(root)
    max_workers = _cap(tagfile, max_workers)

    waves = plan_waves(root, feature=feature, max_workers=max_workers,
                       stage_scoped=stage_scoped)

    parent_id = make_run_id("dk.swarm", agent)
    ledger.save(Run(
        run_id=parent_id, command="dk.swarm", kind="command", agent=agent,
        feature=feature, model_alias=model, budget_usd=budget_usd, started_at=utc_now(),
    ))

    # Pre-flight: SET ASIDE, do not commit. Recorded in the ledger so that a process which
    # dies before restoring leaves a trail pointing at the stash rather than an
    # unexplained missing working tree.
    stash = gitops.stash_working_tree(root, f"dkify swarm pre-flight {parent_id}")
    if stash and on_event:
        on_event("stash", f"working tree set aside: {stash.message}")

    outcomes: list[WaveOutcome] = []
    try:
        for index, wave in enumerate(waves, 1):
            if on_event:
                on_event("wave", f"{index}/{len(waves)}: {', '.join(wave)}")
            outcome = WaveOutcome(index=index)

            for task_id in wave:
                branch = f"dkify/wt/{parent_id}-{task_id}"
                wt_path = root / ".dk" / "runs" / parent_id / "worktrees" / task_id
                try:
                    gitops.worktree_add(root, wt_path, branch)
                except gitops.GitError as exc:
                    outcome.workers.append(
                        WorkerOutcome(task_id, None, "failed", detail=str(exc))
                    )
                    continue

                completed = invoke(
                    agent, "dk.implement",
                    project_root=wt_path,
                    arguments=f"{feature} {task_id}",
                    model=model, budget_usd=budget_usd, parent_run_id=parent_id,
                )
                run = completed.run
                run.kind = "worker"
                run.task_id = task_id
                run.feature = feature
                run.worktree = str(wt_path)
                ledger.save(run)

                if run.outcome not in ("done", "blocked"):
                    outcome.workers.append(
                        WorkerOutcome(task_id, run.run_id, "failed", branch,
                                      run.error or run.outcome)
                    )
                    gitops.worktree_remove(root, wt_path)
                    continue

                # ISSUE #38: verify the worker's work in the worktree before it is allowed
                # to land. A worker is *expected* to verify itself, but nothing checked
                # that it did, and the merge happened regardless. Run the project's gates
                # here, in the worktree, before commit. Pass the main checkout's venv
                # through as DK_VENV and on PATH so a gitignored venv (which a fresh
                # worktree lacks) resolves instead of every gate exiting 127.
                venv = root / ".dk" / ".venv"
                gate_env = dict(os.environ)
                if venv.is_dir():
                    gate_env["DK_VENV"] = str(venv)
                    gate_env["PATH"] = f"{venv / 'bin'}:{gate_env.get('PATH', '')}"
                gate_specs = gates_mod.load_gates(wt_path)
                gate_results = (
                    gates_mod.run_all(gate_specs, wt_path, env=gate_env)
                    if gate_specs else []
                )
                run.gates = gate_results
                if gate_specs and not gates_mod.passed(gate_specs, gate_results):
                    failed = next((r for r in gate_results if r.exit_code != 0), None)
                    detail = (
                        f"gate_failed: {failed.name}: exit {failed.exit_code}"
                        if failed else "gates failed"
                    )
                    if failed is not None and failed.exit_code == gates_mod.EXIT_NOT_FOUND:
                        # Distinguish "the check never ran" (tool missing) from a red gate.
                        detail += " — tool not found (gate never ran; check DK_VENV/PATH)"
                    run.outcome = "gate_failed"
                    run.error = detail
                    ledger.save(run)
                    outcome.workers.append(
                        WorkerOutcome(task_id, run.run_id, "failed", branch, detail)
                    )
                    gitops.worktree_remove(root, wt_path)
                    continue

                # A worker that produced no changes commits nothing (commit -> None).
                # Treat it as failed rather than merging an empty branch as "merged" —
                # that no-op "merged" is exactly the B001/B002 hole.
                sha = gitops.commit(
                    wt_path,
                    f"{task_id}: swarm worker\n\nRun-Id: {run.run_id}\n",
                    author="Dkify by Data Kinetic <dkify@datakinetic.com>",
                )
                run.commit_sha = sha
                if sha is None:
                    run.outcome = "no_result"
                    run.error = "worker produced no changes (no commit sha)"
                    ledger.save(run)
                    outcome.workers.append(
                        WorkerOutcome(task_id, run.run_id, "failed", branch,
                                      "worker produced no changes (no commit sha)")
                    )
                    gitops.worktree_remove(root, wt_path)
                    continue
                ledger.save(run)
                gitops.worktree_remove(root, wt_path)

                ok, conflicted = gitops.merge(
                    root, branch, f"Swarm: merge {task_id} (wave {index})"
                )
                if ok:
                    _tick_merged(root, feature, task_id)
                    outcome.workers.append(WorkerOutcome(task_id, run.run_id, "merged", branch))
                else:
                    # SURFACED, not resolved. An LLM merge of two concurrent edits to one
                    # file, unreviewed and committed --no-edit, is how the old command
                    # handled this.
                    gitops.merge_abort(root)
                    outcome.conflicts.extend(conflicted)
                    outcome.workers.append(
                        WorkerOutcome(task_id, run.run_id, "conflict", branch,
                                      f"conflicts: {', '.join(conflicted)}")
                    )

            outcomes.append(outcome)
            if not outcome.ok:
                if on_event:
                    on_event("halt", f"wave {index} did not complete cleanly")
                break
    finally:
        try:
            gitops.restore_stash(root, stash)
            if stash and on_event:
                on_event("stash", "working tree restored")
        except gitops.GitError as exc:
            if on_event:
                on_event("warn", str(exc))

    ledger.save(Run(
        run_id=parent_id, command="dk.swarm", kind="command", agent=agent,
        feature=feature, started_at=utc_now(), ended_at=utc_now(),
        outcome="done" if all(o.ok for o in outcomes) else "conflict",
    ))
    return parent_id, outcomes
