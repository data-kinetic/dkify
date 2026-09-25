"""Escalation for the engine: a failed task runs again, one rung up its kind's chain.

`dkify distributor run` (dkd) has always retried a task that failed for a model reason on
the next model of `escalation_chain.<kind>`, telling it what went wrong. The engine path —
`dkify implement run` (/dk-implement) and `dkify swarm run` (/dk-swarm) — ran ONE attempt
and stopped, so DK-OS-v3's 002 feature, which ran through the engine, never escalated a
single failure. This is the same policy on that path, from the same rules: every decision
below is a call into the shared policy (`dkd/retry_policy.py`, loaded by
`dkify.pipeline.retry_policy.policy()`), never a copy of it.

ONE ATTEMPT = ONE `implement_task` CALL, in the SAME checkout. The engine already saves a
failed attempt to `refs/dkify/attempts/<run>/<task>` and rolls the tree back (#259); a
reviewer-rejected attempt is saved and rolled back too when another attempt will follow
(`rollback_rejected`). So the next attempt starts from the task's pre-state, in the lane's
own worktree — swarm lanes escalate independently, and sequential implement escalates
inside its per-task worktree. Each attempt is its own ledger record; the earlier one gets
`superseded_by` = the later one's run id, and the LAST attempt is the task's latest record,
which is what the ledger's latest-wins view (#331) reads.

WHAT DOES NOT ESCALATE
  * `execution.escalate: off` (the default for a config without the key) — `implement_task`
    is called exactly as before, nothing else runs.
  * a kind with no `execution.escalation_chain.<kind>` — the same single call.
  * an outcome the policy does not call retryable (sandbox_violation, conflict,
    budget_halt, reviewer_unavailable, gate_unavailable, rejected, deferred, …).
  * a stop (#349): an `interrupted` attempt, or `agent_process.stopping()`, ends the task.
  * an ENVIRONMENT failure (`classify_environment_failure`): no model fixes a leaked
    PYTHONPATH, a missing gate tool or a missing credential. The task stops and a blocker
    says why. A 402/429 quota refusal is the exception: back off, retry the SAME model
    once, and stop with a blocker if it refuses again.
  * `execution.max_escalations` reached, or nothing above the used alias on the chain.

WHERE THE CHAIN COMES FROM. `execution.escalation_chain` in `.dk/config.yaml`, with dkd's
shape (`kind: [alias, …]`, cheap to premium) but in `.dk/models.yaml` aliases — the names
the agent CLIs resolve. dkd's own `escalation_chain` (`.dk/distributor.yaml`) names
distributor-registry aliases, which `claude --model` cannot take.

WHICH RUNG A TASK STARTS ON — the attempt's EFFECTIVE alias, recorded as the run's
`model_alias`: `--model` if given; else the row's `[model:]` marker; else, without
`.dk/routing.yaml`, the kind's base lane (the chain's first entry), which the attempt then
really runs on; else the alias routing selected. An unpinned task therefore runs on a named
rung instead of the agent's unnamed default, and escalates exactly one rung from there.

WHERE IT GOES — ONE RUNG PER ESCALATION. An effective alias on the chain moves to the next
entry after it. One NOT on the chain moves to the first entry strictly more capable than
it by `.dk/models.yaml` tier (bulk < cheap < mid < premium); when its tier is unknown, to
the first entry that is not the same alias (`retry_policy.first_above`). Never further:
with `max_escalations: 1` a cheap-lane task gets the next rung, not the top.
"""

from __future__ import annotations

import shlex
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from dkify.config import read_config
from dkify.ledger import Ledger
from dkify.pipeline import gitops
from dkify.pipeline import implement as _implement
from dkify.pipeline.implement import TaskOutcome, record_blockers
from dkify.pipeline.retry_policy import packaged_dkd_module, policy


@dataclass(frozen=True)
class EscalationSettings:
    """`execution.escalate` / `max_escalations` / `escalation_chain`, read leniently."""

    enabled: bool = False
    max_escalations: int = 1
    chain: dict[str, tuple[str, ...]] = field(default_factory=dict)


