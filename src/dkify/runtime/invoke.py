"""Running one command through one agent, and recording it.

This is the seam `dk-swarm` and Carbon's speckit-runner each reimplemented in their own
terms. Everything agent-specific lives in the adapter; everything durable lives in the
ledger; this module is the loop between them and nothing else.

Direct API calls share metered reservations through the root run identity. Native
agent budgets remain advisory across processes: adapter flags and reported usage
cannot establish a global ceiling for opaque subscription calls. Each run records
its budget scope and enforcement class alongside the routing decision.
"""

from __future__ import annotations

import os
import subprocess
import json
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
    exit_code: int | None = None


def integration_for(agent):
    if agent == "dkd":
        from dkify.runtime.direct import DirectIntegration
        return DirectIntegration()
    if agent not in INTEGRATIONS:
        raise UnsupportedInvocation(f"unknown agent {agent!r}; known: {', '.join(INTEGRATIONS)}, dkd")
    return INTEGRATIONS[agent]()


def _budget_scope(root: Path, scope: str) -> str:
    """Read authoritative ancestry without creating a store during preview. [NOLOG]"""
    import sqlite3
    from dkify.store.db import db_path
    path = db_path(root)
    if path.exists():
        # Immutable avoids journal creation for a quiescent database. Active WAL
        # must be read through SQLite's read-only snapshot, never ignored.
        wal = Path(str(path) + "-wal")
        query = "?mode=ro" if wal.exists() and wal.stat().st_size else "?mode=ro&immutable=1"
        try:
            with sqlite3.connect(path.resolve().as_uri() + query, uri=True) as con:
                seen = set()
                while scope not in seen:
                    seen.add(scope)
                    row = con.execute("SELECT parent_run_id FROM runs WHERE run_id=?", (scope,)).fetchone()
                    if not row or not row[0]:
                        return scope
                    scope = row[0]
                raise UnsupportedInvocation("Cyclic budget ancestry")
        except sqlite3.Error as exc:
            raise UnsupportedInvocation("Budget ancestry could not be read") from exc
    ledger = Ledger(root)
    seen = set()
    while scope not in seen:
        seen.add(scope)
        path = ledger.run_path(scope)
        if not path.is_file():
            return scope
        try:
            ancestor = json.loads(path.read_text())
            parent = ancestor.get("parent_run_id")
        except (OSError, ValueError, AttributeError) as exc:
            raise UnsupportedInvocation("Budget ancestry could not be read") from exc
        if not parent:
            return scope
        scope = parent
    raise UnsupportedInvocation("Cyclic budget ancestry")


def _app_command_body(project_root: Path, registry, harness: str, command: str) -> str:
    """The body of app command `command`: its SKILL.md, frontmatter stripped."""
    from dkify.app_harness import discover
    from dkify.command_bodies import app_body
    from dkify.commands import strip_frontmatter

    harnesses, _errors = discover(project_root, core_verbs=registry.core_verbs)
    skill = next((k for h in harnesses if h.name == harness for k in h.skills if k.command_id == command), None)
    if skill is None:
        raise UnsupportedInvocation(f"Cannot resolve {command}: harness {harness!r} declares no such skill")
    try:
        _, body = strip_frontmatter(app_body(project_root, skill).text)
    except (OSError, ValueError) as exc:
        raise UnsupportedInvocation(f"Cannot resolve {command}: {exc}") from exc
    return body


