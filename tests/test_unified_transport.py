"""Real Python contracts, durable receipts and isolated queue scenarios. [NOLOG]"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import jsonschema
import pytest

from dkify.config import read_config, write_config
from dkify.ledger.schema import Outcome, Run, TokenUsage
from dkify.run_sync import canonical_bytes, content_hash, envelope, project_sync_run, sync_schema, valid_receipt
from dkify.telemetry import journal, probes
from dkify.telemetry.exporter import export_run
from dkify.telemetry.flush import DeliveryResponse, _authorization, capabilities_ready, flush
from dkify.telemetry.otlp import encode
from dkify.telemetry.outbox import Outbox
from dkify.telemetry.spans import spans_from_run

BASE = "https://api.example.test"
AT = datetime(2026, 9, 11, tzinfo=UTC)


def configure(root, *, events=True, otlp=False, org="org_contract", profile="default"):
    write_config(root, {"telemetry": {"enabled": True, "org_id": org, "profile": profile,
                                       "events": {"enabled": events, "endpoint": BASE},
                                       "otlp": {"enabled": otlp, "endpoint": "https://collector.example.test"}}})


def run():
    return Run(run_id="run-" + str(uuid4()), command="dk-implement", kind="task", task_id="T001",
               started_at=AT, ended_at=AT + timedelta(seconds=1), dry_run=True,
               outcome="reviewer_unavailable", tokens=TokenUsage(None, 7, None))


def receipt(payload, **extra):
    return {"schema": "dk.run.receipt.v1", "run_id": payload["run"]["run_id"],
            "mutation_id": payload["mutation_id"], "content_hash": payload["content_hash"],
            "stored": True, "replayed": False, "id": "00000000-0000-4000-8000-000000000001", **extra}


def enqueue(root, monkeypatch, **config):
    configure(root, **config)
    monkeypatch.setattr("dkify.telemetry.exporter.repo_remote", lambda root: None)
    source = run()
    assert export_run(source, root, detach=False) == 1 + int(config.get("otlp", False))
    return source, list(Outbox(root).items())


def test_python_golden_fixture_matches_jcs_and_emitted_schema():
    fixture = json.loads((Path(__file__).parents[1] / "fixtures/contracts/run-sync-v1.json").read_text())
    request = fixture["request"]
    jsonschema.validate(request, sync_schema())
    assert content_hash(request["run"]) == request["content_hash"]
    assert canonical_bytes(request["run"]).decode() == fixture["canonical_run"]
    assert canonical_bytes({"unicode": "café", "number": 1.0, "exponent": 1e-7}).decode() == '{"exponent":1e-7,"number":1,"unicode":"café"}'


def test_projection_keeps_outcomes_lineage_dry_run_and_unknown_metrics():
    from typing import get_args
    source = run()
    source.workspace_id, source.agent_session_id = "workspace-1", "session-1"
    source.source_revision, source.attempt = "abc123", 2
    source.files_touched = ["/private/customer/file"]
    source.session_token, source.result = "secret", {"review": "private review"}
    for outcome in get_args(Outcome):
        source.outcome = outcome
        projected = project_sync_run(source)
        jsonschema.validate(envelope(projected), sync_schema())
        # config_error/auth_error (Minor 8, DK-OS PR 3) are new local outcomes that are
        # NOT in the frozen wire enum (WIRE_OUTCOMES) — they project onto "failed" the
        # same way done_with_findings projects onto "done".
        if outcome == "done_with_findings":
            expected = "done"
        elif outcome in ("config_error", "auth_error"):
            expected = "failed"
        elif outcome == "discarded":  # #256: an operator verdict, projected like the above
            expected = "cancelled"
        else:
            expected = outcome
        assert projected["dry_run"] is True and projected["outcome"] == expected
        assert projected["attempt"] == 2 and projected["workspace_id"] == "workspace-1"
        assert projected["tokens"]["prompt"] is None and projected["turns"] is None
        assert projected["files_touched_count"] == 1
        assert "/private/" not in json.dumps(projected) and "secret" not in json.dumps(projected)
        assert "result" not in projected


@pytest.mark.parametrize("changes", [{"stored": False}, {"mutation_id": str(uuid4())},
                                     {"content_hash": "sha256:" + "0" * 64}, {"replayed": 1}, {"id": "bad"}])
def test_only_matching_explicit_durable_receipt_is_accepted(changes):
    request = envelope(project_sync_run(run()))
    assert not valid_receipt(receipt(request, **changes), request)
    assert valid_receipt(receipt(request), request)


@pytest.mark.parametrize("response", [DeliveryResponse(201, {"stored": False}), DeliveryResponse(200, {}),
                                       DeliveryResponse(204, None), DeliveryResponse(409, {}), 201])
def test_ambiguous_success_retains_pending_mutation(tmp_path, monkeypatch, response):
    _, items = enqueue(tmp_path, monkeypatch)
    item = items[0]
    result = flush(tmp_path, now=AT, transport=lambda *args: response, capability_probe=lambda *args: True)
    assert result.retried == 1 and not journal.read(tmp_path)
    assert Outbox(tmp_path).load(item.delivery_id).mutation_id == item.mutation_id


def test_receipt_journals_before_delete_and_preserves_hash(tmp_path, monkeypatch):
    _, items = enqueue(tmp_path, monkeypatch)
    item = items[0]
    response = lambda item, payload, spans: DeliveryResponse(201, receipt(payload))
    result = flush(tmp_path, now=AT, transport=response, capability_probe=lambda *args: True)
    assert result.delivered == 1 and not list(Outbox(tmp_path).items())
    entry = journal.read(tmp_path)[0]
    assert entry["mutation_id"] == item.mutation_id and entry["receipt"]["stored"]


def test_dual_sinks_are_independent_and_optout_does_not_clear_data(tmp_path, monkeypatch):
    _, items = enqueue(tmp_path, monkeypatch, otlp=True)
    event = next(item for item in items if item.kind == "harness-events")
    otlp = next(item for item in items if item.kind == "otlp-send")
    assert event.delivery_id != otlp.delivery_id
    configure(tmp_path, events=False, otlp=True)
    seen = []
    def deliver(item, payload, spans):
        seen.append(item.kind)
        return DeliveryResponse(200, {})
    result = flush(tmp_path, now=AT, transport=deliver)
    assert result.delivered == result.deferred == 1 and seen == ["otlp-send"]
    assert Outbox(tmp_path).load(event.delivery_id) is not None


@pytest.mark.parametrize("failed_sink", ["otlp", "events"])
@pytest.mark.parametrize("failure", ["destination", "storage", "credential"])
def test_one_sink_export_failure_does_not_suppress_the_other(tmp_path, monkeypatch, capsys, failed_sink, failure):
    from dkify.credential_store import CredentialStoreError
    configure(tmp_path, otlp=True)
    monkeypatch.setattr("dkify.telemetry.exporter.repo_remote", lambda root: None)
    monkeypatch.setattr("dkify.telemetry.exporter._otlp_subject", lambda: "")
    if failure == "destination":
        config = read_config(tmp_path)
        config["telemetry"][failed_sink]["endpoint"] = "https://user:DO_NOT_PRINT@invalid.example.test"
        write_config(tmp_path, config)
    else:
        write = Outbox.write
        failed_kind = "otlp-send" if failed_sink == "otlp" else "harness-events"
        def refuse_one(outbox, item, payload):
            if item.kind == failed_kind:
                error = OSError if failure == "storage" else CredentialStoreError
                raise error("DO_NOT_PRINT")
            return write(outbox, item, payload)
        monkeypatch.setattr(Outbox, "write", refuse_one)
    spawned = []
    monkeypatch.setattr("dkify.telemetry.exporter._spawn_flush", lambda root: spawned.append(root))
    assert export_run(run(), tmp_path) == 1
    expected = "harness-events" if failed_sink == "otlp" else "otlp-send"
    assert [item.kind for item in Outbox(tmp_path).items()] == [expected]
    assert spawned == [tmp_path]
    diagnostic = capsys.readouterr().err
    assert failed_sink in diagnostic and "DO_NOT_PRINT" not in diagnostic


@pytest.mark.parametrize("config", [{"org": "org_other"}, {"profile": "other"}])
def test_switching_tenant_or_profile_does_not_rebind_existing_queue(tmp_path, monkeypatch, config):
    _, items = enqueue(tmp_path, monkeypatch)
    configure(tmp_path, **config)
    result = flush(tmp_path, now=AT, transport=lambda *args: pytest.fail("foreign delivery"), capability_probe=lambda *args: True)
    assert result.deferred == 1 and Outbox(tmp_path).load(items[0].delivery_id)


def test_actual_wire_uses_capabilities_exact_url_ua_profile_and_ack(tmp_path, monkeypatch):
    _, items = enqueue(tmp_path, monkeypatch)
    item = items[0]
    credential = SimpleNamespace(org_id=item.org_id, api_base=BASE, token="test-bearer")
    monkeypatch.setattr("dkify.telemetry.flush.auth.active_credential", lambda name: credential)
    observed = []
    class Response:
        status = 200
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps(self.body).encode()
    def open_request(request, timeout):
        observed.append(request)
        if request.get_method() == "GET":
            return Response({"schema": "dk.capabilities.v1", "orgId": item.org_id,
                             "schemas": ["dk.run.sync.v1"], "capabilities": {"runSync": True}})
        payload = json.loads(request.data)
        assert payload["content_hash"] == content_hash(payload["run"])
        return Response(receipt(payload))
    monkeypatch.setattr("urllib.request.urlopen", open_request)
    assert flush(tmp_path, now=AT).delivered == 1
    assert [req.full_url for req in observed] == [BASE + "/orgs/org_contract/capabilities", BASE + "/orgs/org_contract/runs/sync"]
    assert all(req.get_header("User-agent").startswith("dkify/") for req in observed)
    assert observed[-1].get_header("Idempotency-key") == item.mutation_id
    assert probes.latest(tmp_path, org_id=item.org_id, endpoint=BASE)["ready"] == 1
    assert probes.latest(tmp_path, org_id="org_other", endpoint=BASE) is None
    credential.org_id = "org_other"
    assert _authorization(item) == ""


def test_otlp_export_is_standard_shape_with_nanoseconds_and_typed_attributes():
    source = run()
    output = encode(spans_from_run(project_sync_run(source), remote_hash="sha256:" + "a" * 64))
    spans = output["resourceSpans"][0]["scopeSpans"][0]["spans"]
    root = spans[0]
    assert len(root["traceId"]) == 32 and len(root["spanId"]) == 16
    assert int(root["endTimeUnixNano"]) - int(root["startTimeUnixNano"]) == 1_000_000_000
    attrs = {item["key"]: item["value"] for item in root["attributes"]}
    assert "gen_ai.usage.input_tokens" not in attrs
    assert attrs["gen_ai.usage.output_tokens"] == {"intValue": "7"}
    assert "spans" not in output  # private legacy wrapper must never return


def test_live_verification_creates_new_correlated_run_and_requires_readback(tmp_path, monkeypatch):
    import dkify.telemetry.verify_live as live
    configure(tmp_path)
    saved = []
    class RecordingLedger:
        def __init__(self, root): pass
        def save(self, source, *, export):
            assert export is False and source.dry_run is True
            saved.append(source)
    monkeypatch.setattr(live, "Ledger", RecordingLedger)
    monkeypatch.setattr("dkify.telemetry.exporter.repo_remote", lambda root: None)
    monkeypatch.setattr("dkify.telemetry.flush.auth.active_credential", lambda name: SimpleNamespace(org_id="org_contract", api_base=BASE, token="test"))
    latest = {}
    class Response:
        status = 200
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps(self.body).encode()
    def server(request, timeout):
        if request.full_url.endswith("capabilities"):
            return Response({"schema": "dk.capabilities.v1", "orgId": "org_contract", "schemas": ["dk.run.sync.v1"], "capabilities": {"runSync": True}})
        if request.get_method() == "POST":
            latest.update(json.loads(request.data))
            return Response(receipt(latest))
        assert request.get_header("Authorization") == "Bearer test"
        return Response({"runId": latest["run"]["run_id"], "syncPayload": latest["run"], "syncPayloadHash": latest["content_hash"]})
    monkeypatch.setattr("urllib.request.urlopen", server)
    first, second = live.verify_live(tmp_path), live.verify_live(tmp_path)
    assert first.verified and second.verified and first.run_id != second.run_id
    assert [source.run_id for source in saved] == [first.run_id, second.run_id]
    monkeypatch.setattr(live, "flush", lambda *args, **kwargs: None)
    pending = live.verify_live(tmp_path)
    assert pending.state == "pending" and not pending.verified
    assert pending.run_id not in (first.run_id, second.run_id)


def test_live_verification_never_enables_consent(tmp_path, monkeypatch):
    from dkify.telemetry.verify_live import verify_live
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: pytest.fail("disabled egress"))
    result = verify_live(tmp_path)
    assert result.state == "blocked" and result.run_id is None
    assert not (tmp_path / ".dk").exists()


def test_queued_endpoint_cannot_redirect_bound_credentials(tmp_path, monkeypatch):
    from dkify.telemetry.flush import post_to_sink
    _, items = enqueue(tmp_path, monkeypatch)
    original = items[0]
    monkeypatch.setattr("dkify.telemetry.flush.auth.active_credential", lambda name: SimpleNamespace(org_id=original.org_id, api_base=BASE, token="private", expired=False))
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("mismatched endpoint received credentials"))
    altered = replace(original, endpoint="https://another.test/collect")
    assert _authorization(altered) == ""
    assert post_to_sink(altered, {}, []).status == 401
    monkeypatch.setattr("dkify.telemetry.flush.auth.active_credential", lambda name: SimpleNamespace(org_id=original.org_id, api_base=BASE, token="expired", expired=True))
    assert _authorization(original) == ""