def escalation_settings(project_root_or_config) -> EscalationSettings:
    """The engine's escalation settings, from `.dk/config.yaml` `execution:`.

    Lenient like `dkify.config.agent_timeouts`: a missing block or key gets the default,
    and so does a value of the wrong shape — `dkify config validate` is what REPORTS that;
    this declines to die on it. `escalate` absent is OFF (a config written before the key
    existed keeps its single attempt); a bare YAML `on` (which PyYAML reads as True) is on.
    A kind with no chain, or an unreadable one, has none: escalation there is a no-op.
    """
    from dkify.config.registry import DEFAULT_MAX_ESCALATIONS

    config = (project_root_or_config if isinstance(project_root_or_config, dict)
              else read_config(project_root_or_config))
    block = config.get("execution")
    block = block if isinstance(block, dict) else {}
    raw = block.get("escalate", "off")
    cap = block.get("max_escalations", DEFAULT_MAX_ESCALATIONS)
    cap = cap if type(cap) is int and cap >= 0 else DEFAULT_MAX_ESCALATIONS
    chains = block.get("escalation_chain")
    chains = chains if isinstance(chains, dict) else {}
    # One read per implementer kind (dkd's IMPLEMENTER_KINDS), the keys the registry declares.
    declared = {"setup": chains.get("setup"), "code": chains.get("code"),
                "test": chains.get("test"), "docs": chains.get("docs"),
                "refactor": chains.get("refactor")}
    chain = {kind: tuple(aliases) for kind, aliases in declared.items()
             if isinstance(aliases, list) and aliases
             and all(isinstance(a, str) and a for a in aliases)}
    return EscalationSettings(enabled=raw is True or raw == "on", max_escalations=cap,
                              chain=chain)


#: Rollback failures `implement_task` writes into `run.error`. After any of them the tree
#: still holds the attempt's work, so another attempt would start on top of it.
_NOT_RESET = ("ROLLBACK REFUSED", "ROLLBACK NOT COMPLETED", "ATTEMPT NOT SAVED")

#: A failed gate's output, as the next attempt sees it: the end, where the error is.
_GATE_TAIL_CHARS = 2_000


def task_kind(project_root: Path, feature: str, task_id: str) -> tuple[str | None, str | None]:
    """`(kind, [model:] pin)` for a row, read the way dkd reads it (the packaged
    `dkd/tasks.py`, so `[kind:]`, `[docs]`, `[intent:verify]`, phase, paths and leading
    verb all count). `(None, None)` when the row cannot be read: no kind, no chain."""
    path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
    try:
        rows = packaged_dkd_module("tasks").parse_tasks_md(
            path.read_text(encoding="utf-8"), feature=feature)
    except Exception:  # noqa: BLE001 — an unreadable row is "no chain", never a crash
        return None, None
    for row in rows:
        if row.task_id == task_id:
            return row.kind, row.model_marker
    return None, None


def _resolvable(alias: str, agent: str, project_root: Path) -> bool:
    from dkify.agents.models import resolve

    try:
        resolve(alias, agent, project_root)
    except Exception:  # noqa: BLE001 — UnknownAlias, or a malformed goose row
        return False
    return True


def next_target(
    chain: tuple[str, ...], used: str | None, *, kind: str, agent: str,
    project_root: Path, tried: set[str | None],
) -> tuple[str | None, str | None]:
    """`(alias, None)` to escalate to, or `(None, why not)`."""
    P = policy()
    if used is not None and used not in chain:
        targets, reason = P.first_above(chain, used, kind,
                                        lambda alias: _rank(alias, project_root))
    else:
        targets, reason = P.escalation_targets(chain, used, kind)
    fresh = [t for t in targets if t not in tried]
    usable = [t for t in fresh if _resolvable(t, agent, project_root)]
    if fresh and not usable and reason is None:
        reason = (f"no alias above {used or 'the default model'!r} on escalation_chain."
                  f"{kind} resolves for {agent} in .dk/models.yaml")
    # The engine's reviewer is another AGENT (`select_reviewer` refuses self-review unless
    # it is allowed), and escalation never changes the implementing agent, so reviewer
    # independence holds by construction: there is no family to skip against.
    queue, _skipped, reason = P.plan_queue(
        usable, used_alias=used, kind=kind, reviewer_family=None,
        family_of=lambda alias: None, stopped_reason=reason)
    queue = P.cap_queue(queue, 1)
    if not queue:
        return None, reason or f"nothing left to try on escalation_chain.{kind}"
    return queue[0], None


def _rank(alias: str, project_root: Path) -> int | None:
    """`alias`'s capability band in `.dk/models.yaml` (higher is more capable), or None."""
    from dkify.agents.models import TIERS, tier_of

    try:
        tier = tier_of(alias, project_root)
    except Exception:  # noqa: BLE001 — an unreadable models file ranks nothing
        return None
    return TIERS.index(tier) if tier in TIERS else None


def _local_packages(root: Path) -> set[str]:
    """Top-level Python packages on disk in `root` and `root/src`."""
    names: set[str] = set()
    for base in (root, root / "src"):
        try:
            entries = list(base.iterdir()) if base.is_dir() else []
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir() and (entry / "__init__.py").is_file():
                names.add(entry.name)
    return names


