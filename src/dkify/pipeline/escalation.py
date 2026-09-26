"""Escalation for the engine: a failed task runs again, one rung up its kind's chain.

`dkify distributor run` (dkd) has always retried a task that failed for a model reason on
the next model of `escalation_chain.<kind>`, telling it what went wrong. The engine path —
`dkify implement run` (/dk-implement) and `dkify swarm run` (/dk-swarm) — ran ONE attempt
and stopped, so DK-OS-v3's 002 feature, which ran through the engine, never escalated a
single failure. This is the same policy on that path, from the same rules: every decision
below is a call into the shared policy (`dkd/retry_policy.py`, loaded by
`dkify.pipeline.retry_policy.policy()`), never a copy of it.

ONE ATTEMPT = ONE `implement_task` CALL, in the SAME checkout. The FIRST attempt runs
exactly as it would with escalation off: `--force-model`, else the row's `[model:<lane>]`,
else its allocation or routing, else the agent default (`pipeline/model_choice.py`, #414).
The fallback and the chain are consulted only afterwards, to pick a RETRY target. A failed attempt
is saved to `refs/dkify/attempts/<run>/<task>` and rolled back (#259); a reviewer-rejected
attempt is saved and rolled back too — files it created included — when, and only when,
a retry will follow. That decision is made ONCE per attempt, from the attempt's recorded
effective alias and its target, and the same decision drives both the rollback and the
retry. Each attempt is its own ledger record; the earlier one gets `superseded_by` = the
later one's run id, and is mirrored into the main ledger BEFORE a backoff or the next
attempt starts, so an interrupt leaves a consistent ledger. The LAST attempt is the
task's latest record, which the ledger's latest-wins view (#331) reads. Superseded
attempts' refs are left in place (their cleanup is #333).

WHAT DOES NOT ESCALATE
  * `execution.escalate: off` (the default for a config without the key) — `implement_task`
    is called exactly as before, nothing else runs.
  * a kind with no `execution.escalation_chain.<kind>` — the same single call.
  * an operator override: `--force-model` on the command line pins the run, and no task
    in it escalates (#407). A row's `[model:]` marker is NOT a pin — see below.
  * `--no-escalate` (`EscalationSettings.disabled`): one attempt for this run.
  * an outcome the policy does not call retryable (sandbox_violation, conflict,
    budget_halt, reviewer_unavailable, gate_unavailable, rejected, deferred, …).
  * a stop (#349): an `interrupted` attempt, or `agent_process.stopping()`, ends the task.
  * an ENVIRONMENT failure (`classify_environment_failure`): no model fixes a leaked
    PYTHONPATH, a missing gate tool or engine module, or missing credentials — a named
    signature only; any other missing module escalates. The task stops and
    a blocker says why. A 402/429 quota refusal from the AGENT is the exception: back off,
    retry the SAME model once, and stop with a blocker if it refuses again.
  * `execution.max_escalations` reached, or no valid target (below).
  A retry that cannot even be dispatched (a routing refusal, an unknown alias) is recorded
  on the failed attempt and ends the task; it never aborts the batch.

WHERE THE CHAIN COMES FROM. `execution.escalation_chain` in `.dk/config.yaml`, with dkd's
shape (`kind: [lane, …]`, cheap to premium) and, since #414, dkd's vocabulary: lanes,
which each agent CLI resolves through its column of `.dk/models.yaml` (pre-3.0 names are
read as their lane).

WHERE A RETRY GOES FIRST (#414). `--escalate-to <lane>` when given: that lane, one retry,
never below the first — even with `execution.escalate: off`. Else the row's
`[fallback:<lane>]` (a marker, or `/dk-allocate`'s sidecar `fallbacks`) when it is above
the lane that failed; a fallback that does not resolve stops escalation with the reason.
After it, the chain continues from the fallback.

WHERE A RETRY GOES — ONE RUNG, NEVER DOWN. From the first attempt's EFFECTIVE alias, as
recorded on its run (`model_alias`: the alias routing selected). A row's `[model:]` marker
is the chain's STARTING RUNG, as in dkd, where `run_with_escalation` escalates by
replacing the marker (#407): it is the rung when the attempt recorded no alias, and it
never blocks escalation. No alias and no marker (the agent's own default model) has no
known rung: no escalation. On the chain: the next entry after it. Off the chain: the first entry strictly more capable by
`.dk/models.yaml` tier (bulk < cheap < mid < premium); with no known tier, no escalation.
Where both tiers are known a target must be strictly higher, so a chain written out of
order never steps down (and `escalation_warnings` says so). The target must resolve for
the agent in `.dk/models.yaml` and, when `.dk/routing.yaml` exists, be one of its
candidates for that agent; otherwise no escalation, with the reason recorded.

COST. Each retry is a full agent run (plus the reviewer, if one is configured), and
`--budget` applies PER ATTEMPT. A failing task runs at most `1 + max_escalations` attempts,
plus one same-model quota retry: three with the default `max_escalations: 1`.
"""

