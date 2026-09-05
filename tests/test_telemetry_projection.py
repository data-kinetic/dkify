"""`scrub_run()` — the total-whitelist projection (US-4 / FR-005/006 / SC-004/010).

The whitelist test is built from a **real** run record — the real `Run`
constructor's `to_dict()` output, with a client path and a credential-shaped
string planted in the fields that must never leave the machine — never a
hand-written passthrough dict. That is the whole point: a fixture written to
match the projection proves nothing, because it can only contain what the
author already decided was safe (`tests/test_schemas.py` documents the two
defects that only ever showed up against real constructor output).

Also pinned here, because the projection is the load-bearing privacy choke
point for everything downstream (preview, export, audit):

  * all four `result_channel` values (`file | sentinel | artifacts | none`)
    project cleanly — no crash, no skip, no degradation (FR-006, SC-010)
  * determinism — the same record always produces the same payload (NFR-001)
  * the rebuilt `result` carries `{ok, outcome}` only — reviewer text and the
    free-form summary/artifacts never pass through
  * the projected surface is exactly
    `contracts/dk.run.v1-telemetry.md`'s table, by construction and by assert
"""

from __future__ import annotations

import json

import pytest

from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry.project import scrub_run

#: The exact key surface `contracts/dk.run.v1-telemetry.md` whitelists, plus
#: `schema` (the discriminator). Anything else must fail the assert below.
PROJECTED_SURFACE = frozenset(
    {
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
    }
)


def _real_run(**overrides) -> Run:
    """A real record in the ledger's own shape, with the planted secrets.

    `files_touched`/`worktree` carry an absolute client path; `session_token`
    carries a credential-shaped string in an Anthropic key's exact format; the
    gate tails and `result` carry content that must never leave either.
    """
    client_path = "/Users/nick/Code/acme-private/client/src/main.py"
    credential = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"
    base = {
        "run_id": "2026-09-05T10-00-00Z-dk.plan-abc123",
        "command": "dk.plan",
        "kind": "command",
        "parent_run_id": None,
        "agent": "goose",
        "model_alias": "impl-mid",
        "model_id": "claude-sonnet-4-5",
        "feature": "001-phase7-telemetry",
        "task_id": "T004",
        "started_at": utc_now(),
        "ended_at": utc_now(),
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
        "superseded_by": "2026-09-05T12-00-00Z-dk.plan-def456",
        "error": f"failed after touching {client_path} with {credential}",
    }
    base.update(overrides)
    return Run(**base)


def _dump(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True)


# --- the whitelist, from a real record (SC-004, [PRIVY], [NOLOG]) ------------


def test_whitelist_real_run_record():
    """Neither the client path nor the credential appears ANYWHERE in the payload.

    The record is real constructor output with the sensitive values planted in
    every field that could carry them — `files_touched`, `worktree`, `error`,
    `session_token`, the gate tails, and the free-form `result` dict.
    """
    client_path = "/Users/nick/Code/acme-private/client/src/main.py"
    credential = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"

    payload = scrub_run(_real_run())
    text = _dump(payload)

    assert client_path not in text
    assert credential not in text
    assert "/Users/nick" not in text  # absolute path, hence username, never leaves
    assert "reviewer said" not in text

    # The scrub results themselves, field by field.
    assert payload["files_touched"] == []
    assert payload["worktree"] is None
    assert payload["session_token"] is None
    assert payload["error"] is None
    assert all(g["stdout_tail"] == "" and g["stderr_tail"] == "" for g in payload["gates"])
    assert payload["result"] == {"ok": True, "outcome": "done"}

    # The whitelist is total: exactly the projected surface, no more.
    assert set(payload) == PROJECTED_SURFACE


def test_projected_surface_is_exactly_the_contract_table():
    """`scrub_run` emits nothing the contract does not name.

    Ledger fields deliberately outside the table — `budget_usd`,
    `escalation_attempt`, `superseded_by` — must be dropped, not carried.
    """
    payload = scrub_run(_real_run())
    assert set(payload) == PROJECTED_SURFACE
    for dropped in ("budget_usd", "escalation_attempt", "superseded_by"):
        assert dropped not in payload

    # The two nested shapes are projected surfaces in their own right.
    assert set(payload["gates"][0]) == {
        "name",
        "command",
        "exit_code",
        "elapsed_ms",
        "stdout_tail",
        "stderr_tail",
    }
    assert set(payload["tokens"]) == {"prompt", "completion", "thinking"}
    assert set(payload["result"]) == {"ok", "outcome"}


# --- the four result channels (FR-006, SC-010) -------------------------------


@pytest.mark.parametrize("channel", ["file", "sentinel", "artifacts", "none"])
def test_every_result_channel_projects_cleanly(channel: str):
    """No channel is special-cased: none crashes, none is skipped, none degrades.

    `none`/`sentinel` are the goose runs that never wrote `dk.result.v1` — the
    projection must not invent a channel or refuse the record for it (US-9).
    """
    payload = scrub_run(_real_run(result_channel=channel))
    assert payload["result_channel"] == channel
    assert payload["schema"] == "dk.run.v1"
    assert payload["run_id"] == "2026-09-05T10-00-00Z-dk.plan-abc123"


def test_none_and_sentinel_project_to_the_full_surface():
    """SC-010: the same shape as `file`, with nothing missing."""
    payload = scrub_run(_real_run(result_channel="none"))
    assert set(payload) == PROJECTED_SURFACE


# --- the rebuilds ------------------------------------------------------------


def test_gate_fields_survive_but_tails_do_not():
    """Gate identity/verdict project; the printed tails never do."""
    payload = scrub_run(_real_run())
    gate = payload["gates"][0]
    assert gate["name"] == "pytest"
    assert gate["command"] == "pytest -x -q"
    assert gate["exit_code"] == 0
    assert gate["elapsed_ms"] == 1200
    assert gate["stdout_tail"] == ""
    assert gate["stderr_tail"] == ""


def test_tokens_are_exactly_three_counts():
    """A stray derived key (`total`) cannot ride along on a loaded record."""
    run = _real_run()
    record = run.to_dict()
    record["tokens"]["total"] = 999  # a property, not a stored field
    payload = scrub_run(record)
    assert payload["tokens"] == {"prompt": 100, "completion": 200, "thinking": 50}


def test_ok_derives_from_the_outcome():
    """`ok` is the boolean verdict of record — `done` is the only true one."""
    assert scrub_run(_real_run(outcome="done"))["result"] == {"ok": True, "outcome": "done"}
    assert scrub_run(_real_run(outcome="blocked"))["result"] == {
        "ok": False,
        "outcome": "blocked",
    }
    assert scrub_run(_real_run(outcome="no_result"))["result"] == {
        "ok": False,
        "outcome": "no_result",
    }


# --- determinism and input forms (NFR-001) -----------------------------------


def test_deterministic_same_record_same_payload():
    run = _real_run()
    payload_a = scrub_run(run)
    payload_b = scrub_run(run)
    assert payload_a == payload_b
    assert _dump(payload_a) == _dump(payload_b)


def test_run_and_dict_forms_agree():
    """The `Run` and the dict it deserializes to must project identically."""
    run = _real_run()
    assert scrub_run(run) == scrub_run(run.to_dict())