def _tools(command: str) -> set[str]:
    """The executables a gate command names (basenames), for the tool-missing rule."""
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    return {Path(w).name for w in words if w and not w.startswith("-") and "=" not in w}


def _failed_gate(record: dict) -> dict | None:
    return next((g for g in record.get("gates") or []
                 if isinstance(g, dict) and g.get("exit_code") not in (0, None)), None)


def environment_failure(record: dict, root: Path):
    """The attempt's `EnvironmentFailure`, or None. Gate output for a gate failure, the
    agent's error and stderr for an agent failure — never the agent's stdout."""
    P = policy()
    outcome = record.get("outcome")
    if outcome == "gate_failed":
        gate = _failed_gate(record)
        if gate is None:
            return None
        text = f"{gate.get('stdout_tail') or ''}\n{gate.get('stderr_tail') or ''}"
        return P.classify_environment_failure(
            text, source="gate", local_packages=_local_packages(root),
            tools=_tools(str(gate.get("command") or "")))
    if outcome in P.ESCALATING_CAUSES:
        diagnostics = (record.get("result") or {}).get("diagnostics") or {}
        text = f"{record.get('error') or ''}\n{diagnostics.get('stderr_tail') or ''}"
        return P.classify_environment_failure(text, source="agent")
    return None


def prior_attempt(index: int, alias: str | None, record: dict, root: Path):
    """One finished attempt as the next attempt's prompt describes it (shared renderer)."""
    P = policy()
    outcome = str(record.get("outcome") or "failed")
    result = record.get("result") or {}
    ref = (result.get("recovery") or {}).get("ref")
    diff = gitops.saved_attempt_diff(root, ref) if ref else ""
    if outcome == "reviewer_rejected":
        verdict = (result.get("reviewer") or {}).get("verdict") or {}
        blockers = tuple(verdict.get("blockers") or record.get("blockers") or ())
        label = "Reviewer blockers:"
    elif outcome == "gate_failed" and _failed_gate(record) is not None:
        gate = _failed_gate(record)
        tail = f"{gate.get('stdout_tail') or ''}\n{gate.get('stderr_tail') or ''}".strip()
        tail = tail[-_GATE_TAIL_CHARS:]
        blockers = (f"gate `{gate.get('name')}` (`{gate.get('command')}`) exited "
                    f"{gate.get('exit_code')}" + (f":\n{tail}" if tail else ""),)
        label = "Failed gate:"
    else:
        blockers = (str(record.get("error") or outcome),)
        label = "Failure:"
    return P.PriorAttempt(
        attempt_index=index, alias=alias or "agent default", outcome=outcome,
        blockers=blockers, top_error_pattern=P.top_error_pattern(outcome),
        diff=diff or None, tree_reset=True, snapshot_ref=ref, blockers_label=label)


def _upsert(root: Path, record: dict) -> None:
    from dkify.store.runs import upsert_payload

    upsert_payload(root, record, source="implement-escalation")


def _backoff(seconds: int, sleep: Callable[[float], None]) -> bool:
    """Wait `seconds`, a second at a time, giving up the moment a stop begins."""
    from dkify.runtime.agent_process import stopping

    for step in range(max(0, int(seconds))):
        if stopping():
            return False
        sleep(min(1.0, seconds - step))
    return not stopping()


@dataclass
class _Attempt:
    alias: str | None
    outcome: TaskOutcome
    record: dict


