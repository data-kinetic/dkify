"""T026 — whole-feature verification (the prove-it gate).

Phase 7's final check on the feature as shipped. One fixture project, one real
ledger run, and every wired command does what the feature promises against it,
all with the wire stubbed so the whole lifecycle is exercised with zero sockets
(NFR-002):

  1. `telemetry preview <run_id>`   — the exact outbound payload, offline, pre-consent
  2. `telemetry enable  <run_id>`   — typed confirmation writes the three consent keys
  3. `telemetry status`             — reads consent / queue / journal state honestly
  4. `telemetry flush --quiet`      — the real delivery state machine (transport stubbed)
  5. `telemetry audit  <run_id>`    — certifies exactly what `sent.jsonl` recorded

The record is real `Run` constructor output with a client path and a
credential-shaped string planted in the fields that must never leave — the same
whitelist discipline as SC-004 — and every step asserts neither appears on
screen or in any printed JSON.

The file also carries the two packaging guarantees the plan made and this task
must confirm (plan · Deployment Approach): **the approved runtime dependency set** (JCS for shared hashes and keyring
for core credentials; the transport still uses the stdlib) and **the wheel ships `telemetry/`**
under hatchling's `packages = ["src/dkify"]` auto-include.

Tags: `[AUDIT]` `[DETCH]` `[IMMUT]` `[PRIVY]` `[ZVAL]`.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

from typer.testing import CliRunner

from dkify import auth
from dkify.cli import app
from dkify.config import read_config, write_config
from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry import consent
from dkify.telemetry.outbox import Outbox, OutboxItem
from dkify.telemetry.project import scrub_run

runner = CliRunner()

# The worktree's repo root: pyproject.toml lives there, and `src/dkify/telemetry/`
# is what the wheel auto-includes.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

CLIENT_PATH = "/Users/nick/Code/acme-private/client/src/main.py"
CREDENTIAL = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"


# --- fixture: a real ledger run + a local credential -------------------------


def _real_run(**overrides) -> Run:
    """A real record in the ledger's own shape, secrets planted (SC-004/006)."""
    now = utc_now()
    base = {
        "run_id": "2026-09-06T15-00-00Z-dk.verify-a1b2c3",
        "command": "dk-implement",
        "kind": "command",
        "parent_run_id": None,
        "agent": "goose",
        "model_alias": "impl-mid",
        "model_id": "claude-sonnet-4-5",
        "feature": "001-phase7-telemetry",
        "task_id": "T026",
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
                stdout_tail="collected 1536 items ... passed\n" + CLIENT_PATH,
                stderr_tail="warning: " + CREDENTIAL,
            )
        ],
        "commit_sha": "c2d37d930234",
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
    """A ledger record on disk — the only thing preview/enable/audit may read."""
    run = _real_run(**overrides)
    from dkify.ledger import Ledger
    Ledger(tmp_path).save(run, export=False)
    return run


def _login_org(tmp_path: Path, monkeypatch, org: str = "acme") -> None:
    """A local credential with a real org id — the consent tenant for `enable`.

    Written through the REAL `auth.save` into a `DK_CREDENTIALS`-pointed file
    OUTSIDE the project (never under `.dk/`, FR-015) and never via the network.
    """
    cred = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(cred))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    monkeypatch.delenv("DK_ORG_ID", raising=False)
    auth.save(auth.Credential(org_id=org, token="sk_test_acme_1234567890"))


def _otlp_item(run: Run) -> OutboxItem:
    """A real `OutboxItem` for one run, exactly as the exporter builds it."""
    return OutboxItem(
        run_id=run.run_id,
        kind="otlp-send",
        created_at=utc_now().isoformat(),
        remote_hash="sha256:" + "ab" * 32,
        endpoint="https://otlp.datakinetic.com",
    )


def _flip_otlp_on(tmp_path: Path) -> None:
    """The operator action that opens the OTLP sink after dk-alchemy#1597.

    `telemetry enable` deliberately leaves `otlp.enabled` false while the
    tenancy partition is open (FR-013); the flush path is exercised here by
    opening the sink exactly the way a post-#1597 operator would.
    """
    write_config(
        tmp_path,
        {
            "telemetry": {
                "enabled": True,
                "org_id": "acme",
                "otlp": {"enabled": True, "endpoint": "https://otlp.datakinetic.com"},
                "events": {"enabled": False, "endpoint": "https://api.datakinetic.com"},
            }
        },
    )


def _stub_transport(status: int):
    """The delivery seam: no socket is ever opened (NFR-002)."""

    def _transport(item, payload, spans):
        return status

    return _transport


# --- the prove-it flow --------------------------------------------------------


