"""The engine's side of the per-project worktree setup hook (#424).

`execution.worktree_setup` runs in every fresh task worktree the engine creates — swarm
lanes and `implement run`'s tasks — after `git worktree add` and before the agent starts.
The rules (what the key may hold, how the commands run, the tracked-state check) are ONE
file, `dkd/worktree_setup.py`, which dkd imports and this module loads from the templates
tree dkify ships (`retry_policy.worktree_setup()`), the way the retry policy is shared.

What is the engine's own: the environment (`gates.project_environment`, the scrubbed env
gates run in), the transcript event on the batch's run, and what a failure records. A
failed, timed-out or tree-dirtying setup is an ENVIRONMENT failure on the #405 path: a
`worktree_setup` `EnvironmentFailure` whose blocker goes to `blockers.md`, a `failed`
record carrying `result.environment`, and no agent, no attempt, no escalation.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from dkify.ledger import Ledger, Run, make_run_id, utc_now

#: Lanes set up in parallel; one batch transcript. Events are whole lines, one at a time.
_TRANSCRIPT_LOCK = threading.Lock()


def settings(project_root: Path):
    """The `SetupConfig` `.dk/config.yaml` declares, or None (no setup: today's behaviour).

    Raises `RuntimeError` (the CLI's clean-failure error) for a `worktree_setup` that is
    neither a command nor a list of them — refused before any worktree or agent exists,
    never discovered per lane."""
    from dkify.config import read_config
    from dkify.pipeline.retry_policy import worktree_setup

    try:
        return worktree_setup().settings((read_config(project_root) or {}).get("execution"))
    except ValueError as exc:
        raise RuntimeError(f".dk/config.yaml: {exc}") from exc


def run_in_worktree(root: Path, worktree: Path, config, *, run_id: str | None,
                    task_id: str):
    """Run the setup in `worktree` and log it to run `run_id`'s transcript (in `root`)."""
    from dkify.pipeline.gates import project_environment
    from dkify.pipeline.retry_policy import worktree_setup

    result = worktree_setup().run_setup(worktree, config,
                                        env=project_environment(os.environ))
    if run_id:
        _log(root, run_id, task_id=task_id, worktree=worktree, result=result)
    return result


def _log(root: Path, run_id: str, *, task_id: str, worktree: Path, result) -> None:
    with _TRANSCRIPT_LOCK, Ledger(root).transcript(run_id) as tx:
        tx.event("worktree_setup", task_id=task_id, worktree=str(worktree), **result.event())


def record_failure(root: Path, result, *, agent: str, feature: str, task_id: str,
                   parent_run_id: str | None, worktree: Path, branch: str | None,
                   kind: str = "task", run_context: dict | None = None):
    """Record a failed setup as the task's environment failure; return its `TaskOutcome`.

    The record is written to the MAIN ledger (the lane's own never saw an agent), with
    its worktree and branch for `recover` (`branch=None`: the setup ran in place, in `root`
    itself, and there is nothing to recover), and the blocker lands in `root`'s blockers.md.
    `failed` rather than `blocked`: a blocked row reads as landed and a plain re-run would
    skip it, while this one should run again once the environment is fixed."""
    from dkify.pipeline.implement import TaskOutcome, record_blockers
    from dkify.pipeline.retry_policy import policy

    env = policy().worktree_setup_failure(
        result.reason or "the worktree setup failed",
        result.output if result.failed_command else "")
    blocker = env.blocker(task_id)
    record_blockers(root, feature, [blocker], task_id)
    now = utc_now()
    run = Run(
        run_id=make_run_id("dk-implement", agent), command="dk-implement", kind=kind,
        parent_run_id=parent_run_id, agent=agent, feature=feature, task_id=task_id,
        started_at=now, ended_at=now, outcome="failed", error=blocker, blockers=[blocker],
        worktree=str(worktree) if branch else None,
        result={
            "environment": {"category": env.category, "signature": env.signature,
                            "reason": env.reason},
            "worktree_setup": result.event(),
            **({"recovery": {"branch": branch, "worktree": str(worktree)}} if branch else {}),
        },
    )
    if run_context:
        from dkify.runtime.invoke import apply_run_context
        apply_run_context(run, run_context)
    Ledger(root).save(run)
    _log(root, run.run_id, task_id=task_id, worktree=worktree, result=result)
    return TaskOutcome(task_id, run.run_id, "failed", cause="environment", detail=blocker)