def implement_task_escalating(
    worktree: Path,
    *,
    agent: str,
    feature: str,
    task_id: str,
    model: str | None = None,
    gate_root: Path | None = None,
    settings: EscalationSettings | None = None,
    sleep: Callable[[float], None] | None = None,
    backoff_s: int | None = None,
    **kwargs,
) -> TaskOutcome:
    """`implement_task`, then — when escalation is on and the policy says so — again.

    Returns the LAST attempt's outcome, with `prior_run_ids` naming the ones it
    superseded. With escalation off, or no chain for the task's kind, this is exactly one
    `implement_task` call with exactly the arguments given.
    """
    from dkify.runtime.agent_process import stopping

    sleep = sleep or time.sleep
    root = Path(worktree)
    main = Path(gate_root) if gate_root is not None else root
    settings = settings if settings is not None else escalation_settings(main)

    def single() -> TaskOutcome:
        return _implement.implement_task(root, agent=agent, feature=feature, task_id=task_id,
                                         model=model, gate_root=gate_root, **kwargs)

    if not settings.enabled:
        return single()
    kind, pin = task_kind(main, feature, task_id)
    chain = tuple(settings.chain.get(kind or "", ()))
    if not chain:
        return single()
    routed = (main / ".dk" / "routing.yaml").exists()
    if pin and model is None and routed:
        # Routing refuses a `--model` that disagrees with the row's pin, so an escalated
        # attempt could not run: the pin is the operator's choice, and it stands.
        return single()

    P = policy()
    history: list[_Attempt] = []
    tried: set[str | None] = set()
    escalations = 0
    quota_retried = False
    # The effective alias of the first attempt (see the module docstring). Without routing,
    # an unpinned task runs on its kind's base lane so its rung is a known one.
    current = model or pin or (None if routed else chain[0])
    prior_text = ""
    stopped_env = None  # the environment failure that ended it, if one did
    reason: str | None = None
    while True:
        upcoming = None
        if escalations < settings.max_escalations:
            upcoming, _ = next_target(chain, current, kind=kind, agent=agent,
                                      project_root=main, tried=tried | {current})
        outcome = _implement.implement_task(
            root, agent=agent, feature=feature, task_id=task_id, model=current,
            gate_root=gate_root, prior_attempts=prior_text,
            escalation_attempt=len(history) + 1 if history else 0,
            # Save and roll back a rejected attempt only when another may follow; the
            # last one keeps today's behaviour (retained in the tree for recover).
            rollback_rejected=upcoming is not None, **kwargs)
        record = (Ledger(root).load(outcome.run_id) if outcome.run_id else None) or {}
        used = current or record.get("model_alias")
        if history and history[-1].outcome.run_id and outcome.run_id:
            _supersede(root, history[-1].outcome.run_id, outcome.run_id)
        history.append(_Attempt(used, outcome, record))
        tried.add(used)

        if outcome.status == "done":
            break
        if not P.is_retryable(P.attempt_outcome(outcome.status, outcome.cause)):
            break  # not the model's failure: today's single answer stands
        if stopping() or outcome.cause == "interrupted":
            reason = "stopped: no further attempt after an interrupt"
            break
        if any(marker in (record.get("error") or "") for marker in _NOT_RESET):
            reason = "the attempt's work is still in the tree (rollback did not complete)"
            break
        env = environment_failure(record, root)
        if env is not None:
            if env.retry_later and not quota_retried:
                quota_retried = True
                if not _backoff(P.QUOTA_BACKOFF_S if backoff_s is None else backoff_s,
                                sleep):
                    reason = "stopped during the quota backoff"
                    break
                next_model = current  # the same model, once: capacity, not capability
            else:
                stopped_env = env
                reason = f"environment failure ({env.category}): {env.reason}"
                blocker = env.blocker(task_id)
                record_blockers(main, feature, [blocker])
                record["blockers"] = [*(record.get("blockers") or []), blocker]
                break
        else:
            if escalations >= settings.max_escalations:
                reason = f"execution.max_escalations ({settings.max_escalations}) reached"
                break
            next_model, reason = next_target(chain, used, kind=kind, agent=agent,
                                             project_root=main, tried=tried)
            if next_model is None:
                break
            escalations += 1
        prior_text = P.render_prior_attempts([
            prior_attempt(i, a.alias, a.record, root) for i, a in enumerate(history, 1)
            if a.record
        ]).replace("[model:", "[model :")  # never read as a routing pin
        current = next_model

    final = history[-1]
    final.outcome.prior_run_ids = [a.outcome.run_id for a in history[:-1] if a.outcome.run_id]
    if len(history) > 1 or reason is not None:
        record = final.record
        if record:
            record["result"] = {**(record.get("result") or {}), "escalation": {
                "attempts": len(history),
                "aliases": [a.alias for a in history],
                "superseded": final.outcome.prior_run_ids,
                "stopped_reason": reason,
                "quota_retried": quota_retried,
                **({"environment": {"category": stopped_env.category,
                                    "signature": stopped_env.signature,
                                    "reason": stopped_env.reason}}
                   if stopped_env is not None else {}),
            }}
            _upsert(root, record)
        if reason:
            final.outcome.detail = (final.outcome.detail + "; " if final.outcome.detail
                                    else "") + f"escalation stopped: {reason}"
    return final.outcome


def _supersede(root: Path, prior_run_id: str, run_id: str) -> None:
    """`superseded_by` on the earlier attempt's record, in the lane's own ledger (the
    caller mirrors both records into the main one)."""
    record = Ledger(root).load(prior_run_id)
    if record is None:
        return
    record["superseded_by"] = run_id
    _upsert(root, record)