from __future__ import annotations

import os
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
    """`execution.escalate` / `max_escalations` / `escalation_chain`, read leniently, plus
    this run's operator flags (#414): `--escalate-to <lane>` (`escalate_to`) and
    `--no-escalate` (`disabled`)."""

    enabled: bool = False
    max_escalations: int = 1
    chain: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: `--escalate-to`: a stuck task retries on THIS lane instead of its fallback/chain.
    escalate_to: str | None = None
    #: `--no-escalate`: one attempt per task for this run, whatever the config says.
    disabled: bool = False


def escalation_settings(project_root_or_config, *, escalate_to: str | None = None,
                        no_escalate: bool = False) -> EscalationSettings:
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
    # Lanes (#414): a chain written with pre-3.0 names (`impl-mid`) climbs the same rungs.
    from dkify.agents.models import canonical
    chain = {kind: tuple(canonical(a) for a in aliases) for kind, aliases in declared.items()
             if isinstance(aliases, list) and aliases
             and all(isinstance(a, str) and a for a in aliases)}
    return EscalationSettings(enabled=raw is True or raw == "on", max_escalations=cap,
                              chain=chain, escalate_to=canonical(escalate_to),
                              disabled=bool(no_escalate))


#: Rollback failures `implement_task` writes into `run.error`. After any of them the tree
#: still holds the attempt's work, so another attempt would start on top of it.
_NOT_RESET = ("ROLLBACK REFUSED", "ROLLBACK NOT COMPLETED", "ATTEMPT NOT SAVED")

#: A failed gate's output, as the next attempt sees it: the end, where the error is.
_GATE_TAIL_CHARS = 2_000


def task_kind(project_root: Path, feature: str, task_id: str) -> tuple[str | None, str | None]:
    """`(kind, first lane)` for a row, read the way dkd reads it (the packaged
    `dkd/tasks.py`, so `[kind:]`, `[docs]`, `[intent:verify]`, phase, paths and leading
    verb all count). The lane is the row's `[model:]` marker, else its `/dk-allocate`
    recommendation, as a lane. `(None, None)` when the row cannot be read: no kind, no
    chain."""
    from dkify.pipeline.model_choice import row_lanes

    row = row_lanes(project_root, feature, task_id)
    return row.kind, row.marker or row.recommendation


def _resolvable(alias: str, agent: str, project_root: Path) -> bool:
    from dkify.agents.models import resolve

    try:
        resolve(alias, agent, project_root)
    except Exception:  # noqa: BLE001 — UnknownAlias, or a malformed goose row
        return False
    return True


def _rank(alias: str, project_root: Path) -> int | None:
    """`alias`'s capability band in `.dk/models.yaml` (higher is more capable), or None."""
    from dkify.agents.models import TIERS, tier_of

    try:
        tier = tier_of(alias, project_root)
    except Exception:  # noqa: BLE001 — an unreadable models file ranks nothing
        return None
    return TIERS.index(tier) if tier in TIERS else None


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


def _gate_tools(main: Path, failed_command: str) -> set[str]:
    """Every executable the project's gates invoke, plus the failed gate's own."""
    from dkify.pipeline.gates import load_gates

    tools = _tools(failed_command)
    try:
        for spec in load_gates(main):
            tools |= _tools(spec.command)
    except Exception:  # noqa: BLE001 — unreadable gates: only the failed one counts
        pass
    return tools


