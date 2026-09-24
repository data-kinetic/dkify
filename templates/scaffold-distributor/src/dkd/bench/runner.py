"""Per-(case x model) bench runner.

For v1 we run each bench case in a temporary directory cloned from
case.initial_tree. We do NOT route through the dispatcher's full execute_task
pipeline because bench cases live OUTSIDE git history and don't have a
parent-branch to merge into. Instead we drive the tool-use loop directly
against the temp directory and score with the case's success_checks.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from dkd.agent.loop import LoopConfig, LoopHalt, run_loop
from dkd.agent.prompts import system_prompt
from dkd.agent.tools import SandboxViolation, ToolContext
from dkd.bench.suite import BenchCase, SuccessCheck
from dkd.config import DistributorConfig, Sandbox
from dkd.envscrub import project_env
from dkd.providers import nvidia as nvidia_provider
from dkd.providers import openai as openai_provider
from dkd.providers import openrouter as openrouter_provider
from dkd.registry import ModelAlias
from dkd.retry import with_retry
from dkd.tasks import Task
from dkd.telemetry.recorder import open_recorder
from dkd.telemetry.schema import TokenUsage

Outcome = Literal["pass", "partial", "fail", "error", "unrunnable"]


@dataclass(frozen=True)
class BenchCellResult:
    case_id: str
    model_alias: str
    outcome: Outcome
    latency_s: float
    tokens: TokenUsage
    transcript_path: str
    worktree_path: str
    detail: str = ""
    cost_usd: float | None = None
    retries: int = 0


def _materialize(case: BenchCase, dest: Path) -> None:
    """Copy initial/ into dest (not a git repo — pure file tree)."""
    dest.mkdir(parents=True, exist_ok=True)
    for entry in case.initial_tree.rglob("*"):
        rel = entry.relative_to(case.initial_tree)
        target = dest / rel
        if entry.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry, target)


def _is_runnable(checks: tuple[SuccessCheck, ...]) -> tuple[bool, str]:
    """Check that at least one of the success_checks' commands is in PATH."""
    for c in checks:
        head = c.cmd.split()[0] if c.cmd.split() else ""
        if not head:
            continue
        if shutil.which(head) is None:
            return False, f"command {head!r} not on PATH"
    return True, ""


def _run_checks(
    checks: tuple[SuccessCheck, ...], cwd: Path
) -> tuple[Outcome, str]:
    passed = 0
    detail_lines: list[str] = []
    for c in checks:
        try:
            proc = subprocess.run(  # noqa: S602
                c.cmd,
                shell=True,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=c.timeout_s,
                check=False,
                env=project_env(),  # a success check is project code
            )
        except subprocess.TimeoutExpired:
            detail_lines.append(f"{c.cmd}: TIMEOUT")
            continue
        ok = proc.returncode == c.must_exit
        if ok:
            passed += 1
        detail_lines.append(
            f"{c.cmd}: exit={proc.returncode} (want={c.must_exit}) {'OK' if ok else 'FAIL'}"
        )
    detail = "\n".join(detail_lines)
    if passed == len(checks):
        return "pass", detail
    if passed == 0:
        return "fail", detail
    return "partial", detail


def _client_for(config: DistributorConfig, provider_name: str) -> Any:
    provider = config.registry.provider(provider_name)
    if provider_name == "nvidia":
        return nvidia_provider.make_client(provider)
    if provider_name == "openrouter":
        return openrouter_provider.make_client(provider)
    return openai_provider.make_client(provider)


def run_case(
    *,
    case: BenchCase,
    model: ModelAlias,
    config: DistributorConfig,
    bench_root: Path,
    runs_subdir: Path,
    budget=None,
) -> BenchCellResult:
    """Run one (case x model) cell. Returns BenchCellResult."""
    runnable, why = _is_runnable(case.success)
    if not runnable:
        return BenchCellResult(
            case_id=case.id,
            model_alias=model.alias,
            outcome="unrunnable",
            latency_s=0.0,
            tokens=TokenUsage(),
            transcript_path="",
            worktree_path="",
            detail=why,
        )

    work_dir = bench_root / "per-run" / model.alias / case.id
    if work_dir.exists():
        shutil.rmtree(work_dir)
    _materialize(case, work_dir)

    run_id = f"{case.id}-{model.alias}"
    runs_subdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    tokens = TokenUsage()
    outcome: Outcome = "error"
    detail = ""
    client = None

    sandbox = Sandbox(denylist_patterns=config.sandbox.denylist_patterns)
    tool_ctx = ToolContext(repo_root=work_dir, sandbox=sandbox)
    fake_task = Task(
        task_id=f"BENCH-{case.id}",
        feature="bench",
        kind=case.kind,  # type: ignore[arg-type]
        phase_label="bench",
        parallelizable=False,
        description=case.prompt,
    )
    sys_prompt = system_prompt(fake_task)
    user_prompt = (
        f"Bench case {case.id}.\n"
        f"Allowed paths: {', '.join(case.allowed_paths)}.\n\n"
        f"Task:\n{case.prompt}\n"
    )

    try:
        from dkd.budget import Budget
        budget = budget or Budget(config.policy.budget_usd_per_run)
        # Retry sits INSIDE the budget wrapper, and turns off the SDK's own hidden
        # retries, the same as the worker adapter (dkd/pipeline_adapter.py).
        retried = with_retry(_client_for(config, model.provider), config.policy.retry)
        client = budget.client(retried, model)
        with open_recorder(runs_subdir, run_id) as recorder:
            recorder.event("bench_start", case=case.id, model=model.alias)
            try:
                lr = run_loop(
                    client=client,
                    model=model,
                    system_prompt=sys_prompt,
                    user_prompt=user_prompt,
                    tool_ctx=tool_ctx,
                    recorder=recorder,
                    config=LoopConfig(
                        max_turns=case.budget.max_turns,
                        timeout_s=case.budget.max_seconds,
                    ),
                )
                tokens = lr.tokens
            except (LoopHalt, SandboxViolation) as e:
                outcome = "error"
                detail = str(e)
                latency_s = time.monotonic() - started
                return BenchCellResult(
                    case_id=case.id,
                    model_alias=model.alias,
                    outcome=outcome,
                    latency_s=latency_s,
                    tokens=tokens,
                    transcript_path=str(recorder.transcript_path),
                    worktree_path=str(work_dir),
                    detail=detail,
                )
            outcome, detail = _run_checks(case.success, work_dir)
            recorder.event("bench_end", outcome=outcome, detail=detail)
    except Exception as e:
        outcome = "error"
        detail = f"{type(e).__name__}: {e}"

    latency_s = time.monotonic() - started
    return BenchCellResult(
        case_id=case.id,
        model_alias=model.alias,
        outcome=outcome,
        latency_s=latency_s,
        tokens=tokens,
        transcript_path=str(runs_subdir / f"{run_id}.transcript.jsonl"),
        worktree_path=str(work_dir),
        detail=detail,
        cost_usd=(client.accounting.cost_usd if client is not None and client.accounting.complete else None),
    )