def build(
    agent: str,
    command: str,
    *,
    project_root: Path,
    body: str | None = None,
    arguments: str = "",
    model: str | None = None,
    budget_usd: float | None = None,
    timeout_s: int | None = None,
    idle_timeout_s: int | None = None,
    worktree=None,
    resume_token: str | None = None,
    result_schema: dict | None = None,
    run_id: str | None = None,
    parent_run_id: str | None = None,
    run_context: dict | None = None,
    routing_decision=None,
) -> tuple[InvocationSpec, ArgvSpec, Run]:
    """Everything needed to run, without running it.

    Separated so `--dry-run` can print the exact command line, and so a test can assert
    on the argv without a binary present. Nothing here spends anything.

    `timeout_s` (wall) and `idle_timeout_s` default to the project's `execution:` block
    (#373); `0` disables either. An idle limit still None after that is the default
    policy, resolved per agent when it runs (`_idle_policy`).
    """
    from dkify.pin import require

    require(project_root)
    integration_for(agent)
    if timeout_s is None or idle_timeout_s is None:
        from dkify.config import agent_timeouts
        wall, idle = agent_timeouts(Path(project_root))
        timeout_s = wall if timeout_s is None else timeout_s
        idle_timeout_s = idle if idle_timeout_s is None else idle_timeout_s

    # Every selected body must reach the adapter, even with stale installed recipes.
    body_override = True
    managed_body = body is None
    command_owner = None
    if body is None:
        from dkify.command_bodies import body as resolve_body
        from dkify.command_names import command_id
        from dkify.command_registry import Registry
        from dkify.commands import load_catalog, resolve, strip_frontmatter
        from dkify.config import read_config, resolve_profile
        from dkify.scaffold.init import _find_templates_dir
        # Ownership comes from the command registry (spec 015 FR-035, research R5): an
        # unknown ID is refused here, before any agent starts or any run is allocated.
        registry = Registry.build(Path(project_root))
        try:
            command = command_id(command, registry)
        except ValueError as exc:
            raise UnsupportedInvocation(f"{exc}; it is not a core, pack or app command of this project") from None
        owner = registry.resolve(command).owner
        command_owner = str(owner)
        if owner is not None and owner.kind == "app":
            # An app command's one source is the repository's SKILL.md. It is never
            # profile-controlled, so there is no profile admission.
            body = _app_command_body(Path(project_root), registry, owner.name, command)
        else:
            catalog = load_catalog(_find_templates_dir())
            active = resolve(catalog, *resolve_profile(read_config(Path(project_root))),
                             project_root=Path(project_root))
            if command not in {s.name for s in active}:
                raise UnsupportedInvocation(f"{command} is not in the project's profile; dkify profile add {command}")
            try:
                _, body = strip_frontmatter(resolve_body(Path(project_root), command).text)
            except (OSError, ValueError) as exc:
                raise UnsupportedInvocation(f"Cannot resolve {command}: {exc}") from exc

    from dkify.routing import project_decision
    # The pipeline already selected an independent reviewer. Re-routing that call
    # could silently choose the implementer again. [NOLOG]
    decision = routing_decision
    if decision is None and command != "dk.review":
        decision = project_decision(Path(project_root), command, body, arguments, agent, model, budget_usd)
    if decision is not None:
        agent, model = decision.selected.agent, decision.selected.alias
    if agent == "dkd" and budget_usd is None:
        import math
        import yaml
        from dkify.distributor import distributor_config
        path = Path(project_root) / distributor_config(Path(project_root))["config_path"]
        data = yaml.safe_load(path.read_text()) if path.exists() else {}
        if not isinstance(data, dict) or not isinstance(data.get("policy", {}), dict):
            raise UnsupportedInvocation("Direct provider configuration and policy must be mappings")
        budget_usd = data.get("policy", {}).get("budget_usd_per_run")
        if budget_usd is not None and (type(budget_usd) not in (int, float) or not math.isfinite(budget_usd) or budget_usd < 0):
            raise UnsupportedInvocation("Direct provider budget must be finite and nonnegative")
    integration = integration_for(agent)
    if managed_body and agent == "goose":
        body = integration.launch_agent_body(command, body)
    rid = run_id or make_run_id(command, agent)
    ledger = Ledger(project_root)
    scope = _budget_scope(Path(project_root), parent_run_id) if parent_run_id else rid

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
        idle_timeout_s=idle_timeout_s,
        worktree=worktree,
        resume_token=resume_token,
        result_schema=result_schema,
        budget_scope=scope,
        body_override=body_override,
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
    if argv.metadata:
        run.model_id = argv.metadata.get("model")
        run.result["agent_runtime"] = dict(argv.metadata)
    if run_context:
        apply_run_context(run, run_context)
    if decision is not None:
        run.result["routing"] = decision.to_dict()
        run.model_id = decision.selected.model
    if command_owner is not None:
        # Where the registry is authoritative: the wire honours this stamp even if the
        # harness is later deleted, invalid or refused (spec 015 FR-029).
        from dkify.command_registry import OWNER_STAMP
        run.result[OWNER_STAMP] = command_owner
    run.result["budget"] = {"scope": scope, "limit_usd": budget_usd,
                             "enforcement": "metered-reservations" if agent == "dkd" else "advisory"}
    return spec, argv, run