def _trusted_roots(root: Path, main: Path) -> list[str]:
    """The project's checkout(s) and venv, as written and resolved (a traceback prints
    whichever the interpreter saw)."""
    from dkify.pipeline.gates import gate_venv_dir, project_environment

    paths = {root, main}
    try:
        venv = gate_venv_dir(main, project_environment(os.environ))
        paths.add(venv)
        # Its interpreter version, so a leaked frame can be told from a same-version env.
        for lib in sorted(Path(venv).glob("lib/python3.*")):
            paths.add(lib)
    except Exception:  # noqa: BLE001 — no venv to trust beyond the checkout
        pass
    out: set[str] = set()
    for path in paths:
        out.add(str(path))
        try:
            out.add(str(Path(path).resolve()))
        except OSError:
            pass
    return sorted(out)


def environment_failure(record: dict, root: Path, *, kind: str | None = None,
                        main: Path | None = None):
    """The attempt's `EnvironmentFailure`, or None. The failed gate's output for a gate
    failure; the agent PROCESS's error and stderr for a `model_error` — never the agent's
    stdout, and never gate or test output for quota or credential words."""
    P = policy()
    outcome = record.get("outcome")
    if outcome == "gate_failed":
        gate = _failed_gate(record)
        if gate is None:
            return None
        text = f"{gate.get('stdout_tail') or ''}\n{gate.get('stderr_tail') or ''}"
        main = main or root
        return P.classify_environment_failure(
            text, source="gate", tools=_gate_tools(main, str(gate.get("command") or "")),
            kind=kind, trusted_roots=_trusted_roots(root, main))
    if outcome == "model_error":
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


def _routing_allows(root: Path, agent: str, alias: str) -> str | None:
    """None when `.dk/routing.yaml` is absent or lists (agent, alias) as a candidate; else
    why not. Routing refuses a `--model` that is not one of its candidates."""
    from dkify.config import ConfigError
    from dkify.config import load as config_load
    from dkify.routing import ROUTING_REL

    if not (root / ROUTING_REL).exists():
        return None
    try:
        data = config_load(ROUTING_REL, root).data or {}
    except ConfigError as exc:
        return f"{ROUTING_REL} could not be read ({exc})"
    from dkify.agents.models import canonical

    rows = data.get("candidates") if isinstance(data, dict) else None
    if any(isinstance(r, dict) and r.get("agent") == agent
           and canonical(r.get("alias")) == canonical(alias) for r in rows or []):
        return None
    return f"{alias!r} is not a .dk/routing.yaml candidate for {agent}"


def _usable(target: str, agent: str, project_root: Path) -> str | None:
    """None when the retry can be dispatched on `target`; else why not."""
    if not _resolvable(target, agent, project_root):
        return f"{target!r} does not resolve for {agent} in .dk/models.yaml"
    return _routing_allows(project_root, agent, target)


def explicit_target(
    target: str, used: str | None, *, agent: str, project_root: Path, what: str,
    tried: set[str | None] = frozenset(),
) -> tuple[str | None, str | None]:
    """`(target, None)` when a named retry lane — a row's `[fallback:]` or the operator's
    `--escalate-to` — may be used after `used` failed: ONE step, never down (where both
    ranks are known it must be strictly more capable), resolvable, routing-allowed. Else
    `(None, why not)`."""
    if target in tried or target == used:
        return None, f"{what} {target!r} is the lane that just failed"
    if used is not None:
        own, theirs = _rank(used, project_root), _rank(target, project_root)
        if own is not None and theirs is not None and theirs <= own:
            return None, (f"{what} {target!r} is not above {used!r}; escalation never "
                          "steps down")
    why = _usable(target, agent, project_root)
    return (None, f"{what}: {why}") if why else (target, None)


def next_target(
    chain: tuple[str, ...], used: str | None, *, kind: str, agent: str,
    project_root: Path, tried: set[str | None] = frozenset(),
) -> tuple[str | None, str | None]:
    """`(alias, None)` — ONE rung above `used` — or `(None, why not)`."""
    P = policy()

    def rank(alias: str) -> int | None:
        return _rank(alias, project_root)

    if not chain:
        return None, f"no escalation_chain.{kind} is configured"
    if used is None:
        return None, ("the attempt ran on the agent's default model, whose rung on "
                      f"escalation_chain.{kind} is unknown; give the row a [model:] marker "
                      "(or use .dk/routing.yaml) to escalate")
    if used in chain:
        targets, reason = P.escalation_targets(chain, used, kind)
        targets = P.never_down(targets, used, rank)
        if not targets and reason is None:
            reason = f"no entry above {used!r} on escalation_chain.{kind} is more capable"
    else:
        targets, reason = P.first_above(chain, used, kind, rank)
    targets = [t for t in targets if t not in tried]
    if not targets:
        return None, reason or f"nothing left to try on escalation_chain.{kind}"
    # The engine's reviewer is another AGENT (`select_reviewer` refuses self-review unless
    # allowed) and escalation never changes the implementing agent, so the [FAMLY] skip
    # (`plan_queue`) has no family to compare against on this path.
    target = targets[0]
    refused = _usable(target, agent, project_root)
    if refused:
        return None, refused
    return target, None


