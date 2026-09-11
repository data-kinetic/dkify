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

import hashlib
import json
import urllib.request
from http import client as http_client
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import auth
from dkify.cli import app
from dkify.config import read_config, write_config
from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry import consent, journal
from dkify.telemetry.flush import flush
from dkify.telemetry.outbox import Outbox, OutboxItem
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
    from dkify.telemetry.cli import _preview_payload
    assert payload == _preview_payload(tmp_path, run.to_dict())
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
    from dkify.telemetry.cli import _preview_payload
    assert json.loads(result.output) == _preview_payload(tmp_path, run.to_dict())


# --- the registration (the other half of this task) ---------------------------


def test_telemetry_app_is_registered_in_the_root_cli():
    """`telemetry` is a first-class `dkify` subcommand from `cli.py`."""
    result = runner.invoke(app, ["telemetry", "--help"])
    assert result.exit_code == 0, result.output
    assert "preview" in result.output
    assert "enable" in result.output
    assert "flush" in result.output
    assert "status" in result.output
    assert "audit" in result.output


# --- `telemetry enable` — consent is explicit and typed (US-7 / FR-011) -------


def test_enable_refuses_when_org_unset(tmp_path, monkeypatch, no_network):
    """No org id anywhere → refuse, and never write config (FR-011).

    "Anywhere" includes `~/.dk/credentials.json`, so the stored profile has to be pointed
    somewhere empty. Without this the test passes on CI and fails on any machine that has
    run `dkify auth login` — it reads the developer's real org id and finds one set, which
    is a test whose result depends on who runs it. `test_mesh_backends.py` already isolates
    this way; this one did not.
    """
    _write_run(tmp_path)
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "no-credentials.json"))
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


# --- SC-011: the journal's deterministic audit re-render (T022, US-10) --------


