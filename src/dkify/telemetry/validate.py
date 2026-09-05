"""`validate_payload()` — the hand-rolled guard nothing egresses without.

WHY NOT `jsonschema`. The runtime dependency set is a declared trade
(`pyproject.toml`; same precedent as `src/dkify/packs/validate.py`): `jsonschema`
is dev-only, used by `tests/test_telemetry_schema.py` to prove this checker
agrees with the real schema on real records. The shipped package validates with
this function and imports nothing new.

THE TWO LAYERS. `schemas/dk.run.v1.json` is the wire contract — committed,
drift-gated, and shipped in the wheel. The payload is a **projection** of the
ledger record (`contracts/dk.run.v1-telemetry.md`), so the runtime guard has to
re-assert two things the schema cannot see:

  * the surface — the schema's `additionalProperties: false` is satisfied only
    by construction, and a broken projection must fail HERE, at the last local
    choke point, not at a sink;
  * the projection rules the schema does not express — `files_touched` is `[]`
    and gate tails are `""` (paths and printed output never leave; the wire just
    says "a list of strings" / "a string").

`validate_payload(payload) -> list[str]` returns violations; an empty list means
the payload is safe to egress. Deterministic message order — fields are walked
in the contract's table order.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

SCHEMA_NAME = "dk.run.v1"

#: The projected surface, in `contracts/dk.run.v1-telemetry.md` table order. Any
#: key outside this list is a violation, whatever the schema would say about it.
SURFACE: tuple[str, ...] = (
    "schema",
    "run_id",
    "command",
    "kind",
    "parent_run_id",
    "agent",
    "model_alias",
    "model_id",
    "feature",
    "task_id",
    "started_at",
    "ended_at",
    "outcome",
    "result_channel",
    "tokens",
    "turns",
    "cost_estimate_usd",
    "cost_actual_usd",
    "cost_is_stale",
    "commit_sha",
    "files_touched",
    "gates",
    "result",
    "worktree",
    "session_token",
    "error",
)
SURFACE_SET = frozenset(SURFACE)

_REQUIRED = ("schema", "run_id", "command")

#: Schema enums, in the schema's own order.
_KINDS = ("command", "phase", "task", "wave", "worker")
_OUTCOMES = (
    "blocked",
    "budget_halt",
    "cancelled",
    "conflict",
    "done",
    "gate_failed",
    "model_error",
    "no_result",
    "reviewer_rejected",
    "sandbox_violation",
    "stuck_loop",
    "timeout",
    "turn_halt",
)

#: Fields whose schema type is `string | null`. `started_at`/`ended_at` are kept
#: here too — the ledger writes `datetime.isoformat()` strings, and the projection
#: never re-derives them.
_NULLABLE_STRINGS = frozenset(
    {
        "parent_run_id",
        "agent",
        "model_alias",
        "model_id",
        "feature",
        "task_id",
        "started_at",
        "ended_at",
        "commit_sha",
        "worktree",
        "session_token",
        "error",
    }
)
_NULLABLE_NUMBERS = frozenset({"cost_estimate_usd", "cost_actual_usd"})

_GATE_KEYS = ("name", "command", "exit_code", "elapsed_ms", "stdout_tail", "stderr_tail")
_GATE_REQUIRED = ("name", "command", "exit_code")
_TOKEN_KEYS = ("prompt", "completion", "thinking")


def _is_int(value: Any) -> bool:
    # bool is a subclass of int; the schema's `integer` does not mean boolean.
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_tokens(tokens: Any, violations: list[str]) -> None:
    if not isinstance(tokens, Mapping):
        violations.append("tokens: expected an object")
        return
    for key in _TOKEN_KEYS:
        if key not in tokens:
            violations.append(f"tokens.{key}: missing")
        elif not _is_int(tokens[key]):
            violations.append(f"tokens.{key}: expected an integer")
    for key in tokens:
        if key not in _TOKEN_KEYS:
            violations.append(f"tokens.{key}: not in TokenUsage")


def _validate_gates(gates: Any, violations: list[str]) -> None:
    if not isinstance(gates, list):
        violations.append("gates: expected a list")
        return
    for index, gate in enumerate(gates):
        if not isinstance(gate, Mapping):
            violations.append(f"gates[{index}]: expected an object")
            continue
        for key in gate:
            if key not in _GATE_KEYS:
                violations.append(f"gates[{index}].{key}: not in GateResult")
        for key in _GATE_REQUIRED:
            if key not in gate:
                violations.append(f"gates[{index}].{key}: missing")
        name, command = gate.get("name"), gate.get("command")
        if name is not None and not isinstance(name, str):
            violations.append(f"gates[{index}].name: expected a string")
        if command is not None and not isinstance(command, str):
            violations.append(f"gates[{index}].command: expected a string")
        exit_code, elapsed_ms = gate.get("exit_code"), gate.get("elapsed_ms")
        if exit_code is not None and not _is_int(exit_code):
            violations.append(f"gates[{index}].exit_code: expected an integer")
        if elapsed_ms is not None and not _is_int(elapsed_ms):
            violations.append(f"gates[{index}].elapsed_ms: expected an integer")
        # Projection rule, sharper than the schema: printed output never leaves.
        for tail in ("stdout_tail", "stderr_tail"):
            if gate.get(tail) != "":
                violations.append(f'gates[{index}].{tail}: expected "", got {gate.get(tail)!r}')


def validate_payload(payload: Mapping[str, Any]) -> list[str]:
    """The violations, empty when the payload is safe to egress.

    Mirrors `schemas/dk.run.v1.json` on the projected surface, then adds the
    projection's own rules (`files_touched == []`, gate tails == `""`, the
    surface closed). A return of `[]` is the `[ZVAL]` precondition every
    outbound path checks before anything leaves the machine.
    """
    violations: list[str] = []

    if not isinstance(payload, Mapping):
        return ["payload: expected an object"]

    for key in _REQUIRED:
        if key not in payload:
            violations.append(f"{key}: missing")

    for key in payload:
        if key not in SURFACE_SET:
            violations.append(f"{key}: not in the projected surface")

    if "schema" in payload and payload["schema"] != SCHEMA_NAME:
        violations.append(f'schema: expected "{SCHEMA_NAME}", got {payload["schema"]!r}')

    for key in ("run_id", "command"):
        if key in payload and not isinstance(payload[key], str):
            violations.append(f"{key}: expected a string")

    # Enums — the schema makes these non-nullable, so a record that never set
    # them (scrub emits `None`) has to fail here too, as it would at the schema.
    if "kind" in payload and (not isinstance(payload["kind"], str) or payload["kind"] not in _KINDS):
        violations.append(f"kind: expected one of {', '.join(_KINDS)}, got {payload['kind']!r}")
    if "outcome" in payload and (
        not isinstance(payload["outcome"], str) or payload["outcome"] not in _OUTCOMES
    ):
        violations.append(
            f"outcome: expected one of {', '.join(_OUTCOMES)}, got {payload['outcome']!r}"
        )

    for key in _NULLABLE_STRINGS:
        value = payload.get(key)
        if value is not None and not isinstance(value, str):
            violations.append(f"{key}: expected a string or null")
    for key in _NULLABLE_NUMBERS:
        value = payload.get(key)
        if value is not None and not _is_number(value):
            violations.append(f"{key}: expected a number or null")

    if "result_channel" in payload and not isinstance(payload["result_channel"], str):
        violations.append(f"result_channel: expected a string, got {payload['result_channel']!r}")
    if "turns" in payload and not _is_int(payload["turns"]):
        violations.append(f"turns: expected an integer, got {payload['turns']!r}")
    if "cost_is_stale" in payload and not isinstance(payload["cost_is_stale"], bool):
        violations.append("cost_is_stale: expected a boolean")

    if "tokens" in payload:
        _validate_tokens(payload["tokens"], violations)

    if "files_touched" in payload:
        files = payload["files_touched"]
        if not isinstance(files, list):
            violations.append("files_touched: expected a list")
        elif files:
            violations.append("files_touched: expected [] — paths never leave the machine")

    if "gates" in payload:
        _validate_gates(payload["gates"], violations)

    if "result" in payload and not isinstance(payload["result"], Mapping):
        violations.append("result: expected an object")

    return violations