def escalation_warnings(project_root: Path, settings: EscalationSettings) -> list[str]:
    """Chains that repeat an alias or descend in known tier (checked when a run loads the
    config; `escalate` must be on for them to matter)."""
    if not settings.enabled:
        return []
    return policy().chain_warnings(settings.chain, lambda a: _rank(a, project_root))


@dataclass
class _Attempt:
    alias: str | None
    outcome: TaskOutcome
    record: dict


@dataclass
class _Decision:
    retry: bool = False
    model: str | None = None        # the model the retry runs on
    escalates: bool = False         # a model change (counts against the cap)
    reason: str | None = None       # why there is no retry, when there is none
    env: object | None = None       # the environment failure that ended it
    stopped: bool = False           # a stop (#349) began before the retry could start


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
    mirror: Callable[[dict], None] | None = None,
    **kwargs,
) -> TaskOutcome:
    """`implement_task`, then — when escalation is on and the policy says so — again.

    Returns the LAST attempt's outcome, with `prior_run_ids` naming the ones it
    superseded. With escalation off, or no chain for the task's kind, this is exactly one
    `implement_task` call with exactly the arguments given. `mirror(record)` copies one
    attempt's record into the main ledger (a worktree caller passes it); it is called for
    each superseded attempt before the next one starts, and again once it is linked.
    """
    from dkify.ledger import make_run_id
    from dkify.runtime.agent_process import stopping

    sleep = sleep or time.sleep
    root = Path(worktree)
    main = Path(gate_root) if gate_root is not None else root
    settings = settings if settings is not None else escalation_settings(main)

    def single() -> TaskOutcome:
        return _implement.implement_task(root, agent=agent, feature=feature, task_id=task_id,
                                         model=model, gate_root=gate_root, **kwargs)

    if settings.disabled or not (settings.enabled or settings.escalate_to):
        return single()
    from dkify.pipeline.model_choice import row_lanes

    row = row_lanes(main, feature, task_id)
    from dkify.pipeline.model_choice import dkd_only

    marker = next((m for m in (row.marker, row.recommendation)
                   if m and not dkd_only(m, main)), None)  # a dkd-only alias is no rung here
    kind, fallback = row.kind, row.fallback
    chain = tuple(settings.chain.get(kind or "", ()))
    if not (chain or fallback or settings.escalate_to):
        return single()

    P = policy()
    history: list[_Attempt] = []
    tried: set[str | None] = set()
    escalations = 0
    quota_retried = False
    current = model  # the first attempt runs exactly as it would without escalation
    decisions: dict[str, _Decision] = {}

    def decide(record: dict, status: str, cause: str | None, *, after: bool) -> _Decision:
        """Will this attempt be retried, and on what? Asked ONCE per attempt (memoised by
        run id): by `on_rejected` at the moment a reviewer rejects, else after the
        attempt returns. The rollback and the retry both follow the same answer."""
        if status == "done" or not P.is_retryable(P.attempt_outcome(status, cause)):
            return _Decision()  # not the model's failure: today's single answer stands
        if stopping():
            # The stop state is NEVER memoised: a stop can land after the rejection-time
            # answer (during the rollback it asked for), and must still win.
            return _Decision(reason="stopped: no further attempt after an interrupt",
                             stopped=True)
        run_id = str(record.get("run_id") or "")
        if run_id in decisions:
            return decisions[run_id]
        d = _decide(record, status, cause, after=after)
        if run_id:
            decisions[run_id] = d
        return d

    def _decide(record: dict, status: str, cause: str | None, *, after: bool) -> _Decision:
        if status == "done" or not P.is_retryable(P.attempt_outcome(status, cause)):
            return _Decision()  # not the model's failure: today's single answer stands
        if cause == "interrupted":
            return _Decision(reason="stopped: no further attempt after an interrupt")
        if after and any(m in (record.get("error") or "") for m in _NOT_RESET):
            return _Decision(reason="the attempt's work is still in the tree "
                                    "(rollback did not complete)")
        env = environment_failure(record, root, kind=kind, main=main)
        if env is not None:
            if env.retry_later and not quota_retried:
                return _Decision(retry=True, model=current)
            return _Decision(reason=f"environment failure ({env.category}): {env.reason}",
                             env=env)
        if model is not None:
            # #407: only the OPERATOR pins. A row's [model:] marker is a starting rung.
            return _Decision(reason=f"--force-model {model} pins this run; an operator "
                                    "override never escalates")
        # The rung: the alias the attempt recorded, else the row's lane (#407, #414).
        used = record.get("model_alias") or marker or None
        if settings.escalate_to:
            # #414: `--escalate-to` replaces the fallback and the chain — ONE retry, there.
            if escalations:
                return _Decision(reason=f"--escalate-to {settings.escalate_to}: its one "
                                        "retry has run")
            target, why = explicit_target(settings.escalate_to, used, agent=agent,
                                          project_root=main, what="--escalate-to",
                                          tried=tried)
            return (_Decision(retry=True, model=target, escalates=True) if target
                    else _Decision(reason=why))
        if escalations >= settings.max_escalations:
            return _Decision(reason=f"execution.max_escalations "
                                    f"({settings.max_escalations}) reached")
        if fallback and not escalations and fallback not in tried:
            # #414: the row's [fallback:] lane is the FIRST rung — before the chain —
            # unless it is not above the lane that failed (never down).
            target, why = explicit_target(fallback, used, agent=agent, project_root=main,
                                          what="[fallback:]", tried=tried)
            if target:
                return _Decision(retry=True, model=target, escalates=True)
            if "never steps down" not in (why or "") and "just failed" not in (why or ""):
                return _Decision(reason=why)  # named, but unusable: say so, never guess
        target, why = next_target(chain, used, kind=kind or "", agent=agent,
                                  project_root=main, tried=tried | {used})
        if target is None:
            return _Decision(reason=why)
        return _Decision(retry=True, model=target, escalates=True)

    def on_rejected(run) -> bool:
        return decide(run.to_dict(), "reviewer_rejected", None, after=False).retry

    def mirror_record(run_id: str) -> None:
        if mirror is None:
            return
        record = Ledger(root).load(run_id)
        if record is not None:
            mirror(record)

    prior_text = ""
    next_id: str | None = None
    decision = _Decision()
    while True:
        try:
            outcome = _implement.implement_task(
                root, agent=agent, feature=feature, task_id=task_id, model=current,
                gate_root=gate_root, prior_attempts=prior_text,
                escalation_attempt=len(history) + 1 if history else 0,
                on_rejected=on_rejected, **({"run_id": next_id} if next_id else {}),
                # A retry is routed as if the row's marker named its rung, as dkd's
                # `_replace_marker` does; otherwise routing reads the ORIGINAL marker as a
                # pin and refuses the retry's model (#407).
                **({"retry_marker": current} if history and current else {}),
                **kwargs)
        except Exception as exc:
            if not history:
                raise  # the first attempt fails exactly as it always has
            decision = _Decision(reason=f"the retry on {current!r} could not be "
                                        f"dispatched ({type(exc).__name__}: {exc})")
            if next_id and Ledger(root).load(next_id) is not None:
                _supersede(root, history[-1].outcome.run_id, next_id)
                mirror_record(history[-1].outcome.run_id)
            break
        except BaseException:
            # An interrupt DURING a retry: link and mirror whatever the retry recorded.
            if history and next_id and Ledger(root).load(next_id) is not None:
                _supersede(root, history[-1].outcome.run_id, next_id)
                mirror_record(history[-1].outcome.run_id)
                mirror_record(next_id)
            raise
        record = (Ledger(root).load(outcome.run_id) if outcome.run_id else None) or {}
        if history and history[-1].outcome.run_id and outcome.run_id:
            _supersede(root, history[-1].outcome.run_id, outcome.run_id)
            mirror_record(history[-1].outcome.run_id)
        used = record.get("model_alias") or current
        history.append(_Attempt(used, outcome, record))
        tried.add(used)

        decision = decide(record, outcome.status, outcome.cause, after=True)
        if decision.retry and any(m in (record.get("error") or "") for m in _NOT_RESET):
            # Decided at rejection time, but the rollback itself refused: the work is
            # still in the tree, so no retry may start on top of it.
            decision = _Decision(reason="the attempt's work is still in the tree "
                                        "(rollback did not complete)")
        if not decision.retry:
            if decision.env is not None:
                blocker = decision.env.blocker(task_id)
                record_blockers(main, feature, [blocker])
                record["blockers"] = [*(record.get("blockers") or []), blocker]
            break
        if decision.escalates:
            escalations += 1
        else:
            quota_retried = True
        # The attempt is on the main ledger before anything else can be interrupted.
        mirror_record(outcome.run_id)
        if not decision.escalates and not _backoff(
                P.QUOTA_BACKOFF_S if backoff_s is None else backoff_s, sleep):
            decision = _Decision(reason="stopped during the quota backoff", stopped=True)
            break
        if stopping():
            # The last gate before a new agent: after the rollback, after the backoff.
            decision = _Decision(reason="stopped: no further attempt after an interrupt",
                                 stopped=True)
            break
        prior_text = P.render_prior_attempts([
            prior_attempt(i, a.alias, a.record, root) for i, a in enumerate(history, 1)
            if a.record
        ]).replace("[model:", "[model :")  # never read as a routing pin
        current = decision.model
        next_id = make_run_id("dk-implement", agent)

    if decision.stopped and history[-1].outcome.run_id:
        # #349: the retry that a stop prevented is recorded as `interrupted` (never
        # started), superseding the attempt before it, so the task reads as interrupted
        # and a plain re-run resumes it — as if its agent had been stopped mid-run.
        history.append(_interrupted(root, history[-1], agent=agent, feature=feature,
                                    task_id=task_id, model=decision.model or current,
                                    reason=decision.reason or "stopped", kwargs=kwargs))
        mirror_record(history[-2].outcome.run_id)
        mirror_record(history[-1].outcome.run_id)
    final = history[-1]
    reason = decision.reason
    final.outcome.prior_run_ids = [a.outcome.run_id for a in history[:-1] if a.outcome.run_id]
    if len(history) > 1 or reason is not None:
        record = Ledger(root).load(final.outcome.run_id) if final.outcome.run_id else None
        if record:
            if decision.env is not None:
                record["blockers"] = final.record.get("blockers") or []
            env = decision.env
            record["result"] = {**(record.get("result") or {}), "escalation": {
                "attempts": len(history),
                "aliases": [a.alias for a in history],
                "superseded": final.outcome.prior_run_ids,
                "stopped_reason": reason,
                "quota_retried": quota_retried,
                **({"environment": {"category": env.category, "signature": env.signature,
                                    "reason": env.reason}} if env is not None else {}),
            }}
            _upsert(root, record)
        if reason:
            final.outcome.detail = (final.outcome.detail + "; " if final.outcome.detail
                                    else "") + f"escalation stopped: {reason}"
    return final.outcome