def _consented_otlp(tmp_path: Path) -> None:
    """The three consent keys with the OTLP sink on — what a flush needs.

    Written through the REAL `dkify.config.write_config`, exactly the shape
    `telemetry enable` + a manual OTLP flip would leave (FR-011): the flush's
    sink gate reads this file, so the delivery path here is the real one.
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


def _otlp_item(run: Run) -> OutboxItem:
    """A real `OutboxItem` for one run, exactly as the exporter builds it.

    Only constructor output, per the repo's fixture discipline — the item the
    flush will journal is never a hand-written dict.
    """
    return OutboxItem(
        run_id=run.run_id,
        kind="otlp-send",
        created_at=utc_now().isoformat(),
        remote_hash="sha256:" + "ab" * 32,
        endpoint="https://otlp.datakinetic.com",
    )


def test_audit_reproduces_sent_payload(tmp_path):
    """SC-011: audit re-renders EXACTLY what sent.jsonl recorded.

    A real ledger run goes through the whole delivery path — scrub, outbox,
    the flush's state machine (transport stubbed at 201) — and the journal
    line it produces carries the sha of the canonical payload bytes. `audit`
    re-derives that sha from the ledger record and the whitelist projection
    alone and matches it: the journal is the truth of what was sent.
    """
    run = _write_run(tmp_path)
    _consented_otlp(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_otlp_item(run), scrub_run(run.to_dict()))

    delivered = flush(
        tmp_path, transport=lambda item, payload, spans: 201, quiet=True
    )
    assert delivered.total == 1 and delivered.delivered == 1

    verdict = journal.audit(tmp_path, run.run_id)
    assert verdict.matches is True
    # the re-render is the exact payload (projection is deterministic), and the
    # sha it re-derives is the one the journal recorded at delivery time
    assert verdict.payload == scrub_run(run.to_dict())
    assert len(verdict.entries) == 1
    assert verdict.rendered_sha == verdict.entries[0]["payload_sha256"]
    assert verdict.entries[0]["kind"] == "otlp-send"
    assert verdict.entries[0]["http_status"] == 201


def test_audit_flags_a_rewritten_journal_line(tmp_path):
    """A journal line that no longer re-renders to the recorded sha is a flag.

    `[IMMUT]` is enforced on the APPEND path; `audit` exists for the case the
    file was altered anyway. This test plays the adversary — a line whose
    `payload_sha256` was rewritten — and asserts the verdict flips while the
    re-render stays deterministic.
    """
    run = _write_run(tmp_path)
    payload = scrub_run(run.to_dict())
    journal.append(tmp_path, _otlp_item(run), journal.canonical_bytes(payload), 200, utc_now())

    recorded = journal.read(tmp_path)
    asserted_sha = recorded[0]["payload_sha256"]

    # the adversary: rewrite the recorded sha to something the projection
    # cannot reproduce
    lines = journal.read(tmp_path)
    lines[0]["payload_sha256"] = "0" * 64
    journal.journal_path(tmp_path).write_text(
        "\n".join(json.dumps(line, sort_keys=True) for line in lines) + "\n"
    )

    verdict = journal.audit(tmp_path, run.run_id)
    assert verdict.matches is False
    # the re-render is unchanged — it is the RECORDED sha that is the lie
    assert verdict.rendered_sha == asserted_sha
    assert verdict.entries[0]["payload_sha256"] != verdict.rendered_sha


def test_audit_with_nothing_recorded_is_not_a_match(tmp_path):
    """No journal line for the run → entries is empty and matches is False.

    A run that was never delivered is not a run to certify: the audit asserts
    what left the machine, and silence is not a verdict that says anything was
    sent.
    """
    run = _write_run(tmp_path)
    verdict = journal.audit(tmp_path, run.run_id)
    assert verdict.entries == []
    assert verdict.matches is False
    # the re-render still works — it is the journal that has nothing to say
    assert verdict.rendered_sha == hashlib.sha256(
        journal.canonical_bytes(scrub_run(run.to_dict()))
    ).hexdigest()


def test_audit_refuses_when_the_record_cannot_be_re_rendered(tmp_path):
    """A ledger record that is missing or does not project validly is a refusal,
    not a match — there is nothing to compare against the journal ([ZVAL])."""
    with pytest.raises(ValueError, match="no run"):
        journal.audit(tmp_path, "no-such-run")

    record = _real_run().to_dict()
    del record["kind"]  # scrub then projects kind: null, which the schema forbids
    run_dir = tmp_path / ".dk" / "runs" / record["run_id"]
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps(record, indent=2))
    with pytest.raises(ValueError, match="valid payload"):
        journal.audit(tmp_path, record["run_id"])


# --- the CLI wiring (T023): flush --quiet, status, audit <run_id> ------------


def _stub_transport(status: int):
    """The delivery seam for CLI tests: no socket is ever opened.

    The CLI flush command reaches `flush.flush()`, which reads the transport
    global at call time — monkeypatching `dkify.telemetry.flush.post_to_sink`
    replaces it, exactly as the exporter tests drive the same state machine
    through the `transport=` argument.
    """

    def _transport(item, payload, spans):
        return status

    return _transport


def test_flush_command_quiet_delivers_and_journals(tmp_path, monkeypatch):
    """`dkify telemetry flush --quiet` — the detached loop, run by hand.

    Drives the REAL CLI command through the REAL delivery path (consent +
    outbox + journal) with a stubbed transport at the module seam: the item is
    delivered, the journal gains exactly one append-only line, the outbox is
    emptied, and `--quiet` produces no chatter on stdout (the exporter spawns
    with stdio devnulled, so the quiet contract is what keeps that spawn from
    writing anywhere).
    """
    run = _write_run(tmp_path)
    _consented_otlp(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_otlp_item(run), scrub_run(run.to_dict()))
    monkeypatch.setattr("dkify.telemetry.cli.flush_outbox", lambda root, **kwargs: __import__("dkify.telemetry.flush", fromlist=["flush"]).flush(root, transport=_stub_transport(201), **kwargs))
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "flush", "--quiet"])
    assert result.exit_code == 0, result.output
    assert result.output == ""  # quiet: nothing on stdout

    entries = journal.read(tmp_path)
    assert len(entries) == 1
    assert entries[0]["run_id"] == run.run_id
    assert entries[0]["kind"] == "otlp-send"
    assert entries[0]["http_status"] == 201
    assert outbox.load(run.run_id) is None  # a delivered item leaves the queue


def test_flush_command_reports_counts_without_quiet(tmp_path, monkeypatch):
    """Without `--quiet`, the flush's summary names what the pass touched.

    The numbers come from `FlushResult` — the same object the detached spawn
    would have produced — so a manual run and an automatic one agree.
    """
    run = _write_run(tmp_path)
    _consented_otlp(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_otlp_item(run), scrub_run(run.to_dict()))
    monkeypatch.setattr("dkify.telemetry.cli.flush_outbox", lambda root, **kwargs: __import__("dkify.telemetry.flush", fromlist=["flush"]).flush(root, transport=_stub_transport(503), **kwargs))  # retry
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "flush"])
    assert result.exit_code == 0, result.output
    assert "1 delivered" not in result.output
    assert "1 retried" in result.output
    assert outbox.load(run.run_id) is not None  # a retried item stays in the queue
    assert journal.read(tmp_path) == []  # and nothing was journaled


def test_flush_command_kill_switch_is_zero_side_effects(tmp_path, monkeypatch):
    """SC-009 through the CLI: `DK_TELEMETRY=0` suppresses even a manual flush
    — no journal append, the outbox item simply waits."""
    run = _write_run(tmp_path)
    _consented_otlp(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_otlp_item(run), scrub_run(run.to_dict()))
    monkeypatch.setenv("DK_TELEMETRY", "0")
    monkeypatch.setattr("dkify.telemetry.cli.flush_outbox", lambda root, **kwargs: __import__("dkify.telemetry.flush", fromlist=["flush"]).flush(root, transport=_stub_transport(201), **kwargs))
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "flush", "--quiet"])
    assert result.exit_code == 0, result.output
    assert result.output == ""
    assert journal.read(tmp_path) == []
    assert outbox.load(run.run_id) is not None  # still pending — nothing was sent


# --- `telemetry status` — the local readout -----------------------------------


def test_status_reports_a_dormant_project(tmp_path, monkeypatch):
    """A project telemetry has never touched: effective off, empty queue and
    journal — and the readout says WHY (which key is missing), not just "off"."""
    _write_run(tmp_path)
    assert not (tmp_path / ".dk" / "config.yaml").exists(), "fixture must be pre-enable"
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "status"])
    assert result.exit_code == 0, result.output
    assert "kill switch     off" in result.output
    assert "effective" in result.output and "telemetry.enabled is false" in result.output
    assert "org id          (unset)" in result.output
    assert "pending         0" in result.output
    assert "dead-lettered   0" in result.output
    assert "entries         0" in result.output


def test_status_reports_consent_queue_and_journal(tmp_path, monkeypatch):
    """status with everything live: consent on for the otlp sink, then a
    delivered item — pending falls to 0 and the journal says 1 entry."""
    run = _write_run(tmp_path)
    _consented_otlp(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_otlp_item(run), scrub_run(run.to_dict()))
    monkeypatch.setattr("dkify.telemetry.cli.flush_outbox", lambda root, **kwargs: __import__("dkify.telemetry.flush", fromlist=["flush"]).flush(root, transport=_stub_transport(201), **kwargs))
    monkeypatch.chdir(tmp_path)

    before = runner.invoke(app, ["telemetry", "status"])
    assert before.exit_code == 0, before.output
    assert "on" in before.output
    assert "org id          acme" in before.output
    assert "pending         1" in before.output
    assert "entries         0" in before.output
    assert "otlp            on" in before.output
    assert "events          off" in before.output

    runner.invoke(app, ["telemetry", "flush", "--quiet"])
    after = runner.invoke(app, ["telemetry", "status"])
    assert after.exit_code == 0, after.output
    assert "pending         0" in after.output
    assert "entries         1" in after.output
    assert "last delivery" in after.output
    assert "otlp-send" in after.output
    assert "http 201" in after.output


def test_status_shows_the_kill_switch(tmp_path, monkeypatch):
    """`DK_TELEMETRY=0` is visible in the readout: the gate says ON and the
    effective state explains the switch, not the config."""
    _write_run(tmp_path)
    monkeypatch.setenv("DK_TELEMETRY", "0")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "status"])
    assert result.exit_code == 0, result.output
    assert "kill switch     ON (DK_TELEMETRY=0)" in result.output
    assert "effective" in result.output and "DK_TELEMETRY=0" in result.output


# --- `telemetry audit <run_id>` — the determinism check (SC-011) --------------


def test_audit_command_reproduces_exactly_what_sent_jsonl_recorded(
    tmp_path, monkeypatch
):
    """SC-011 through the CLI: `telemetry audit <run_id>` re-renders EXACTLY
    what the journal recorded — the payload JSON printed is the same object
    whose sha `sent.jsonl` certified, and the verdict is exit 0.

    The whole path is real except the wire: a ledger run → outbox → `telemetry
    flush --quiet` (transport stubbed) → journal line → `telemetry audit`.
    """
    run = _write_run(tmp_path)
    _consented_otlp(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_otlp_item(run), scrub_run(run.to_dict()))
    monkeypatch.setattr("dkify.telemetry.cli.flush_outbox", lambda root, **kwargs: __import__("dkify.telemetry.flush", fromlist=["flush"]).flush(root, transport=_stub_transport(201), **kwargs))
    monkeypatch.chdir(tmp_path)

    flushed = runner.invoke(app, ["telemetry", "flush", "--quiet"])
    assert flushed.exit_code == 0, flushed.output

    result = runner.invoke(app, ["telemetry", "audit", run.run_id])
    assert result.exit_code == 0, result.output
    assert "Audit OK" in result.output
    assert "otlp-send" in result.output
    assert "http 201" in result.output

    # The re-render IS the exact payload (projection is deterministic), and its
    # printed JSON equals scrub_run's output — what sent.jsonl actually holds.
    payload_text = result.output.split("Re-render (exactly what was sent):", 1)[1].strip()
    assert json.loads(payload_text) == scrub_run(run.to_dict())
    # The whitelist held end-to-end: secrets never reached the audit screen.
    assert CLIENT_PATH not in result.output
    assert CREDENTIAL not in result.output


def test_audit_command_flags_a_rewritten_journal_line(tmp_path, monkeypatch):
    """A journal line whose sha was altered flips the CLI verdict to exit 1
    while the re-render stays deterministic (the journal is the lie)."""
    run = _write_run(tmp_path)
    payload = scrub_run(run.to_dict())
    journal.append(tmp_path, _otlp_item(run), journal.canonical_bytes(payload), 200, utc_now())

    lines = journal.read(tmp_path)
    lines[0]["payload_sha256"] = "0" * 64
    journal.journal_path(tmp_path).write_text(
        "\n".join(json.dumps(line, sort_keys=True) for line in lines) + "\n"
    )
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "audit", run.run_id])
    assert result.exit_code == 1
    assert "Audit MISMATCH" in result.output
    assert "altered" in result.output
    # the re-render is printed anyway — the audit shows both sides
    assert "Re-render (exactly what was sent):" in result.output


def test_audit_command_nothing_recorded_exits_nonzero(tmp_path, monkeypatch):
    """No journal line for the run → exit 1 with the honest reason: audit
    certifies deliveries, and silence is not a certification."""
    run = _write_run(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "audit", run.run_id])
    assert result.exit_code == 1
    assert "Audit MISMATCH" in result.output
    assert "no delivery line" in result.output
    assert "Re-render (exactly what was sent):" in result.output


def test_audit_command_unknown_run(tmp_path, monkeypatch):
    """A run that is not in the ledger is a refusal with the reason on screen
    — never a fabricated verdict."""
    _write_run(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["telemetry", "audit", "no-such-run"])
    assert result.exit_code == 1
    assert "no-such-run" in result.output


def test_flush_status_audit_outside_a_project(tmp_path, monkeypatch):
    """All three wired commands refuse outside a `.dk` directory, naming the
    thing they read — the same posture as preview and enable."""
    monkeypatch.chdir(tmp_path)
    for args in (
        ["telemetry", "flush"],
        ["telemetry", "status"],
        ["telemetry", "audit", "whatever"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 1, f"{args}: {result.output}"
        assert ".dk" in result.output, f"{args}: {result.output}"