"""`dkify telemetry preview` — the exact payload, offline, pre-enable (US-5).

SC-006 is the load-bearing test here: `telemetry preview <run_id>` renders the
exact outbound payload with ZERO network access, from a project that has
telemetry untouched — no config.yaml, no consent keys, no manifest. The
transport seams (`urllib.request.urlopen`, `http.client.HTTPConnection`) are
sabotaged so a preview that tries to reach out fails the test by raising.

The record is the real `Run` constructor's output written to `.dk/runs/`, with
a client path and a credential-shaped string planted in the fields that must
never leave — the same discipline as the projection's whitelist test (SC-004).
Preview only ever reads that ledger; the rendered JSON must equal
`scrub_run()`'s output exactly.
"""

from __future__ import annotations

import json
import urllib.request
from http import client as http_client
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry.project import scrub_run

runner = CliRunner()

CLIENT_PATH = "/Users/nick/Code/acme-private/client/src/main.py"
CREDENTIAL = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"


def _real_run(**overrides) -> Run:
    """A real record in the ledger's own shape, secrets planted (SC-004/006)."""
    now = utc_now()
    base = {
        "run_id": "2026-09-05T10-00-00Z-dk.plan-abc123",
        "command": "dk.plan",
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
        "files_touched": [CLIENT_PATH, "/Users/nick/Code/acme-private/README.md"],
        "gates": [
            GateResult(
                name="pytest",
                command="pytest -x -q",
                exit_code=0,
                elapsed_ms=1200,
                stdout_tail="collected 1376 items ... passed\n" + CLIENT_PATH,
                stderr_tail="warning: " + CREDENTIAL,
            )
        ],
        "commit_sha": "c2d37db79438",
        "result_channel": "file",
        "result": {"ok": True, "outcome": "done", "summary": "reviewer said: ship it"},
        "worktree": CLIENT_PATH,
        "session_token": CREDENTIAL,
        "budget_usd": 10.0,
        "escalation_attempt": 1,
        "superseded_by": None,
        "error": f"failed after touching {CLIENT_PATH} with {CREDENTIAL}",
    }
    base.update(overrides)
    return Run(**base)


def _write_run(tmp_path: Path, **overrides) -> Run:
    """A ledger record on disk — the ONLY thing a preview should ever read."""
    run = _real_run(**overrides)
    run_dir = tmp_path / ".dk" / "runs" / run.run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps(run.to_dict(), indent=2))
    return run


@pytest.fixture
def no_network(monkeypatch):
    """Sabotage the transport seams; a preview that reaches out raises here."""

    def _forbid(*args, **kwargs):
        raise AssertionError("network access attempted during telemetry preview")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid)
    monkeypatch.setattr(http_client, "HTTPConnection", _forbid)
    return _forbid


# --- SC-006: offline, exact, pre-enable --------------------------------------


def test_preview_is_offline_and_pre_enable(tmp_path, monkeypatch, no_network):
    """The exact payload, zero network, from a project telemetry has not touched.

    The fixture project carries ONLY a ledger — no `.dk/config.yaml`, no consent
    keys, no manifest — so preview also proves it needs none of them (US-5).
    """
    run = _write_run(tmp_path)
    assert not (tmp_path / ".dk" / "config.yaml").exists(), "fixture must be pre-enable"
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "preview", run.run_id])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload == scrub_run(run.to_dict())
    # The whitelist holds end-to-end: neither the path nor the credential shaped
    # anything on screen, printed or JSON (SC-004).
    assert CLIENT_PATH not in result.output
    assert CREDENTIAL not in result.output


def test_preview_is_deterministic(tmp_path, monkeypatch, no_network):
    """Same run, same payload text — twice (NFR-001)."""
    run = _write_run(tmp_path)
    monkeypatch.chdir(tmp_path)
    first = runner.invoke(app, ["telemetry", "preview", run.run_id])
    second = runner.invoke(app, ["telemetry", "preview", run.run_id])
    assert first.exit_code == 0, first.output
    assert first.output == second.output


def test_preview_ignores_the_kill_switch(tmp_path, monkeypatch, no_network):
    """`DK_TELEMETRY=0` governs EGRESS, not inspection.

    It would be surprising if the kill switch (or consent being off) hid the very
    payload a user must see before deciding to enable anything (FR-008).
    """
    monkeypatch.setenv("DK_TELEMETRY", "0")
    run = _write_run(tmp_path)
    assert not (tmp_path / ".dk" / "config.yaml").exists()
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "preview", run.run_id])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == scrub_run(run.to_dict())


# --- the registration (the other half of this task) ---------------------------


def test_telemetry_app_is_registered_in_the_root_cli():
    """`telemetry` is a first-class `dkify` subcommand from `cli.py`."""
    result = runner.invoke(app, ["telemetry", "--help"])
    assert result.exit_code == 0, result.output
    assert "preview" in result.output


# --- error paths --------------------------------------------------------------


def test_preview_unknown_run_id(tmp_path, monkeypatch, no_network):
    _write_run(tmp_path)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "preview", "no-such-run"])
    assert result.exit_code == 1
    assert "no-such-run" in result.output


def test_preview_outside_a_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "preview", "whatever"])
    assert result.exit_code == 1
    assert ".dk" in result.output


def test_preview_refuses_an_invalid_projection(tmp_path, monkeypatch, no_network):
    """A record that scrubs into a shape the contract rejects is refused, not
    shown — the thing on screen must be exactly what would egress ([ZVAL])."""
    record = _real_run().to_dict()
    del record["kind"]  # scrub then projects kind: null, which the schema forbids
    run_dir = tmp_path / ".dk" / "runs" / record["run_id"]
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps(record, indent=2))
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "preview", record["run_id"]])
    assert result.exit_code == 1, result.output
    assert "kind" in result.output