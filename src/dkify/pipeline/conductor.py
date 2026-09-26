"""Durable supervisor over implement/swarm execution."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.implement import DEPENDENCY_UNMET, implement_feature, task_view
from dkify.pipeline.swarm import plan_waves, run_swarm


class ConductorError(RuntimeError):
    pass


def run_conductor(root: Path, *, feature: str, agent: str, model: str | None = None,
                  budget_usd: float | None = None, strategy: str = "auto",
                  resume_run_id: str | None = None,
                  on_notice: Callable[[str], None] | None = None) -> tuple[str, str]:
    root = Path(root)
    ledger = Ledger(root)
    if resume_run_id:
        current = ledger.load(resume_run_id)
        if current is None or current.get("command") not in ("dk-conductor", "dk.conductor"):
            raise ConductorError(f"no conductor run {resume_run_id}")
        run_id = resume_run_id
        started = datetime.fromisoformat(current["started_at"]) if current.get("started_at") else utc_now()
        if (current.get("result") or {}).get("cancel_requested"):
            raise ConductorError("conductor cancellation was requested; start a new run")
    else:
        run_id = make_run_id("dk-conductor", agent)
        started = utc_now()
        current = {}

    # Remaining work is what a plain run would dispatch (#330): the ledger's latest record
    # decides, so a deferred or blocked task — never ticked — is not work this run will do,
    # and counting it ended an otherwise finished run in `stuck_loop`.
    view = task_view(root, feature)
    remaining = view.runnable
    if not remaining:
        final = Run(run_id, "dk-conductor", agent=agent, model_alias=model, feature=feature,
                    budget_usd=budget_usd, started_at=started, ended_at=utc_now(), outcome="done",
                    result={"decision": "none", "remaining": 0, "heartbeats": [],
                            "waiting": _waiting_list(view)})
        if on_notice:
            for line in _waiting_lines(view):
                on_notice(line)
        ledger.save(final)
        return run_id, "done"

    decision = strategy
    decision_reason: str | None = None
    if strategy == "auto":
        try:
            waves = plan_waves(root, feature=feature, max_workers=4)
            decision = "swarm" if any(len(wave) > 1 for wave in waves) else "implement"
            decision_reason = ("the graph proves a parallel wave" if decision == "swarm"
                               else "every graph wave holds one task")
        except RuntimeError as exc:
            # Still a fallback, but never a silent one: say why swarm was not possible, in
            # the ledger and to the operator (DK-OS item 19).
            decision = "implement"
            decision_reason = f"swarm unavailable ({exc}); running implement sequentially instead"
            if on_notice:
                on_notice(decision_reason)
    if decision not in ("implement", "swarm"):
        raise ConductorError("strategy must be auto, implement, or swarm")

    checkpoint = Run(
        run_id, "dk-conductor", agent=agent, model_alias=model, feature=feature,
        budget_usd=budget_usd, started_at=started, outcome="no_result",
        result={**(current.get("result") or {}), "decision": decision,
                "decision_reason": decision_reason,
                "checkpointed_at": utc_now().isoformat(), "remaining_before": len(remaining)},
    )
    ledger.save(checkpoint)

    if decision == "swarm":
        child_id, waves = run_swarm(root, agent=agent, feature=feature, model=model,
                                    budget_usd=budget_usd, parent_run_id=run_id)
        successful = all(wave.ok for wave in waves)
        completed = sum(1 for wave in waves for worker in wave.workers
                        if worker.status in ("done", "merged"))
    else:
        child_id, outcomes = implement_feature(root, agent=agent, feature=feature, model=model,
                                               budget_usd=budget_usd, parent_run_id=run_id)
        # A `dependency_unmet` skip is not a failure: nothing ran, and the task waits on
        # work a plain run will not do (a deferral), which `task_view` no longer counts.
        successful = bool(outcomes) and all(item.status in ("done", DEPENDENCY_UNMET)
                                            for item in outcomes)
        completed = sum(1 for item in outcomes if item.status == "done")

    after = task_view(root, feature)
    remaining_after = len(after.runnable)
    if on_notice:
        for line in _waiting_lines(after):
            on_notice(line)
    outcome = "done" if successful and remaining_after == 0 else "blocked"
    error = None
    if completed == 0 and remaining_after >= len(remaining):
        outcome = "stuck_loop"
        error = "structurally unclosable queue: dispatch completed no task and reduced no pending work"
    children = [ledger.load(row["run_id"]) or row for row in ledger.children(run_id)]
    final = Run(
        run_id, "dk-conductor", agent=agent, model_alias=model, feature=feature,
        budget_usd=budget_usd, started_at=started, ended_at=utc_now(), outcome=outcome,
        error=error,
        turns=sum(int(child.get("turns") or 0) for child in children) or None,
        cost_actual_usd=sum(float(child.get("cost_actual_usd") or 0) for child in children) or None,
        result={**checkpoint.result, "child_run_id": child_id, "remaining_after": remaining_after,
                # Not remaining, not silent: what waits on work a plain run will not land.
                "waiting": _waiting_list(after),
                "heartbeats": [{"at": utc_now().isoformat(), "tasks_completed": completed,
                                "spend_usd": sum(float(child.get("cost_actual_usd") or 0)
                                                 for child in children)}]},
    )
    ledger.save(final)
    return run_id, outcome


def _waiting_list(view) -> list[dict]:
    return [{"task_id": tid, "waiting_on": [{"task_id": d, "outcome": why} for d, why in deps]}
            for tid, deps in view.waiting.items()]


def _waiting_lines(view) -> list[str]:
    return [f"waiting: {tid} needs " + ", ".join(f"{d} ({why})" for d, why in deps)
            for tid, deps in view.waiting.items()]


def cancel_conductor(root: Path, run_id: str, *, reason: str) -> None:
    ledger = Ledger(root)
    record = ledger.load(run_id)
    if record is None or record.get("command") not in ("dk-conductor", "dk.conductor"):
        raise ConductorError(f"no conductor run {run_id}")
    result = dict(record.get("result") or {})
    result.update({"cancel_requested": True, "cancel_reason": reason,
                   "cancelled_at": utc_now().isoformat()})
    record.update({"result": result, "outcome": "cancelled", "ended_at": utc_now().isoformat()})
    from dkify.store.runs import upsert_payload
    upsert_payload(root, record, source="conductor-cancel")
    ledger.repair_projections(apply=True)
