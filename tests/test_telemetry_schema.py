"""`validate_payload()` — the hand-rolled guard, proven equal to the real schema.

`jsonschema` stays dev-only (the `pyproject.toml` trade, same as
`src/dkify/packs/validate.py`); the shipped runtime validates with
`dkify.telemetry.validate.validate_payload`. So the load-bearing proof is that
the two AGREE on real constructor output (SC-008): whatever the wire contract
rejects, the runtime guard rejects too — and where the projection is stricter
than the schema (`files_touched == []`, gate tails == `""`, closed surface),
the runtime guard rejects things the wire cannot even see.

Every record here is the real `Run` constructor's `to_dict()` output — the
discipline `tests/test_schemas.py` documents — scrubbed through
`scrub_run()`: never a hand-written fixture, which can only contain what the
author already decided was safe.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry.project import scrub_run
from dkify.telemetry.validate import validate_payload

jsonschema = pytest.importorskip(
    "jsonschema",
    reason="jsonschema is a dev-only dependency; the runtime guard needs none",
)

SCHEMA = json.loads(
    (Path(__file__).resolve().parents[1] / "schemas" / "dk.run.v1.json").read_text()
)


def _real_run(**overrides) -> Run:
    """A real record in the ledger's own shape, with the planted secrets.

    `files_touched`/`worktree` carry an absolute client path and `session_token`
    a credential-shaped string, exactly as in the projection's whitelist test —
    the dual-equality proof must run against records that WOULD leak if the
    projection were ever loosened.
    """
    client_path = "/Users/nick/Code/acme-private/client/src/main.py"
    credential = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"
    now = utc_now()
    base = {
        "run_id": "2026-09-05T10-00-00Z-dk-plan-abc123",
        "command": "dk-plan",
        "kind": "command",
        "parent_run_id": None,
        "agent": "goose",
        "model_alias": "impl-mid",
        "model_id": "claude-sonnet-4-5",
        "feature": "001-phase7-telemetry",
        "task_id": "T009",
        "started_at": now,
        "ended_at": now,
        "outcome": "done",
        "tokens": TokenUsage(prompt=100, completion=200, thinking=50),
        "turns": 3,
        "cost_estimate_usd": 0.42,
        "cost_actual_usd": None,
        "cost_is_stale": False,
        "files_touched": [client_path, "/Users/nick/Code/acme-private/README.md"],
        "gates": [
            GateResult(
                name="pytest",
                command="pytest -x -q",
                exit_code=0,
                elapsed_ms=1200,
                stdout_tail="collected 1376 items ... passed\n" + client_path,
                stderr_tail="warning: " + credential,
            )
        ],
        "commit_sha": "c2d37db79438",
        "result_channel": "file",
        "result": {
            "ok": True,
            "outcome": "done",
            "summary": "plan written; reviewer said: ship it",
            "artifacts": [".dk/specs/001-phase7-telemetry/plan.md"],
        },
        "worktree": client_path,
        "session_token": credential,
        "budget_usd": 10.0,
        "escalation_attempt": 1,
        "superseded_by": None,
        "error": f"failed after touching {client_path} with {credential}",
    }
    base.update(overrides)
    return Run(**base)


def _scrubbed(**overrides) -> dict:
    return scrub_run(_real_run(**overrides))


# --- the dual proof (SC-008, [ZVAL]) ----------------------------------------


def test_validate_payload_matches_jsonschema():
    """On real constructor output the hand-rolled guard and the real schema agree.

    This is the `[ZVAL]` gate test: `validate_payload` must let through exactly
    what `schemas/dk.run.v1.json` would, on the records the exporter will meet.
    """
    payload = _scrubbed()
    assert validate_payload(payload) == []
    jsonschema.validate(payload, SCHEMA)  # raises on any mismatch


def test_every_result_channel_validates_both_ways():
    """All four channels project to a payload both guards accept (FR-006/SC-010)."""
    for channel in ("file", "sentinel", "artifacts", "none"):
        payload = _scrubbed(result_channel=channel)
        assert validate_payload(payload) == [], channel
        jsonschema.validate(payload, SCHEMA)


def test_config_error_and_auth_error_outcomes_validate_both_ways():
    """Minor 8 (DK-OS PR 3): `config_error`/`auth_error` are ledger outcomes
    (`dkify.ledger.schema.Outcome`) the exported `dk.run.v1` schema must list, and the
    hand-rolled guard (derived from the same `Outcome`) must accept."""
    for outcome in ("config_error", "auth_error"):
        payload = _scrubbed(outcome=outcome)
        assert validate_payload(payload) == []
        jsonschema.validate(payload, SCHEMA)


def test_missing_required_key_fails_both():
    payload = _scrubbed()
    del payload["run_id"]
    assert validate_payload(payload) != []
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, SCHEMA)


def test_undeclared_key_fails_both():
    """A key outside the projected surface is rejected by both — and `remote_hash`
    is never a payload field, only a sidecar/span-attribute value (US-4)."""
    payload = _scrubbed()
    payload["hostname"] = "puller.local"
    payload["remote_hash"] = "deadbeef"
    assert validate_payload(payload) != []
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, SCHEMA)


def test_bad_token_type_fails_both():
    payload = _scrubbed()
    payload["tokens"]["prompt"] = "one hundred"
    assert validate_payload(payload) != []
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, SCHEMA)


# --- projection rules the wire schema cannot see -----------------------------


def test_gate_tail_must_be_empty():
    """A non-empty gate tail fails the runtime guard (printed output never
    leaves) even though the schema only requires it to be a string."""
    payload = _scrubbed()
    payload["gates"][0]["stdout_tail"] = "collected 1376 items ... passed\n"
    assert any("stdout_tail" in v for v in validate_payload(payload))


def test_files_touched_must_be_empty():
    payload = _scrubbed()
    payload["files_touched"] = ["/Users/nick/Code/acme-private/client/src/main.py"]
    assert any("files_touched" in v for v in validate_payload(payload))


def test_nullable_fields_accept_explicit_none():
    """`worktree`/`session_token`/`error` project to `null`; a valid payload with
    them `None` passes both guards."""
    payload = _scrubbed()
    assert payload["worktree"] is None
    assert payload["session_token"] is None
    assert payload["error"] is None
    assert validate_payload(payload) == []
    jsonschema.validate(payload, SCHEMA)