"""Single-task execution: loop -> gates -> reviewer -> commit/rollback -> telemetry.

Reusable for both `dkd run <task_id>` and the per-task body of `dkd run --feature`.
The repo_root parameter lets parallel tasks point at their own git worktree.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkd import retry_policy
from dkd.config import DistributorConfig
from dkd.envscrub import project_env
from dkd.providers import nvidia as nvidia_provider
from dkd.providers import openai as openai_provider
from dkd.providers import openrouter as openrouter_provider
from dkd.router import RouteDecision, resolve_for_project, resolve_reviewer
from dkd.tasks import Task
from dkd.telemetry.recorder import open_recorder
from dkd.telemetry.schema import (
    GateResult,
    ModelRef,
    Outcome,
    Run,
    TokenUsage,
    utc_now,
)


#: Engine `failed` causes that are the MODEL's failure, so the escalation chain should
#: try the next model. Mirrors `escalation._RETRYABLE_OUTCOMES` minus gate/review outcomes,
#: which the engine already reports under their own status.
#:
#: Minor 8: `config_error` (missing credential) and `auth_error` (401/402/403) are
#: DELIBERATELY excluded — `dkd.errors.classify_outcome` puts a bad/absent key in one of
#: those, not `model_error`, and no model on the chain authenticates any better than the
#: one that just failed. A cause not in this set leaves `status` as the engine's generic
#: "failed", which `escalation._RETRYABLE_OUTCOMES` also excludes, so the run fails once
#: instead of burning the whole chain on a problem no model swap fixes.
#:
#: `turn_halt` (max_turns) escalates like `stuck_loop`: the model ran out of turns
#: without finishing, and a stronger model deserves a shot. `budget_halt` (money) does
#: NOT — a pricier model only spends more of a budget that is already gone.
#: Defined once, in the shared policy (`dkd.retry_policy`).
_ESCALATING_CAUSES = retry_policy.ESCALATING_CAUSES


@dataclass(frozen=True)
class ExecuteResult:
    run_id: str
    run: Run
    outcome: Outcome
    commit_sha: str | None
    impl_decision: RouteDecision
    reviewer_decision: RouteDecision


def _client_for(config: DistributorConfig, provider_name: str) -> Any:
    provider = config.registry.provider(provider_name)
    if provider_name == "nvidia":
        return nvidia_provider.make_client(provider)
    if provider_name == "openrouter":
        return openrouter_provider.make_client(provider)
    return openai_provider.make_client(provider)


def _diff_since(repo_root: Path, sha: str, files: list[str]) -> str:
    """Read only the task-owned paths; never change the index to inspect additions."""
    import difflib
    output = []
    for name in files:
        path = repo_root / name
        if not path.resolve().is_relative_to(repo_root.resolve()):
            raise ValueError("review path escapes repository")
        before = subprocess.run(["git", "show", f"{sha}:{name}"], cwd=repo_root,
                                capture_output=True, check=False, env=project_env()).stdout
        after = path.read_bytes() if path.is_file() else b""
        output.extend(difflib.unified_diff(before.decode(errors="replace").splitlines(True),
            after.decode(errors="replace").splitlines(True), fromfile=f"a/{name}", tofile=f"b/{name}"))
    return "".join(output)


def mirror_worktree_ledger(worktree: Path, main_root: Path, run_id: str) -> None:
    """Copy a worktree task's ledger records (the task run and its reviewer runs) into the
    MAIN checkout's store, with where the work lives.

    The engine's ledger follows `project_root`, which for a parallel task is its worktree:
    on success the worktree is removed and the records went with it; on failure they were
    only reachable inside a preserved directory. `dkify implement` does the same for its
    own worktrees. Best-effort: bookkeeping must never fail a task that has finished.
    """
    try:
        from dkify.ledger import Ledger
        from dkify.pipeline import gitops
        from dkify.store.runs import upsert_payload

        ledger = Ledger(worktree)
        record = ledger.load(run_id)
        if record is None:
            return
        branch = gitops.current_branch(worktree)
        record["worktree"] = str(worktree)
        record.setdefault("result", {})
        if isinstance(record["result"], dict):
            # Merged, not replaced: the engine records the attempt it saved to a ref
            # before a rollback there (#259), and `recover` adopts it from that key.
            record["result"]["recovery"] = {**(record["result"].get("recovery") or {}),
                                            "branch": branch, "worktree": str(worktree)}
        upsert_payload(main_root, record, source="dkd-worktree")
        for row in ledger.index():
            child = ledger.load(row["run_id"])
            if child and child.get("parent_run_id") == run_id:
                upsert_payload(main_root, child, source="dkd-worktree-child")
    except Exception as exc:
        import sys
        sys.stderr.write(f"dkd: could not copy worktree ledger for {run_id}: {exc}\n")


def record_retained(main_root: Path, run_id: str, *, worktree: Path, branch: str,
                    task_id: str | None = None) -> None:
    """Point the main ledger's record of `run_id` at its preserved worktree, so
    `dkify implement recover <run_id>` can adopt from it or discard it. Best-effort.

    An interrupted or crashed task often has no row in the MAIN ledger yet: the engine
    writes its record into the worktree's own ledger, and only at the end, and
    `mirror_worktree_ledger` copies it over only after that. So, when the main ledger has
    no row: first mirror whatever the preserved worktree's own ledger has, then — if
    there is still nothing and `task_id` is known — write a minimal `dk-implement` task
    row for it (outcome `interrupted`), so `recover` has something to list. That is also
    how a task whose run never started is recorded: callers pass its task id as
    `run_id` (`dkd.git.worktree.ledger_ids`)."""
    try:
        from dkify.ledger import Ledger
        from dkify.store.runs import upsert_payload

        ledger = Ledger(main_root)
        record = ledger.load(run_id)
        if record is None and (Path(worktree) / ".dk" / "dkify.sqlite").exists():
            mirror_worktree_ledger(Path(worktree), main_root, run_id)
            record = ledger.load(run_id)
        if record is None and task_id:
            from dkify.ledger import utc_now as ledger_now

            now = ledger_now().isoformat()
            record = {
                "run_id": run_id, "command": "dk-implement", "kind": "task",
                "task_id": task_id, "outcome": "interrupted",
                "started_at": now, "ended_at": now,
                "error": "interrupted before the run recorded itself; work retained "
                         "for `dkify implement recover`",
            }
        if record is None:
            return
        record["worktree"] = str(worktree)
        record.setdefault("result", {})
        if isinstance(record["result"], dict):
            # Merged, not replaced: the engine records the attempt it saved to a ref
            # before a rollback there (#259), and `recover` adopts it from that key.
            record["result"]["recovery"] = {**(record["result"].get("recovery") or {}),
                                            "branch": branch, "worktree": str(worktree)}
        upsert_payload(main_root, record, source="dkd-preserve")
    except Exception as exc:
        import sys
        sys.stderr.write(f"dkd: could not record the preserved worktree for {run_id}: {exc}\n")


def patch_ledger_error(root: Path, run_id: str, fix) -> None:
    """Rewrite one ledger record's `error` with `fix(old) -> new`. Best-effort."""
    try:
        from dkify.ledger import Ledger
        from dkify.store.runs import upsert_payload

        record = Ledger(root).load(run_id)
        if record is None:
            return
        record["error"] = fix(record.get("error"))
        upsert_payload(root, record, source="dkd-escalation")
    except Exception as exc:
        import sys
        sys.stderr.write(f"dkd: could not update the ledger record of {run_id}: {exc}\n")


