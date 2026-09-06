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

from dkify import auth
from dkify.cli import app
from dkify.config import read_config
from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry import consent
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


def _index_run(tmp_path: Path, run: Run) -> None:
    """The ledger index row `enable` reads when no explicit run id is given."""
    idx = tmp_path / ".dk" / "runs" / "index.jsonl"
    idx.parent.mkdir(parents=True, exist_ok=True)
    with idx.open("a") as fh:
        fh.write(
            json.dumps(
                {
                    "run_id": run.run_id,
                    "parent_run_id": run.parent_run_id,
                    "kind": run.kind,
                    "command": run.command,
                    "agent": run.agent,
                    "outcome": run.outcome,
                    "ts": run.ended_at.isoformat(),
                }
            )
            + "\n"
        )


def _login_org(tmp_path: Path, monkeypatch, org: str = "acme") -> None:
    """A local credential with a real org id — the consent tenant for `enable`.

    Written through the REAL `auth.save` into a `DK_CREDENTIALS`-pointed file
    OUTSIDE the project (never under `.dk/`, FR-015) and never via the network —
    `auth.load` reads the store, exactly as egress will. The env token/org are
    cleared so the fixture is not accidentally overridden by the surrounding
    shell.
    """
    cred = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(cred))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    monkeypatch.delenv("DK_ORG_ID", raising=False)
    auth.save(auth.Credential(org_id=org, token="sk_test_acme_1234567890"))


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
    assert "enable" in result.output


# --- `telemetry enable` — consent is explicit and typed (US-7 / FR-011) -------


def test_enable_refuses_when_org_unset(tmp_path, monkeypatch, no_network):
    """No org id anywhere → refuse, and never write config (FR-011)."""
    _write_run(tmp_path)
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    monkeypatch.delenv("DK_ORG_ID", raising=False)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "enable", _real_run().run_id], input="acme\n")
    assert result.exit_code == 1, result.output
    assert "No org id set" in result.output
    assert not (tmp_path / ".dk" / "config.yaml").exists(), "refusal must write nothing"


def test_enable_refuses_without_a_run(tmp_path, monkeypatch, no_network):
    """Org set but nothing in `.dk/runs/` → refuse; there is no real payload to
    render and consent must not be granted against an imaginary run."""
    (tmp_path / ".dk").mkdir()  # a project dir, but no runs in the ledger yet
    _login_org(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["telemetry", "enable"], input="acme\n")
    assert result.exit_code == 1, result.output
    assert "No run in the ledger" in result.output


def test_enable_writes_three_keys_after_typed_confirmation(tmp_path, monkeypatch, no_network):
    """End-to-end, no network: org set + a real local run → the exact payload is
    rendered, the org id is typed back, and all three consent keys are written —
    `enabled`, `org_id`, and the events sink's `enabled` (FR-011). OTLP stays
    `false` while dk-alchemy#1597 is open (FR-013)."""
    run = _write_run(tmp_path)
    _login_org(tmp_path, monkeypatch, org="acme")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "enable", run.run_id], input="acme\n")
    assert result.exit_code == 0, result.output

    # The real payload was the thing rendered, from a real local run. (The message
    # wraps at the terminal width; assert on the phrase halves so the test does
    # not depend on the console's line length.)
    assert f"Telemetry payload for run {run.run_id}" in result.output
    assert "would attribute" in result.output
    assert "to org acme" in result.output
    # The whitelist held end-to-end — secrets never reached even the consent screen.
    assert CLIENT_PATH not in result.output
    assert CREDENTIAL not in result.output

    cfg = read_config(tmp_path)["telemetry"]
    assert cfg["enabled"] is True
    assert cfg["org_id"] == "acme"
    assert cfg["events"]["enabled"] is True
    # The OTLP sink must NOT be flipped on by consent while the partition is open.
    assert cfg["otlp"]["enabled"] is False
    # And consent is now effective for the only sink that was turned on.
    assert consent.enabled(tmp_path, sink="events") is True
    assert consent.enabled(tmp_path, sink="otlp") is False


def test_enable_confirmation_mismatch_writes_nothing(tmp_path, monkeypatch, no_network):
    """Typed confirmation must match the org exactly — anything else aborts with
    nothing written (the 'typed' in typed confirmation)."""
    run = _write_run(tmp_path)
    _login_org(tmp_path, monkeypatch, org="acme")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "enable", run.run_id], input="wrong-org\n")
    assert result.exit_code == 1, result.output
    assert "nothing was written" in result.output
    assert not (tmp_path / ".dk" / "config.yaml").exists()


def test_enable_uses_latest_run_by_default(tmp_path, monkeypatch, no_network):
    """With no explicit run id, `enable` renders the most recent run in the
    ledger — the honest demonstration of what would egress next."""
    _write_run(tmp_path)  # older; index of the older run first
    newest = _write_run(tmp_path, run_id="2026-09-05T11-00-00Z-dk.plan-def456")
    run = _real_run()
    _index_run(tmp_path, run)
    _index_run(tmp_path, newest)
    _login_org(tmp_path, monkeypatch, org="acme")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "enable"], input="acme\n")
    assert result.exit_code == 0, result.output
    assert f"Telemetry payload for run {newest.run_id}" in result.output
    assert read_config(tmp_path)["telemetry"]["org_id"] == "acme"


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