def child_environment(overrides: dict[str, str] | None = None) -> dict[str, str]:
    """The env an agent CLI runs in: this process's, minus the engine's import paths.

    dkd calls `run_headless` IN-PROCESS for CLI agents, so `os.environ` there carries the
    `PYTHONPATH` `dkify distributor run` gave dkd — the engine's whole `sys.path`. The agent
    then runs the project's tests and type checker through its own shell tool, and those
    must not import the engine's stdlib or site-packages (see
    `gates.project_environment`). The integration's own `overrides` go on AFTER the scrub:
    the direct runtime deliberately re-exports the engine paths for the engine code it runs.
    """
    import os

    from dkify.pipeline.gates import project_environment

    return {**project_environment(os.environ), **(overrides or {})}


def run_headless(
    agent: str,
    command: str,
    *,
    project_root: Path,
    **kwargs,
) -> Completed:
    """Hold the installed engine steady for the entire managed invocation. [NOLOG]"""
    from dkify.updater import installation_lock
    with installation_lock(shared=True):
        return _run_headless(agent, command, project_root=project_root, **kwargs)


def _run_headless(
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
    difference between `dk-auto` being resumable and `dk-auto` losing its audit trail
    in memory the way it does today.
    """
    spec, argv, run = build(agent, command, project_root=project_root, **kwargs)
    if run.agent == "goose" and argv.metadata.get("source") == "goose-unresolved":
        raise UnsupportedInvocation(
            "Goose provider/model could not be resolved. Configure goose.provider and "
            "goose.model in .dk/config.yaml, pass --model with a provider/model alias, "
            "or configure Goose / export GOOSE_PROVIDER and GOOSE_MODEL.")
    from contextlib import nullcontext
    from dkify.enrollment import automatic_session
    context = kwargs.get("run_context") or {}
    with (nullcontext(None) if context.get("agent_session_id") else automatic_session(project_root, run.agent)) as session:
        if session:
            from dkify.pipeline.gitops import head_sha
            apply_run_context(run, {**context, "repository_id": session.repository_id,
                                    "workspace_id": session.workspace_id, "agent_session_id": session.session_id,
                                    "source_revision": head_sha(project_root)})
        completed = _execute_headless(spec, argv, run, command=command, project_root=project_root,
                                      writes=writes, finalize_export=finalize_export)
        if session:
            session.finish("completed" if completed.result.outcome == "done" else "failed")
        return completed


def _execute_headless(spec, argv, run, *, command, project_root, writes, finalize_export):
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
        command=command,
    )

    ledger = Ledger(project_root)
    ledger.save(run, export=finalize_export)

    integration = integration_for(run.agent)

    for path, content in argv.prewrite.items():
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)

    with ledger.transcript(run.run_id) as tx:
        tx.event("run_start", command=command, agent=run.agent, argv=argv.argv, model=run.model_id or spec.model, agent_runtime=argv.metadata)
        try:
            return _await_agent(spec, argv, run, tx, ledger, integration, command=command,
                                writes=writes, finalize_export=finalize_export)
        except BaseException as exc:
            # #349: whatever ends this invocation early — a signal, a second Ctrl-C, an
            # error reading the result — the record says so. `ended_at=null` with no
            # error is how the reported run looked to every reader afterwards.
            if run.ended_at is None:
                from dkify.runtime.agent_process import describe, is_interrupt
                run.outcome = "interrupted" if is_interrupt(exc) else "model_error"
                run.error = describe(exc)
                run.ended_at = utc_now()
                from dkify.runtime.agent_process import shielded
                with shielded():
                    try:
                        tx.event("interrupted" if is_interrupt(exc) else "exception", error=run.error)
                    finally:
                        ledger.save(run, export=finalize_export)
            raise


def _await_agent(spec, argv, run, tx, ledger, integration, *, command, writes, finalize_export):
    """Run the agent to completion and close the record. The caller owns early exits."""
    from dkify.runtime import agent_process
    cancelled = False
    timeout_error = None
    idle_s, activity, armed, after_run = _idle_policy(spec, argv, integration, tx)
    try:
        try:
            stdout, stderr, rc, cancelled = agent_process.run(
                argv.argv,
                cwd=str(argv.cwd) if argv.cwd else None,
                input=argv.stdin,
                timeout=spec.timeout_s or None,
                env=child_environment(argv.env),
                idle_timeout=idle_s or None,
                activity=activity,
                armed=armed,
            )
        finally:
            after_run()
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        rc = 124
        run.outcome = "timeout"
        # #373: `timeout` is the one wire outcome for both; the reason tells them apart in
        # the record (`result.timeout`), the transcript event, and the error the run
        # message and the implement table print.
        reason = getattr(exc, "reason", "wall")
        limit = idle_s if reason == "idle" else spec.timeout_s
        run.result["timeout"] = {"reason": reason, "limit_s": limit}
        timeout_error = (f"timeout (idle): no output, file change or CPU use for {limit}s"
                         if reason == "idle" else f"timeout (wall): ran longer than {limit}s")
        run.error = timeout_error
        tx.event("timeout", reason=reason, timeout_s=limit)
    except FileNotFoundError:
        run.outcome = "model_error"
        run.error = f"{integration.cli_binary} is not on PATH"
        run.ended_at = utc_now()
        ledger.save(run, export=finalize_export)
        tx.event("exception", error=run.error)
        return Completed(run=run, result=Result(run_id=run.run_id, command=command), argv=argv.argv)

    if cancelled:
        # `terminate_all` stopped it because the process running it was interrupted — a
        # dkd wave or swarm lane whose main thread took the Ctrl-C (#349 fix round 1).
        # Recorded before anything reads its output: a half-written envelope or result
        # from an agent stopped mid-run must not turn the stop into an agent failure.
        return _cancelled(run, tx, ledger, stdout, stderr, rc, command=command, argv=argv,
                          finalize_export=finalize_export)

    try:
        envelope = integration.parse_envelope(stdout, stderr, rc)
        result = read_result(
            spec.result_path,
            stdout,
            run_id=run.run_id,
            command=command,
            writes=writes,
            workdir=argv.cwd,
        )
    except Exception:
        if run.outcome != "timeout":
            raise
        # A timeout's partial output is worth reading, but failing to read it must not
        # let the early-exit handler relabel the timeout as `model_error` (#363, Bugbot).
        return _closed_unparsed(run, tx, ledger, stdout, stderr, rc, command=command,
                                argv=argv, finalize_export=finalize_export, outcome="timeout",
                                error=f"{timeout_error}; its output could not be read")

    run.ended_at = utc_now()
    run.turns = envelope.turns
    # Five disjoint counts (FR-001). An adapter that cannot see the prompt cache leaves
    # its two counts None, so a non-Claude run records them null, never 0.
    run.tokens = TokenUsage(
        prompt=envelope.prompt_tokens, completion=envelope.completion_tokens,
        thinking=envelope.thinking_tokens, cache_read=envelope.cache_read_tokens,
        cache_write=envelope.cache_write_tokens,
    )
    run.cost_actual_usd = envelope.total_cost_usd
    run.session_token = envelope.session_id
    # The model that ran, in the agent's own words (DKOSPLAT-85). A routed run keeps the
    # id routing chose: `routing._history` finds its evidence by exactly that id.
    if envelope.model_id and "routing" not in run.result:
        run.model_id = envelope.model_id
    run.result_channel = result.channel
    run.result = {**run.result, "reported_outcome": result.outcome, "summary": result.summary,
                   "artifacts": [a.path for a in result.artifacts], "payload": result.payload}
    # Record-only, never projected (contracts/dk.run.v3.md). Which envelope summary the
    # counts came from (FR-002), and, for a resumed session, that the agent reported the
    # whole session's usage rather than this run's alone (FR-004). Absent otherwise.
    if envelope.usage_source is not None:
        run.result["usage_source"] = envelope.usage_source
    if spec.resume_token:
        run.result["usage_basis"] = "session-cumulative"
    _capture_compactions(spec, run, tx, integration, ledger.project_root)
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

    from dkify.ledger.store import redact_text as redact
    tail_limit = 16_384 if run.outcome in ("no_result", "model_error", "timeout") else 2_048
    run.result["diagnostics"] = {
        "stdout_tail": redact((stdout or "")[-tail_limit:]),
        "stderr_tail": redact((stderr or "")[-tail_limit:]),
        "retention": "degraded" if tail_limit > 2_048 else "normal",
        "native_session": envelope.session_id,
        "models": list(envelope.models),
        "blocking_questions": result.payload.get("questions")
        if isinstance(result.payload, dict) else None,
    }

    tx.event("run_end", outcome=run.outcome, exit_code=rc, channel=result.channel)
    ledger.save(run, export=finalize_export)

    return Completed(run=run, result=result, argv=argv.argv, stdout=stdout, stderr=stderr, exit_code=rc)


def _capture_compactions(spec, run, tx, integration, project_root) -> None:
    """Fill `run.compactions`, `result.compaction` and `extensions` at close (017 B10).

    Claude only: `session_logs` is the transcript fallback and the recorder hooks ride in
    Claude's per-run settings file, so another agent has nothing to read and its
    `compactions` stays None (unknown) without an event. Needs `ended_at` and
    `session_token` set: the re-read windows are cut from the record.

    Blind (no valid hook event, no readable transcript) is `compactions = None` plus a
    `compaction_capture_unavailable` event, never `[]` (FR-011). Each malformed line is
    one `compaction_event_dropped` carrying its file kind and line number, nothing of its
    content (FR-013, FR-014). A reader error is blindness too: it never fails the close.
    Only integers, triggers and timestamps reach the record. [ZVAL] [LOUD] [PRIVY] [NOLOG]
    """
    from dkify.agents.runtime import Unmeasured
    from dkify.runtime.compaction import count_rereads, events_path, read_compactions

    run.extensions = []   # nothing loads an extension yet (FR-021); C11 stamps Context Mode
    session_logs = getattr(integration, "session_logs", None)
    if session_logs is None:
        return
    try:
        try:
            transcripts = session_logs(run.session_token)
        except Unmeasured:
            transcripts = []
        capture = read_compactions(events_path(Path(spec.result_path).absolute().parent),
                                   transcripts, run.started_at)
        compactions = capture.compactions
        if compactions and capture.summary["source"] == "transcript":
            counts = count_rereads(integration, run.to_dict(), Path(project_root),
                                   [entry["at"] for entry in compactions])
            for entry, count in zip(compactions, counts):
                entry["rereads_after"] = count
    except Exception as exc:   # the close must not fail on a reader bug
        run.compactions = None
        run.result.pop("compaction", None)
        tx.event("compaction_capture_unavailable", reason="reader_error",
                 error=type(exc).__name__)
        return
    for dropped in capture.dropped:
        tx.event("compaction_event_dropped", file=dropped.file, line=dropped.line)
    run.compactions = compactions
    if compactions is None:
        tx.event("compaction_capture_unavailable", reason="no_hook_event_or_transcript")
    else:
        run.result["compaction"] = capture.summary


def _idle_policy(spec, argv, integration, tx):
    """`(idle_s, activity, armed, after)` for this agent, and one `idle_timeout` event (#373).

    An explicit `execution.idle_timeout_s` applies to every agent that runs as a child
    this process can watch. Unset, the idle stop (900s, above claude's 600s Bash maximum)
    is armed only when the agent has a live signal — output that streams, or a transcript
    probe (claude's session log) — because a false kill of legitimate work is worse than
    a slow hang, and an agent that buffers its output until it exits looks exactly like a
    hung one. Such an agent keeps the wall clock only, and the event says why. Probes are
    built BEFORE the agent starts, so their baselines predate it. `after()` records, once
    the run is over, a transcript probe that never found its log.
    """
    from dkify.config.registry import DEFAULT_AGENT_IDLE_TIMEOUT_S
    from dkify.runtime import agent_process

    signal = getattr(integration, "idle_signal", None)
    signal = signal(spec, argv) if signal else None
    make_probe = getattr(integration, "transcript_probe", None)
    try:
        transcript = make_probe(spec, argv) if make_probe else None
    except Exception:
        transcript = None  # best effort: no probe only means less evidence of life
    armed = None
    if not getattr(integration, "idle_timeout_supported", True):
        idle, why = 0, ("the direct provider loop runs its model calls in-process and "
                        "bounds itself by its own per-task wall clock; there is no agent "
                        "child to watch, so the idle stop is not armed")
    elif spec.idle_timeout_s is not None:
        idle = spec.idle_timeout_s
        why = "execution.idle_timeout_s is set" if idle else "execution.idle_timeout_s is 0"
    elif signal == "transcript" and transcript is None:
        idle, why = 0, "the agent's transcript could not be located"
    elif signal:
        idle, why = DEFAULT_AGENT_IDLE_TIMEOUT_S, f"default; liveness from {signal}"
        if signal == "transcript":
            # Counted only once the log exists: a log in another config dir (a different
            # CLAUDE_CONFIG_DIR) would otherwise leave nothing to see and look idle.
            armed = getattr(transcript, "found", None)
            why += "; counted from when the session log is first found"
    else:
        idle = 0
        why = (f"{integration_label(integration)} buffers its output until it exits and has "
               "no transcript probe, so a silent working agent cannot be told from a hung "
               "one; wall timeout only (set execution.idle_timeout_s to arm it anyway)")
    tx.event("idle_timeout", armed=bool(idle), limit_s=idle, signal=signal, reason=why)

    # A capped walk says nothing, so it must not hide the other signals (Bugbot on #396):
    # it counts as alive only when it is the agent's sole signal.
    cpu_readable = agent_process.group_cpu_seconds(os.getpgid(0)) is not None
    others = [name for name, on in (("output", signal == "stdout"),
                                    ("transcript", transcript is not None),
                                    ("cpu", cpu_readable)) if on]

    def too_large(path):
        head = (f"{path} has more than {agent_process.MTIME_WALK_LIMIT} entries: too large "
                "to watch for writes")
        reason = (f"{head}; file changes are ignored and {', '.join(others)} decide idleness"
                  if others else
                  f"{head}, and it is the only signal: the agent is treated as alive, so "
                  "only the wall clock can stop it")
        tx.event("idle_timeout", armed=bool(idle), limit_s=idle, signal="tree",
                 tree_only=not others, reason=reason)

    tree = agent_process.tree_activity([argv.cwd or spec.cwd], on_too_large=too_large,
                                       too_large_is_alive=not others)

    def activity():
        marks = (tree(), transcript() if transcript else None)
        return agent_process.ALIVE if agent_process.ALIVE in marks else marks

    def after():
        if armed is not None and not armed():
            tx.event("idle_timeout", armed=False, limit_s=idle, signal=signal,
                     reason="the agent's session log was never found (is CLAUDE_CONFIG_DIR "
                            "different for the agent?), so the idle stop never started")

    return idle, activity, armed, after


def integration_label(integration) -> str:
    return getattr(integration, "key", None) or getattr(integration, "cli_binary", "the agent")


def _cancelled(run, tx, ledger, stdout, stderr, rc, *, command, argv, finalize_export) -> Completed:
    """Close the record of an agent `terminate_all` stopped, without parsing its output."""
    return _closed_unparsed(run, tx, ledger, stdout, stderr, rc, command=command, argv=argv,
                            finalize_export=finalize_export, outcome="interrupted",
                            error="agent stopped: the process running it was interrupted")


def _closed_unparsed(run, tx, ledger, stdout, stderr, rc, *, command, argv, finalize_export,
                     outcome: str, error: str) -> Completed:
    """Close a record with `outcome` and `error` without trusting the agent's output."""
    from dkify.ledger.store import redact_text as redact
    run.outcome = outcome
    run.error = error
    run.ended_at = utc_now()
    run.result["diagnostics"] = {
        "stdout_tail": redact((stdout or "")[-2_048:]),
        "stderr_tail": redact((stderr or "")[-2_048:]),
        "retention": "normal",
    }
    tx.event(outcome, error=run.error, exit_code=rc)
    ledger.save(run, export=finalize_export)
    return Completed(run=run, result=Result(run_id=run.run_id, command=command), argv=argv.argv,
                     stdout=stdout, stderr=stderr, exit_code=rc)


def apply_run_context(run: Run, context: dict) -> None:
    """Bind dispatch lineage before first persistence; only known identity fields apply."""
    for field in ("repository_id", "workspace_id", "agent_session_id", "source_revision", "attempt", "parent_run_id", "kind"):
        if hasattr(run, field) and field in context:
            setattr(run, field, context[field])
    run.result = {**run.result, "execution": dict(context.get("execution") or {}),
                  "dispatch": {key: context[key] for key in ("repository_id", "workspace_id", "agent_session_id", "source_revision", "attempt", "parent_run_id", "kind") if key in context}}