def rewrite_commit_sha(main_root: Path, runs_dir: Path, run_id: str, sha: str) -> None:
    """Merge-back rebased the task commit, so its sha changed: rewrite every record of it
    — the main ledger row (SQLite), its `run.json` copy if one exists, and the telemetry
    summary. The commit's `Run-Id:` trailer is what ties it to `run_id`. Best-effort."""
    import json

    try:
        from dkify.ledger import Ledger
        from dkify.store.runs import upsert_payload

        ledger = Ledger(main_root)
        record = ledger.load(run_id)
        if record is not None:
            record["commit_sha"] = sha
            upsert_payload(main_root, record, source="dkd-rebased")
            copy = ledger.run_path(run_id)
            if copy.is_file():
                data = json.loads(copy.read_text(encoding="utf-8"))
                data["commit_sha"] = sha
                copy.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception as exc:
        import sys
        sys.stderr.write(f"dkd: could not rewrite the ledger commit of {run_id}: {exc}\n")
    summary = runs_dir / f"{run_id}.json"
    try:
        if summary.is_file():
            data = json.loads(summary.read_text(encoding="utf-8"))
            data["commit_sha"] = sha
            summary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass


def clear_retained(main_root: Path, run_id: str) -> None:
    """The worktree was merged and removed: drop the stamped path so `dkify implement
    recover` does not list a worktree that no longer exists. Best-effort."""
    try:
        from dkify.ledger import Ledger
        from dkify.store.runs import upsert_payload

        record = Ledger(main_root).load(run_id)
        if record is None or not record.get("worktree"):
            return
        record["worktree"] = None
        if isinstance(record.get("result"), dict):
            record["result"].pop("recovery", None)
        upsert_payload(main_root, record, source="dkd-merged")
    except Exception as exc:
        import sys
        sys.stderr.write(f"dkd: could not clear the worktree on {run_id}: {exc}\n")


