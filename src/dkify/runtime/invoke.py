"""Running one command through one agent, and recording it.

This is the seam `dk.swarm` and Carbon's speckit-runner each reimplemented in their own
terms. Everything agent-specific lives in the adapter; everything durable lives in the
ledger; this module is the loop between them and nothing else.

A NOTE ON BUDGET, because it is the one constraint that cannot be delegated. Only claude
has `--max-budget-usd`. goose has turn caps. The rest have neither. So the ceiling is
enforced here — pre-flight against what has already been spent, and post-hoc from the
envelope — and `Capabilities.budget_flag` records who can *also* enforce it in-process.
`doctor` says plainly where a budget is advisory rather than letting a user read a cap
they do not have.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from dkify.agents import INTEGRATIONS
from dkify.agents.runtime import ArgvSpec, InvocationSpec, UnsupportedInvocation
from dkify.ledger import Ledger, Run, TokenUsage, make_run_id, utc_now
from dkify.runtime.result import Result, read_result


@dataclass
class Completed:
    run: Run
    result: Result
    argv: list[str]
    stdout: str = ""
    stderr: str = ""


def build(
    agent: str,
    command: str,
    *,
    project_root: Path,
    body: str | None = None,
    arguments: str = "",
    model: str | None = None,
    budget_usd: float | None = None,
    timeout_s: int = 1800,
    worktree=None,
    resume_token: str | None = None,
    result_schema: dict | None = None,
    run_id: str | None = None,
    parent_run_id: str | None = None,
    run_context: dict | None = None,
) -> tuple[InvocationSpec, ArgvSpec, Run]:
    """Everything needed to run, without running it.

    Separated so `--dry-run` can print the exact command line, and so a test can assert
    on the argv without a binary present. Nothing here spends anything.
    """
    if agent not in INTEGRATIONS:
        raise UnsupportedInvocation(f"unknown agent {agent!r}; known: {', '.join(INTEGRATIONS)}")
    integration = INTEGRATIONS[agent]()

    if body is None:
        # The canonical, agent-neutral body — the copy that exists precisely so a print
        # mode with no `/dk.plan` still has something to run.
        canonical = Path(project_root) / ".dk" / "commands" / f"{command}.md"
        if not canonical.exists():
            raise UnsupportedInvocation(
                f"{canonical} is missing. It is written by `dkify init`/`upgrade`; if this "
                f"command is not in the project's profile, `dkify profile add {command}`."
            )
        from dkify.commands import strip_frontmatter

        _, body = strip_frontmatter(canonical.read_text())

    rid = run_id or make_run_id(command, agent)
    ledger = Ledger(project_root)
    ledger.run_dir(rid).mkdir(parents=True, exist_ok=True)

    spec = InvocationSpec(
        command=command,
        body=body,
        run_id=rid,
        result_path=ledger.result_path(rid),
        arguments=arguments,
        cwd=Path(project_root),
        model=model,
        budget_usd=budget_usd,
        timeout_s=timeout_s,
        worktree=worktree,
        resume_token=resume_token,
        result_schema=result_schema,
    )
    argv = integration.headless_invoke(spec)

    run = Run(
        run_id=rid,
        command=command,
        kind="command",
        parent_run_id=parent_run_id,
        agent=agent,
        model_alias=model,
        budget_usd=budget_usd,
        started_at=utc_now(),
        worktree=worktree.name if worktree else None,
    )
    if run_context:
        apply_run_context(run, run_context)
    return spec, argv, run


def run_headless(
    agent: str,
    command: str,
    *,
    project_root: Path,
    writes: tuple[str, ...] = (),
    finalize_export: bool = True,
    **kwargs,
) -> Completed:
    """Build, run, read the result, and close the ledger record.

    The record is written TWICE on purpose — once at start and once at close. A run that
    is killed halfway therefore still has a row saying what was attempted, which is the
    difference between `dk.auto` being resumable and `dk.auto` losing its audit trail
    in memory the way it does today.
    """
    spec, argv, run = build(agent, command, project_root=project_root, **kwargs)

    # [SPEND]. Usage warning, not a hard stop. Budget limits are guidance (the
    # leaderboard carries the real figure); a hard stop is impossible across the
    # seven CLIs anyway — only claude accepts a budget flag, so `check_spend`
    # measures, warns to stderr, and lets the run proceed.
    from dkify.tags import load_tags
    from dkify.tags.budgets import check_spend

    check_spend(
        project_root,
        load_tags(project_root),
        estimate_usd=run.budget_usd or 0.0,
        feature=run.feature,
    )

    ledger = Ledger(project_root)
    ledger.save(run, export=finalize_export)

    integration = INTEGRATIONS[agent]()

    for path, content in argv.prewrite.items():
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)

    with ledger.transcript(run.run_id) as tx:
        tx.event("run_start", command=command, agent=agent, argv=argv.argv, model=spec.model)
        try:
            proc = subprocess.run(
                argv.argv,
                cwd=str(argv.cwd) if argv.cwd else None,
                input=argv.stdin,
                capture_output=True,
                text=True,
                timeout=spec.timeout_s,
                env={**__import__("os").environ, **argv.env} if argv.env else None,
            )
            stdout, stderr, rc = proc.stdout, proc.stderr, proc.returncode
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            rc = 124
            run.outcome = "timeout"
            tx.event("timeout", timeout_s=spec.timeout_s)
        except FileNotFoundError:
            run.outcome = "model_error"
            run.error = f"{integration.cli_binary} is not on PATH"
            run.ended_at = utc_now()
            ledger.save(run, export=finalize_export)
            tx.event("exception", error=run.error)
            return Completed(run=run, result=Result(run_id=run.run_id, command=command), argv=argv.argv)

        envelope = integration.parse_envelope(stdout, stderr, rc)
        result = read_result(
            spec.result_path,
            stdout,
            run_id=run.run_id,
            command=command,
            writes=writes,
            workdir=argv.cwd,
        )

        run.ended_at = utc_now()
        run.turns = envelope.turns
        run.tokens = TokenUsage(
            prompt=envelope.prompt_tokens, completion=envelope.completion_tokens
        )
        run.cost_actual_usd = envelope.total_cost_usd
        run.session_token = envelope.session_id
        run.result_channel = result.channel
        run.result = {**run.result, "outcome": result.outcome, "summary": result.summary,
                       "artifacts": [a.path for a in result.artifacts]}
        run.files_touched = [a.path for a in result.artifacts]
        # G2: the agent's blockers reach the record only if we copy them — `run` was
        # built from argv/spec before the result existed, so its blockers are still [].
        run.blockers = list(result.blockers)
        if run.outcome != "timeout":
            run.outcome = result.outcome if result.channel != "none" else (
                "no_result" if rc == 0 else "model_error"
            )
        if rc != 0 and run.outcome == "done":
            # A zero-result run that also exited non-zero is not a success, whatever the
            # agent claimed on its way out.
            run.outcome = "model_error"
        if run.error is None and rc != 0:
            run.error = (stderr or "").strip()[:2000] or f"exit {rc}"

        tx.event("run_end", outcome=run.outcome, exit_code=rc, channel=result.channel)
        ledger.save(run, export=finalize_export)

    return Completed(run=run, result=result, argv=argv.argv, stdout=stdout, stderr=stderr)


def apply_run_context(run: Run, context: dict) -> None:
    """Bind dispatch lineage before first persistence; only known identity fields apply."""
    for field in ("repository_id", "workspace_id", "agent_session_id", "source_revision", "attempt", "parent_run_id", "kind"):
        if hasattr(run, field) and field in context:
            setattr(run, field, context[field])
    run.result = {**run.result, "execution": dict(context.get("execution") or {}),
                  "dispatch": {key: context[key] for key in ("repository_id", "workspace_id", "agent_session_id", "source_revision", "attempt", "parent_run_id", "kind") if key in context}}