def _interrupted(root: Path, prior: _Attempt, *, agent: str, feature: str, task_id: str,
                 model: str | None, reason: str, kwargs: dict) -> _Attempt:
    """The `interrupted` record for a retry a stop kept from starting."""
    from dkify.ledger import Run, make_run_id, utc_now

    now = utc_now()
    run = Run(run_id=make_run_id("dk-implement", agent), command="dk-implement",
              kind="task", parent_run_id=kwargs.get("parent_run_id"), agent=agent,
              model_alias=model, feature=feature, task_id=task_id, started_at=now,
              ended_at=now, outcome="interrupted",
              error=f"{reason}; the escalated retry was not started")
    if kwargs.get("run_context"):
        from dkify.runtime.invoke import apply_run_context
        apply_run_context(run, kwargs["run_context"])
    Ledger(root).save(run, export=False)
    _supersede(root, prior.outcome.run_id, run.run_id)
    outcome = TaskOutcome(task_id, run.run_id, "failed", detail=run.error,
                          cause="interrupted")
    return _Attempt(model, outcome, Ledger(root).load(run.run_id) or {})


def _supersede(root: Path, prior_run_id: str, run_id: str) -> None:
    """`superseded_by` on the earlier attempt's record, in the lane's own ledger (the
    caller's `mirror` copies it into the main one)."""
    record = Ledger(root).load(prior_run_id)
    if record is None:
        return
    record["superseded_by"] = run_id
    _upsert(root, record)