def execute_task(
    *,
    task: Task,
    config: DistributorConfig,
    repo_root: Path,
    runs_dir: Path,
    feature: str,
    allow_self_review: bool = False,
    do_commit: bool = True,
    principles_path: Path | None = None,
    escalation_attempt: int = 1,
    total_attempts: int = 1,
    prior_run_ids: tuple[str, ...] = (),
    prior_attempts: tuple[Any, ...] = (),
    budget=None,
    gate_root=None,
) -> ExecuteResult:
    """Execute through the single verified lifecycle, preserving dkd compatibility."""
    from dkify.ledger import Ledger
    from dkify.pipeline.implement import implement_task
    from dkify.pipeline.reviewer import ReviewConfig
    from dkd.budget import Budget
    from dkd.score import load_default_prices
    from dkd.pipeline_adapter import ProviderInvocation

    # Routing evidence (`.dk/telemetry/runs`) lives in the main checkout, not a worktree.
    main_root = Path(gate_root) if gate_root is not None else Path(repo_root)
    impl = resolve_for_project(task, config, main_root)
    reviewer_decision = resolve_reviewer(task, impl, config, allow_self_review=allow_self_review)
    budget = budget or Budget(config.policy.budget_usd_per_run, load_default_prices(repo_root))
    adapter = ProviderInvocation(config, task, budget, impl, reviewer_decision, prior_attempts,
                                 gate_root=gate_root)
    def invoke(agent, command, **kwargs):
        if impl.agent == "dkd" or command == "dk.review":
            result = adapter(agent, command, **kwargs)
            if command != "dk.review" and impl.shared_decision is not None:
                result.run.result["routing"] = impl.shared_decision.to_dict()
            return result
        from dkify.runtime.invoke import run_headless
        result = run_headless(impl.agent, command, routing_decision=impl.shared_decision,
                              finalize_export=False, **kwargs)
        adapter.last_run = result.run
        return result
    # In a task worktree, name the run up front and record it in the worktree's admin dir
    # BEFORE anything runs: if this process is then interrupted or killed, whoever
    # preserves the worktree (`_per_task`'s except, the next walk's orphan prune) points
    # the ledger at this real id rather than the branch's placeholder (dkify #312).
    in_worktree = main_root.resolve() != Path(repo_root).resolve()
    run_kwargs = {}
    if in_worktree:
        from dkify.ledger import make_run_id as ledger_run_id
        from dkd.git.worktree import record_worktree_run_id

        run_kwargs["run_id"] = ledger_run_id("dk-implement", impl.agent)
        record_worktree_run_id(Path(repo_root), run_kwargs["run_id"])
    outcome = implement_task(repo_root, agent=impl.agent, feature=feature, task_id=task.task_id,
        **run_kwargs,
        gate_root=gate_root, model=impl.alias, invoke=invoke, budget_usd=config.policy.budget_usd_per_run,
        commit_on_green=config.policy.auto_commit and do_commit,
        # No gate_specs: the engine loads `.dk/gates.yaml` itself, exactly as it does for
        # `dkify implement` and swarm — one definition, one loader, one runner, the same
        # DK_TASK_ID/DK_FEATURE/DK_PRE_SHA/DK_RUN_ID/DK_VENV environment.
        review_config=ReviewConfig(enabled=True, agent="dkd-review"),
        # In a worktree, the row is ticked in MAIN after merge-back (see dkd.cli), so
        # adjacent ticks never conflict between the tasks of one wave. Passed only when
        # it differs from the default, so an in-place call keeps the old signature.
        **({} if main_root.resolve() == Path(repo_root).resolve() else {"tick": False}))
    saved = Ledger(repo_root).load(outcome.run_id) or {}
    if main_root.resolve() != Path(repo_root).resolve() and outcome.run_id:
        mirror_worktree_ledger(repo_root, main_root, outcome.run_id)
    status = outcome.status
    if status == "failed" and getattr(outcome, "cause", None) in _ESCALATING_CAUSES:
        status = outcome.cause
    if impl.agent == "dkd":
        model = config.registry.get(impl.alias)
        model_ref = ModelRef(alias=model.alias, id=model.id, provider=model.provider)
    else:
        selected = impl.shared_decision.selected
        model_ref = ModelRef(alias=selected.alias, id=selected.model, provider=selected.provider or selected.agent)
    now = utc_now()
    executed = adapter.last_run
    tokens = executed.tokens if executed else None
    # The adapter's ledger Run (dkify.ledger.schema.Run) is where the actual cost was
    # computed — `cost_actual_usd` when the accounting is complete (every settled call
    # reported usable usage), else `cost_estimate_usd` (the reserved worst-case bound).
    # This telemetry Run never read either, so `.dk/telemetry/runs/<id>.json` always
    # showed `cost_estimate_usd: null` no matter what the run actually cost.
    cost = None
    if executed is not None:
        cost = executed.cost_actual_usd if executed.cost_actual_usd is not None else executed.cost_estimate_usd
    record = Run(run_id=outcome.run_id, task_id=task.task_id, feature=feature,
        model=model_ref,
        started_at=executed.started_at if executed else now, ended_at=now,
        turns=(executed.turns or 0) if executed else 0, tool_calls=[],
        tokens=TokenUsage(prompt=(tokens.prompt or 0) if tokens else 0,
                          completion=(tokens.completion or 0) if tokens else 0,
                          thinking=(tokens.thinking or 0) if tokens else 0),
        files_touched=saved.get("files_touched", []),
        gates=[GateResult(**{k:v for k,v in row.items() if k in GateResult.__dataclass_fields__}) for row in saved.get("gates", [])], outcome=status,
        cost_estimate_usd=cost,
        reviewer=adapter.verdict, commit_sha=saved.get("commit_sha"),
        escalation_attempt=escalation_attempt - 1, task_kind=task.kind,
        error=saved.get("error") or (executed.error if executed else None),
        untouched_declared=list((saved.get("result") or {}).get("untouched_declared") or []))
    with open_recorder(runs_dir, outcome.run_id) as recorder:
        recorder.write_summary(record)
    return ExecuteResult(outcome.run_id, record, status, record.commit_sha,
                         impl, reviewer_decision)
