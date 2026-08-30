"""Single-task execution: loop -> gates -> reviewer -> commit/rollback -> telemetry.

Reusable for both `dkd run <task_id>` and the per-task body of `dkd run --feature`.
The repo_root parameter lets parallel tasks point at their own git worktree.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkd.agent.loop import LoopConfig, LoopHalt, assemble_user_prompt, run_loop
from dkd.agent.prompts import reviewer_prompt, system_prompt
from dkd.agent.tools import SandboxViolation, ToolContext
from dkd.config import DistributorConfig
from dkd.git.commit import build_message, commit
from dkd.git.rollback import head_sha, rollback_to
from dkd.providers import nvidia as nvidia_provider
from dkd.providers import openai as openai_provider
from dkd.providers import openrouter as openrouter_provider
from dkd.router import RouteDecision, resolve, resolve_reviewer
from dkd.tasks import Task
from dkd.telemetry.recorder import open_recorder
from dkd.telemetry.schema import (
    GateResult,
    ModelRef,
    Outcome,
    ReviewerVerdict,
    Run,
    TokenUsage,
    make_run_id,
    utc_now,
)
from dkd.verify.gates import gates_passed, run_all_gates
from dkd.verify.reviewer import ReviewerError, review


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


def _files_touched_since(repo_root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return [line[3:].strip() for line in proc.stdout.splitlines() if len(line) > 3]


def _diff_since(repo_root: Path, sha: str) -> str:
    """Return a unified diff of working-tree changes since `sha`, INCLUDING the
    contents of untracked files. We do `git add -N` (intent-to-add) for each
    untracked path so `git diff` shows them as additions, then immediately
    `git reset` to undo the intent-to-add so the original index is preserved.
    Without this, new files appear only as bare paths and reviewers can't see
    what was actually written.
    """
    untracked_proc = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    untracked_paths = [p for p in untracked_proc.stdout.splitlines() if p]
    if untracked_paths:
        subprocess.run(  # noqa: S603
            ["git", "add", "-N", "--", *untracked_paths],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
    try:
        diff = subprocess.run(  # noqa: S603
            ["git", "diff", sha, "--", "."],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
    finally:
        if untracked_paths:
            subprocess.run(  # noqa: S603
                ["git", "reset", "HEAD", "--", *untracked_paths],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )
    return diff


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
) -> ExecuteResult:
    """Run one task end-to-end against `repo_root`.

    `repo_root` is the directory whose working tree the model edits. It can be
    the main repo or an ephemeral worktree.
    """
    impl = resolve(task, config)
    impl_alias = config.registry.get(impl.alias)
    reviewer_decision = resolve_reviewer(
        task, impl, config, allow_self_review=allow_self_review
    )
    reviewer_alias_obj = config.registry.get(reviewer_decision.alias)

    run_id = make_run_id(task.task_id, impl.alias)
    pre_sha = head_sha(repo_root)
    started_at = utc_now()
    outcome: Outcome = "model_error"
    commit_sha: str | None = None
    files_touched: list[str] = []
    gates_results: list[GateResult] = []
    reviewer_verdict: ReviewerVerdict | None = None
    loop_tokens = TokenUsage()
    loop_turns = 0
    loop_tool_calls: list[Any] = []

    try:
        with open_recorder(runs_dir, run_id) as recorder:
            recorder.event(
                "run_start",
                run_id=run_id,
                task_id=task.task_id,
                feature=feature,
                implementer=impl.alias,
                reviewer=reviewer_decision.alias,
                repo_root=str(repo_root),
            )

            client = _client_for(config, impl_alias.provider)
            tool_ctx = ToolContext(repo_root=repo_root, sandbox=config.sandbox)
            sys_prompt = system_prompt(task, principles_path=principles_path)
            usr_prompt = assemble_user_prompt(
                task.description,
                repo_root=repo_root,
                prior_attempts=prior_attempts,
            )
            recorder.event("system_prompt", text=sys_prompt)
            recorder.event("user_message", text=usr_prompt)

            try:
                lr = run_loop(
                    client=client,
                    model=impl_alias,
                    system_prompt=sys_prompt,
                    user_prompt=usr_prompt,
                    tool_ctx=tool_ctx,
                    recorder=recorder,
                    config=LoopConfig(
                        timeout_s=config.policy.per_task_timeout_s,
                        stuck_loop_streak_threshold=(
                            config.policy.stuck_loop_streak_threshold
                        ),
                    ),
                )
            except LoopHalt as e:
                outcome = e.outcome  # type: ignore[assignment]
                recorder.event("loop_halt", outcome=outcome, message=str(e))
                raise
            except SandboxViolation as e:
                outcome = "sandbox_violation"
                recorder.event("sandbox_violation", message=str(e))
                raise

            loop_tokens = lr.tokens
            loop_turns = lr.turns
            loop_tool_calls = lr.tool_calls

            files_touched = _files_touched_since(repo_root)
            recorder.event("gate_start", gates=[g.name for g in config.gates])
            gates_results = run_all_gates(list(config.gates), repo_root)
            recorder.event(
                "gate_end",
                results=[
                    {"name": r.name, "exit": r.exit_code, "ms": r.elapsed_ms}
                    for r in gates_results
                ],
            )
            if not gates_passed(gates_results, list(config.gates)):
                outcome = "gate_failed"
                raise RuntimeError("gate_failed")

            reviewer_client = _client_for(config, reviewer_alias_obj.provider)
            diff = _diff_since(repo_root, pre_sha)
            gate_summary = "\n".join(
                f"{r.name} exit={r.exit_code} ({r.elapsed_ms}ms)"
                for r in gates_results
            )
            # 003: build a transcript summary so the reviewer can verify
            # operational acceptance criteria (cat confirmation, sentinel
            # emission, etc.). Redaction runs inside the builder.
            from dkd.telemetry.transcript_summary import build_summary

            transcript_path = runs_dir / f"{run_id}.transcript.jsonl"
            ts_summary = build_summary(transcript_path)

            rev_prompt = reviewer_prompt(
                task,
                diff,
                gate_summary,
                principles_path=principles_path,
                transcript_summary=ts_summary.text or None,
            )
            recorder.event("reviewer_request", text=rev_prompt)
            try:
                reviewer_verdict = review(
                    reviewer_client,
                    reviewer_model=reviewer_alias_obj,
                    prompt=rev_prompt,
                )
            except (ReviewerError, json.JSONDecodeError) as e:
                outcome = "reviewer_unavailable"
                recorder.event("reviewer_error", message=str(e))
                raise
            recorder.event(
                "reviewer_response",
                approved=reviewer_verdict.approved,
                score=reviewer_verdict.score,
                blockers=reviewer_verdict.blockers,
            )

            if not reviewer_verdict.approved:
                outcome = "reviewer_rejected"
                raise RuntimeError(
                    f"reviewer rejected: blockers={reviewer_verdict.blockers}"
                )

            if config.policy.auto_commit and do_commit:
                banned_names = list(config.registry.aliases()) + [
                    config.registry.get(a).id for a in config.registry.aliases()
                ]
                msg = build_message(
                    subject=f"feat({feature}): complete {task.task_id}",
                    body=task.description,
                    run_id=run_id,
                    task_ids=[task.task_id],
                    trailer_lines=config.policy.commit_identity.trailer_lines,
                    banned_model_names=banned_names,
                    escalation_attempt=escalation_attempt,
                    total_attempts=total_attempts,
                    prior_run_ids=prior_run_ids,
                )
                commit_sha = commit(
                    identity=config.policy.commit_identity,
                    message=msg,
                    repo_root=repo_root,
                    add_paths=files_touched or ["."],
                )
                recorder.event("commit", sha=commit_sha)

            outcome = "done"
            ended_at = utc_now()
            run_record = Run(
                run_id=run_id,
                task_id=task.task_id,
                feature=feature,
                model=ModelRef(
                    alias=impl_alias.alias, id=impl_alias.id, provider=impl_alias.provider
                ),
                started_at=started_at,
                ended_at=ended_at,
                turns=loop_turns,
                tool_calls=loop_tool_calls,
                tokens=loop_tokens,
                files_touched=files_touched,
                gates=gates_results,
                outcome="done",
                reviewer=reviewer_verdict,
                commit_sha=commit_sha,
                escalation_attempt=escalation_attempt - 1,  # 0-indexed in record
            )
            recorder.write_summary(run_record)
            recorder.event("run_end", outcome="done")
            return ExecuteResult(
                run_id=run_id,
                run=run_record,
                outcome="done",
                commit_sha=commit_sha,
                impl_decision=impl,
                reviewer_decision=reviewer_decision,
            )

    except Exception as e:
        rollback_to(pre_sha, repo_root)
        ended_at = utc_now()
        # ONE RECORDER FOR THE WHOLE FAILURE PATH. This used to open the recorder here to
        # write the exception, close it, build the record, and open it AGAIN below to write
        # the summary and the rollback — two opens for one run, with a window between them
        # in which the process could die leaving a transcript that says what went wrong and
        # no summary row saying the run ended at all. The record is built first now, and
        # everything is written in a single block.
        run_record = Run(
            run_id=run_id,
            task_id=task.task_id,
            feature=feature,
            model=ModelRef(
                alias=impl_alias.alias, id=impl_alias.id, provider=impl_alias.provider
            ),
            started_at=started_at,
            ended_at=ended_at,
            turns=loop_turns,
            tool_calls=loop_tool_calls,
            tokens=loop_tokens,
            files_touched=files_touched,
            gates=gates_results,
            outcome=outcome,
            reviewer=reviewer_verdict,
            commit_sha=None,
            escalation_attempt=escalation_attempt - 1,
        )
        with open_recorder(runs_dir, run_id) as recorder:
            # The exception text first, so telemetry records *why* a model_error outcome
            # happened and not merely that it did.
            recorder.event(
                "exception",
                outcome=outcome,
                exc_type=type(e).__name__,
                exc_msg=str(e)[:2048],
            )
            recorder.write_summary(run_record)
            recorder.event("rollback", to=pre_sha, outcome=outcome)
        return ExecuteResult(
            run_id=run_id,
            run=run_record,
            outcome=outcome,
            commit_sha=None,
            impl_decision=impl,
            reviewer_decision=reviewer_decision,
        )