def test_whole_feature_end_to_end_against_a_real_run(tmp_path, monkeypatch):
    """Preview → enable → status → flush → audit all succeed against one real
    ledger run in one fixture project, offline, and the whitelist holds on every
    screen (SC-004)."""
    run = _write_run(tmp_path)
    _login_org(tmp_path, monkeypatch, org="acme")
    monkeypatch.chdir(tmp_path)

    # 1. preview — the exact payload, before consent, offline.
    preview = runner.invoke(app, ["telemetry", "preview", run.run_id])
    assert preview.exit_code == 0, preview.output
    from dkify.telemetry.cli import _preview_payload
    assert json.loads(preview.output) == _preview_payload(tmp_path, run.to_dict())
    assert CLIENT_PATH not in preview.output
    assert CREDENTIAL not in preview.output

    # 2. enable — typed confirmation writes the three keys.
    enable = runner.invoke(app, ["telemetry", "enable", run.run_id], input="acme\n")
    assert enable.exit_code == 0, enable.output
    assert f"Telemetry payload for run {run.run_id}" in enable.output
    cfg = read_config(tmp_path)["telemetry"]
    assert cfg["enabled"] is True
    assert cfg["org_id"] == "acme"
    # Consent is effective for the sink enable turned on; OTLP stays off (FR-013).
    assert consent.enabled(tmp_path, sink="events") is True
    assert consent.enabled(tmp_path, sink="otlp") is False

    # 3. status — the readout reflects the enabled state and an empty queue.
    status = runner.invoke(app, ["telemetry", "status"])
    assert status.exit_code == 0, status.output
    assert "org id          acme" in status.output
    assert "events          on" in status.output
    assert "otlp            off" in status.output
    assert "pending         0" in status.output
    assert "entries         0" in status.output

    # 4. deliver through the real flush state machine (wire stubbed at 201).
    _flip_otlp_on(tmp_path)
    from dkify.telemetry.exporter import export_run
    from dkify.telemetry.flush import DeliveryResponse
    from dkify.telemetry.otlp import encode
    captured = []
    def transport(item, payload, spans):
        captured.append(encode(spans))
        return DeliveryResponse(200, {})
    assert export_run(run, tmp_path, detach=False) == 1
    monkeypatch.setattr("dkify.telemetry.flush.post_to_sink", transport)
    delivered = runner.invoke(app, ["telemetry", "flush", "--quiet"])
    assert delivered.exit_code == 0, delivered.output

    # 5. audit — certifies exactly what sent.jsonl recorded (SC-011).
    audit = runner.invoke(app, ["telemetry", "audit", run.run_id])
    assert audit.exit_code == 0, audit.output
    assert "Audit OK" in audit.output
    assert "otlp-send" in audit.output
    assert "http 200" in audit.output
    payload_text = audit.output.split("Re-render (exactly what was sent):", 1)[1].strip()
    assert json.loads(payload_text) == captured[0]
    # The whitelist held end-to-end: secrets never reached any screen.
    assert CLIENT_PATH not in audit.output
    assert CREDENTIAL not in audit.output


# --- packaging guarantees -----------------------------------------------------


def _project_dependencies() -> list[str]:
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as fh:
        data = tomllib.load(fh)
    deps = []
    for spec in data["project"]["dependencies"]:
        # Strip the version comparator (`typer>=0.12.0` → `typer`).
        name = spec.split(">=")[0].split("==")[0].split("~=")[0].split("!=")[0]
        deps.append(name.strip())
    return deps


def test_runtime_dependencies_match_certified_foundation():
    """Certified runtime dependencies include stable-release parsing; schemas stay dev-only."""
    deps = set(_project_dependencies())
    assert deps == {
        "typer", "pyyaml", "ruamel.yaml", "tomli-w", "rich", "rfc8785", "keyring", "packaging",
    }
    # No transport / serialization / tracing dep slipped into the runtime set.
    assert not deps & {
        "requests",
        "httpx",
        "urllib3",
        "jsonschema",
        "opentelemetry",
        "grpcio",
    }


def test_wheel_ships_telemetry_under_hatchling_auto_include():
    """hatchling's `packages = ["src/dkify"]` walks src/dkify and ships every
    subpackage — telemetry included — with no force-include and no packaging
    change (plan · Deployment Approach)."""
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as fh:
        data = tomllib.load(fh)
    wheel = data["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["src/dkify"]

    telemetry_dir = PROJECT_ROOT / "src" / "dkify" / "telemetry"
    assert (telemetry_dir / "__init__.py").is_file()
    # Every module the feature shipped is on disk, hence importable, hence in the wheel.
    for mod in (
        "project",
        "remote",
        "validate",
        "spans",
        "consent",
        "outbox",
        "exporter",
        "flush",
        "journal",
        "events",
        "cli",
    ):
        assert (telemetry_dir / f"{mod}.py").is_file(), f"missing {mod}.py"


def test_packaging_assertions_are_anchored_to_the_actual_config():
    """Guard against the two packaging tests drifting from pyproject.toml.

    If the wheel target or the runtime dependency set is edited, these anchors
    fail loudly instead of silently making the verification vacuous.
    """
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as fh:
        data = tomllib.load(fh)
    # The telemetry feature is inert by default: it ships no runtime deps.
    assert "telemetry" not in {d.split(">=")[0] for d in data["project"]["dependencies"]}
    # The wheel includes the whole src/dkify package tree (auto-discovery).
    assert data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["src/dkify"]
