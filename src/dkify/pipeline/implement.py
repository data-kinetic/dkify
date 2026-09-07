"""The per-task implement engine: pre_sha → run → gates → commit or roll back.

WHAT THIS REPLACES

`/dk.implement` tracked per-task state as `[ ]` -> `[x]` in markdown and committed with a
`T0XX:` prefix. Its verification was "after implementing a logical group of tasks, run
available validation … if configured", with no consequence attached to the answer. There
was no rollback: a task that broke the build was left in the tree with a tick beside it.

Meanwhile the distributor had exactly the right cycle — `head_sha` before, gates after,
commit on green, `rollback_to(pre_sha)` on red, escalate — and it was off by default and
reachable only from a different command.

So this is not a new mechanism. It is the distributor's cycle made available to the
interactive path, which is the one people actually use.

STATE MOVES TO THE LEDGER. `tasks.md` keeps its checkbox as the HUMAN view, and is
reconciled from the ledger rather than being the source of truth. That also removes the
`T0XX` fragility: matching a task by regex over commit subjects assumes zero-padding the
template never enforced, and live spec 002 already uses `T1..T39`.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gates as gates_mod
from dkify.pipeline import gitops

#: Attribution, per `.dk/memory/principles.md` rule 6.
COMMIT_AUTHOR = "Dkify by Data Kinetic <dkify@datakinetic.com>"

#: Pipeline state that MUST survive a task's rollback. These dirs hold untracked artifacts
#: a prior pipeline phase wrote and did not commit (specs, graph, memory, plans, bugs); a
#: blanket `git clean -fd` deleted them in the feature-002 rollout (SEV-1). `rollback_scoped`
#: keeps anything under these prefixes.
_PIPELINE_ARTIFACT_DIRS = {
    ".dk/specs/",
    ".dk/graph/",
    ".dk/memory/",
    ".dk/plans/",
    ".dk/bugs/",
    ".dk/packs/",
}

_TASK_LINE = re.compile(r"^(?P<lead>-\s+\[)(?P<mark>[ xX])(?P<mid>\]\s+)(?P<id>T\d+)\b")


@dataclass
class TaskOutcome:
    task_id: str
    run_id: str | None
    status: str          # done | gate_failed | failed | skipped | deferred
    commit_sha: str | None = None
    gates: list = field(default_factory=list)
    detail: str = ""


def pending_tasks(project_root: Path, feature: str) -> list[tuple[str, str]]:
    """`(task_id, description)` for every unchecked row, in file order."""
    path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        m = _TASK_LINE.match(line.strip())
        if m and m.group("mark") == " ":
            out.append((m.group("id"), line.strip()))
    return out


def mark_done(project_root: Path, feature: str, task_id: str) -> bool:
    """Tick the row. The HUMAN view — the ledger is the record.

    Matched on the parsed id rather than on a commit-message prefix, so `T7` and `T007`
    both work. The old convention assumed zero-padding the template never enforced.
    """
    path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
    if not path.exists():
        return False
    lines = path.read_text().splitlines(keepends=True)
    changed = False
    for i, line in enumerate(lines):
        m = _TASK_LINE.match(line.strip())
        if m and m.group("id") == task_id and m.group("mark") == " ":
            lines[i] = line.replace(f"[{m.group('mark')}]", "[x]", 1)
            changed = True
            break
    if changed:
        path.write_text("".join(lines))
    return changed


def implement_task(
    project_root: Path,
    *,
    agent: str,
    feature: str,
    task_id: str,
    description: str = "",
    model: str | None = None,
    budget_usd: float | None = None,
    parent_run_id: str | None = None,
    invoke: Callable | None = None,
    commit_on_green: bool = True,
) -> TaskOutcome:
    """One task, gated.

    The envelope is the same one `dkd` uses, and the ordering matters: the pre-sha is
    taken BEFORE the agent runs, so a rollback returns the tree to a state that was
    green, not to whatever the previous task happened to leave behind.
    """
    from dkify.runtime.invoke import run_headless

    invoke = invoke or run_headless
    root = Path(project_root)
    ledger = Ledger(root)

    pre_sha = gitops.head_sha(root)

    completed = invoke(
        agent,
        "dk.implement",
        project_root=root,
        arguments=f"{feature} {task_id}".strip(),
        model=model,
        budget_usd=budget_usd,
        parent_run_id=parent_run_id,
    )
    run = completed.run
    run.kind = "task"
    run.task_id = task_id
    run.feature = feature

    if run.outcome not in ("done", "blocked"):
        gitops.rollback_scoped(root, pre_sha, keep=_PIPELINE_ARTIFACT_DIRS)
        ledger.save(run)
        return TaskOutcome(task_id, run.run_id, "failed", detail=run.error or run.outcome)

    if run.outcome in ("blocked", "deferred"):
        # The agent stopped deliberately: an external gate is open (dk-alchemy#1705 etc.)
        # and the work was correctly NOT attempted. This is a real outcome, not a failure —
        # nothing to tick, nothing to commit. Re-running will not change the answer until
        # the gate does. (The feature-002 rollout recorded these as `done` — T021-T030 +
        # B002-B011 — which is where the ledger/tree mismatch came from.)
        #
        # Scoped rollback: discard whatever the ran may have left (the agent may write
        # exploratory files before realising it is blocked), but NEVER touch pre-existing
        # pipeline artifacts.
        gitops.rollback_scoped(root, pre_sha, keep=_PIPELINE_ARTIFACT_DIRS)
        run.outcome = "deferred"
        run.error = "; ".join(getattr(run, "blockers", []) or []) or (
            "external gate open — work deliberately not attempted"
        )
        ledger.save(run)
        return TaskOutcome(task_id, run.run_id, "deferred", detail=run.error)

    specs = gates_mod.load_gates(root)
    # Mirror swarm's gate env (#38): resolve the project venv so a gitignored
    # `.dk/.venv` (which is NOT on the ambient PATH) does not make every gate
    # exit 127 — "command not found" is a gate that never ran, not a red one.
    venv = root / ".dk" / ".venv"
    gate_env = dict(os.environ)
    if venv.is_dir():
        gate_env["DK_VENV"] = str(venv)
        gate_env["PATH"] = f"{venv / 'bin'}:{gate_env.get('PATH', '')}"
    results = gates_mod.run_all(specs, root, env=gate_env) if specs else []
    run.gates = results

    if specs and not gates_mod.passed(specs, results):
        failed = next((r for r in results if r.exit_code != 0), None)
        # ROLLBACK. This is the half `/dk.implement` never had: work that fails its gates
        # is removed, rather than left in the tree with a tick beside it in tasks.md.
        # Scoped so pre-existing untracked pipeline state (specs/graph/memory) survives —
        # the blanket `clean -fd` destroyed it in the feature-002 rollout (SEV-1).
        gitops.rollback_scoped(root, pre_sha, keep=_PIPELINE_ARTIFACT_DIRS)
        run.outcome = "gate_failed"
        run.error = f"{failed.name}: exit {failed.exit_code}" if failed else "gates failed"
        ledger.save(run)
        return TaskOutcome(
            task_id, run.run_id, "gate_failed", gates=results,
            detail=run.error,
        )

    # Tick BEFORE committing so the checkbox rides in its own task's commit.
    # Committing first and ticking after meant task N's tick was swept into task
    # N+1's `git add .`, the last task's tick was never committed (dirty tree),
    # and a rollback of N un-ticked N-1 (issue #37).
    mark_done(root, feature, task_id)
    sha = None
    if commit_on_green:
        subject = description or f"complete {task_id}"
        subject = re.sub(r"^-\s+\[[ xX]\]\s+", "", subject)[:72]
        sha = gitops.commit(
            root,
            f"{task_id}: {subject}\n\nRun-Id: {run.run_id}\n",
            author=COMMIT_AUTHOR,
        )
    run.commit_sha = sha
    # `tasks.md` now legitimately appears in files_touched (its tick is in this commit).
    run.files_touched = gitops.changed_files(root, pre_sha) or run.files_touched
    ledger.save(run)

    return TaskOutcome(task_id, run.run_id, "done", commit_sha=sha, gates=results)


def implement_feature(
    project_root: Path,
    *,
    agent: str,
    feature: str,
    only: list[str] | None = None,
    model: str | None = None,
    budget_usd: float | None = None,
    stop_on_failure: bool = True,
    stage_scoped: bool = False,
    invoke: Callable | None = None,
    on_task: Callable[[str, str], None] | None = None,
) -> tuple[str, list[TaskOutcome]]:
    """Every pending task in the feature, each through the gated cycle."""
    root = Path(project_root)
    ledger = Ledger(root)
    parent_id = make_run_id("dk.implement", agent)
    ledger.save(Run(
        run_id=parent_id, command="dk.implement", kind="command",
        agent=agent, feature=feature, model_alias=model,
        budget_usd=budget_usd, started_at=utc_now(),
    ))

    tasks = pending_tasks(root, feature)
    if stage_scoped:
        # `/dk.stage` wrote the current stage pointer and its task range; honour it as a
        # fact rather than as an instruction. Deferred (⏸) rows are excluded — a stage's
        # declared range contains them, and the old prompt asked the model to skip them.
        from dkify.pipeline.stage import read_stage_status

        status = read_stage_status(root / ".dk" / "specs" / feature)
        if status.exists:
            in_stage = set(status.tasks_for(status.current_stage))
            if in_stage:
                tasks = [t for t in tasks if t[0] in in_stage]
    if only:
        wanted = set(only)
        tasks = [t for t in tasks if t[0] in wanted]

    outcomes: list[TaskOutcome] = []
    for task_id, description in tasks:
        if on_task:
            on_task(task_id, "start")
        outcome = implement_task(
            root, agent=agent, feature=feature, task_id=task_id, description=description,
            model=model, budget_usd=budget_usd, parent_run_id=parent_id, invoke=invoke,
        )
        outcomes.append(outcome)
        if on_task:
            on_task(task_id, outcome.status)
        if outcome.status != "done" and stop_on_failure:
            break

    # Parent outcome: `done` only if every task landed; `deferred` if every not-done
    # task was deliberately deferred (external gate); `blocked` if anything actually failed.
    parent_outcome = "done"
    if not all(o.status == "done" for o in outcomes):
        parent_outcome = (
            "deferred"
            if all(o.status in ("deferred", "done") for o in outcomes)
            else "blocked"
        )
    ledger.save(Run(
        run_id=parent_id, command="dk.implement", kind="command",
        agent=agent, feature=feature, started_at=utc_now(), ended_at=utc_now(),
        outcome=parent_outcome,
    ))
    return parent_id, outcomes
