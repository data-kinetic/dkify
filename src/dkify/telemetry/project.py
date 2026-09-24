"""`scrub_run()` — the total-whitelist projection from a ledger `Run` to the
outbound `dk.run.v1` payload.

The payload is a **projection, never a passthrough**: every key in the output is
either whitelisted by `contracts/dk.run.v1-telemetry.md` or rebuilt/masked, and
anything else is dropped by construction — the output dict is built key by key,
never copied. Adding a field to the ledger cannot leak it (FR-005).

The scrub rules, each one a `[PRIVY]`/`[NOLOG]` invariant:

  * paths never leave — `files_touched` projects to `[]`, `worktree` to `None`
  * gate tails never leave — `stdout_tail`/`stderr_tail` project to `""`
  * credential-shaped fields never leave — `session_token` to `None`, and
    `error` to `None` (it may embed paths, secrets or transcript text)
  * reviewer text never leaves — `result` is rebuilt as `{ok, outcome}` only
  * `remote_hash` is not a payload field at all — it rides in the outbox meta
    sidecar and the span attributes, never here

All four `result_channel` values (`file | sentinel | artifacts | none`) project
cleanly: the projection never branches on the channel, so a goose run that never
wrote `dk.result.v1` arrives as the same clean shape as one that did (FR-006).

Input is either a `Run` (the real constructor, as the tests and direct callers
use) or the plain dict a record deserializes to (`Ledger.load()`), so the
projection sits directly on the data flow that preview and export will walk.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from dkify.ledger.schema import Run, wire_outcome

#: The one true verdict. Only `done` means the run succeeded; every other
#: outcome is a stop of some kind, so `result["ok"]` is derived from it rather
#: than carried through the old result dict (which also holds reviewer text).
_OK_OUTCOMES = frozenset({"done"})


def _project_tokens(tokens: Mapping[str, Any]) -> dict[str, Any]:
    """`TokenUsage` as its three integer counts — nothing more.

    The `total` property is a derived convenience on the dataclass, not a stored
    field, and the schema's `TokenUsage` rejects extra keys; rebuilding the exact
    three keeps a record that carried a stray key schema-valid.
    """
    return {
        "prompt": tokens.get("prompt"),
        "completion": tokens.get("completion"),
        "thinking": tokens.get("thinking"),
    }


def _project_gate(gate: Mapping[str, Any]) -> dict[str, Any]:
    """One `GateResult` in its whitelisted shape; both tails always `""`.

    `stdout_tail`/`stderr_tail` are forced to the empty string rather than
    dropped, because the schema requires them as strings — the tails become the
    fields' honest neutral value instead of whatever the gate actually printed.
    """
    return {
        "name": gate.get("name", ""),
        "command": gate.get("command", ""),
        "exit_code": gate.get("exit_code", 0),
        "elapsed_ms": gate.get("elapsed_ms", 0),
        "stdout_tail": "",
        "stderr_tail": "",
    }


def scrub_run(run: Run | Mapping[str, Any]) -> dict[str, Any]:
    """Project one run onto the whitelisted `dk.run.v1` payload surface.

    Deterministic (NFR-001): the same record always produces the same payload.
    The output contains only the fields named in the contract table — in that
    order — so the whitelist is enforced by construction, not by a follow-up
    check that could be forgotten.
    """
    data = run.to_dict() if isinstance(run, Run) else dict(run)

    # Projected onto the frozen wire enum, as fleet sync does: a local-only outcome
    # (dependency_unmet, discarded, …) is never sent raw (#365 review).
    outcome = wire_outcome(data.get("outcome"))
    tokens = _project_tokens(data.get("tokens") or {})
    gates = [_project_gate(gate) for gate in data.get("gates") or []]

    return {
        "schema": "dk.run.v1",
        "run_id": data.get("run_id"),
        "command": data.get("command"),
        "kind": data.get("kind"),
        "parent_run_id": data.get("parent_run_id"),
        "agent": data.get("agent"),
        "model_alias": data.get("model_alias"),
        "model_id": data.get("model_id"),
        "feature": data.get("feature"),
        "task_id": data.get("task_id"),
        "started_at": data.get("started_at"),
        "ended_at": data.get("ended_at"),
        "outcome": outcome,
        "result_channel": data.get("result_channel"),
        "tokens": tokens,
        "turns": data.get("turns"),
        "cost_estimate_usd": data.get("cost_estimate_usd"),
        "cost_actual_usd": data.get("cost_actual_usd"),
        "cost_is_stale": data.get("cost_is_stale"),
        "commit_sha": data.get("commit_sha"),
        "files_touched": [],
        "gates": gates,
        "result": {"ok": outcome in _OK_OUTCOMES, "outcome": outcome},
        "worktree": None,
        "session_token": None,
        "error": None,
    }