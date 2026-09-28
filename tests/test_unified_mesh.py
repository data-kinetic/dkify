"""Mesh lifecycle imports, loss recovery, pagination and binding. [NOLOG]"""
from datetime import UTC, date, datetime, timedelta
import json
from uuid import uuid4

import pytest

from dkify.mesh.backends.base import MeshConflict, MeshUnavailable
from dkify.mesh.backends import http
from dkify.mesh.backends.http import HttpBackend
from dkify.mesh.migration import import_record, migrate
from dkify.mesh.records import MeshHandoff, MeshResponse, MeshDecision, MeshProject, MeshStatus
from dkify.run_sync import content_hash

AT = datetime(2026, 8, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def import_route(monkeypatch):
    """`POST import` is Carbon's; DK-OS does not expose it (#372), so the client refuses it.
    The import client is kept for when it does, and these tests exercise it."""
    monkeypatch.setattr(http, "DKOS_ROUTES", http.DKOS_ROUTES + (("POST", "import"),))


def backend(tmp_path, **kwargs):
    return HttpBackend(api_base=kwargs.pop("api_base", "https://api.example.test"),
                       org_id=kwargs.pop("org_id", "org_one"), org_slug=kwargs.pop("org_slug", "acme"),
                       token="test", cache_dir=tmp_path / "cache", queue_dir=tmp_path / "queue", **kwargs)


def handoff(index=0):
    return MeshHandoff(id=f"source-handoff-{index}", frm="dkify", to="carbon", topic="contract", tag="dk",
                       body="context", opened_by="agent:old", opened_at=AT, state="closed",
                       closed_at=AT + timedelta(days=2), closed_by="agent:review", close_reason="accepted",
                       revision=3, responses=(MeshResponse(AT + timedelta(days=1), "reviewer", "done"),))


def test_status_canonical_activity_retains_legacy_alias_and_refuses_conflicts():
    status = MeshStatus.from_dict({"activity": "implement", "project": "carbon"})
    assert status.activity == status.stage == "implement"
    assert status.to_dict()["activity"] == status.to_dict()["stage"]
    assert MeshStatus(project="carbon", stage="plan").activity == "plan"
    with pytest.raises(ValueError, match="agree"):
        MeshStatus(project="carbon", stage="plan", activity="implement")


def test_first_network_attempt_and_queued_retry_use_identical_mutation(tmp_path, monkeypatch):
    target = backend(tmp_path)
    keys = []
    def lost(method, path, **kwargs):
        keys.append(kwargs["idempotency_key"])
        raise MeshUnavailable("response lost after server stored record")
    monkeypatch.setattr(target, "_request", lost)
    target.open_handoff(handoff())
    assert target.pending() == 1
    def replay(method, path, **kwargs):
        keys.append(kwargs["idempotency_key"])
        return {"id": "same-server-id"}
    monkeypatch.setattr(target, "_request", replay)
    assert target.sync().pushed
    assert keys[0] == keys[1] and target.pending() == 0


def test_destination_query_cache_isolation_and_complete_pagination(tmp_path, monkeypatch):
    target = backend(tmp_path)
    assert target.cache_dir != backend(tmp_path, org_id="org_two").cache_dir
    assert target.cache_dir != backend(tmp_path, api_base="https://other.example.test").cache_dir
    assert target.queue_dir != backend(tmp_path, profile="other").queue_dir
    requests = []
    def paged(method, path, params):
        requests.append(params)
        return [{"id": str(i), "fromProject": "a", "toProject": "b", "topic": "test", "state": "OPEN"}
                for i in range(params["offset"], min(params["offset"] + params["limit"], 1007))]
    monkeypatch.setattr(target, "_request", paged)
    assert len(target.list_handoffs("dk", state="open")) == 1007
    assert [params["offset"] for params in requests] == [0, 500, 1000]
    monkeypatch.setattr(target, "_request", lambda *args, **kwargs: (_ for _ in ()).throw(MeshUnavailable("offline")))
    assert len(target.list_handoffs("dk", state="open")) == 1007
    with pytest.raises(MeshUnavailable):
        target.list_handoffs("dk", state="closed")


def import_reply(body, *, replayed=False):
    return {"schema": "dk.mesh.import.receipt.v1", "kind": body["kind"],
            "sourceId": body["record"]["sourceId"], "contentHash": body["contentHash"],
            "stored": True, "replayed": replayed, "id": str(uuid4())}


def test_import_keeps_closed_history_source_identity_and_lost_response(tmp_path, monkeypatch):
    target = backend(tmp_path)
    kind, record = import_record(handoff())
    assert record["state"] == "CLOSED" and record["closedBy"] == "agent:review"
    assert record["responses"][0]["sourceId"] == "source-handoff-0:response:0"
    seen = []
    def lost(method, path, **kwargs):
        seen.append(kwargs)
        raise MeshUnavailable("lost reply")
    monkeypatch.setattr(target, "_request", lost)
    assert target.import_record(kind, record)["state"] == "queued"
    def replay(method, path, **kwargs):
        seen.append(kwargs)
        return import_reply(kwargs["body"], replayed=True)
    monkeypatch.setattr(target, "_request", replay)
    assert target.import_record(kind, record)["state"] == "replayed"
    assert seen[0]["idempotency_key"] == seen[1]["idempotency_key"]
    assert seen[0]["body"] == seen[1]["body"] and target.pending() == 0


@pytest.mark.parametrize("body", [{}, {"stored": False}, {"schema": "dk.mesh.import.receipt.v1", "stored": True}])
def test_unacknowledged_import_remains_pending(tmp_path, monkeypatch, body):
    target = backend(tmp_path)
    monkeypatch.setattr(target, "_request", lambda *args, **kwargs: body)
    assert target.import_record(*import_record(handoff()))["state"] == "queued"
    assert target.pending() == 1
    assert not target.sync().pushed and target.pending() == 1


def test_failed_or_foreign_queue_evidence_is_retained(tmp_path, monkeypatch):
    target = backend(tmp_path)
    target.queue_dir.mkdir(parents=True)
    malformed = target.queue_dir / "bad.json"
    malformed.write_text("{")
    foreign = target.queue_dir / "foreign.json"
    foreign.write_text(json.dumps({"binding": {"org_id": "other"}}))
    monkeypatch.setattr(target, "_request", lambda *args, **kwargs: pytest.fail("foreign network request"))
    report = target.sync()
    assert len(report.conflicts) == 2 and target.pending() == 2


class Source:
    def list_projects(self, tag): return [MeshProject(name="dkify", tag=tag, enrolled_at=AT)]
    def get_status(self, name, tag): return MeshStatus(project=name, tag=tag, stage="implement", updated_at=AT, updated_by="original")
    def list_handoffs(self, tag): return [handoff(i) for i in range(121)]
    def list_decisions(self, tag):
        return [MeshDecision(slug="source-slug", title="Decision", decided_on=date(2026, 8, 1), tag=tag,
                             status="superseded", superseded_by="next-source-slug", created_at=AT, created_by="original")]


def test_repeat_migration_preserves_history_checkpoint_and_exact_readback(tmp_path, monkeypatch):
    target = backend(tmp_path)
    stored = {}
    def import_server(method, path, **kwargs):
        if method == "GET":
            identifier = path.split("/")[-1]
            if identifier == "status":
                record = stored[("status", "dkify")]["record"]
            elif identifier == "dkify":
                record = stored[("project", "dkify")]["record"]
            elif identifier == "source-slug":
                record = stored[("decision", identifier)]["record"]
            else:
                record = next(item["record"] for item in stored.values() if item["receipt"]["id"] == identifier)
            return {"importedRecord": record}
        body = kwargs["body"]
        identity = (body["kind"], body["record"]["sourceId"])
        if identity in stored:
            assert stored[identity]["record"] == body["record"]
            return {**stored[identity]["receipt"], "replayed": True}
        reply = import_reply(body)
        stored[identity] = {"record": body["record"], "receipt": reply}
        return reply
    monkeypatch.setattr(target, "_request", import_server)
    first = migrate(Source(), target, tag="dk", project_root=tmp_path)
    assert first.complete and first.landed == 124
    second = migrate(Source(), target, tag="dk", project_root=tmp_path)
    assert second.complete and second.already_present == 124 and len(stored) == 124
    checkpoint = next((tmp_path / ".dk/mesh-migration").glob("*.json"))
    assert len(json.loads(checkpoint.read_text())["records"]) == 124
    assert stored[("status", "dkify")]["record"]["updatedAt"] == AT.isoformat()
    assert stored[("decision", "source-slug")]["record"]["supersededBy"] == "next-source-slug"
    assert target.pending() == 0


def test_migration_cannot_claim_cutover_when_queued_or_readback_differs(tmp_path, monkeypatch):
    target = backend(tmp_path)
    monkeypatch.setattr(target, "_request", lambda *args, **kwargs: (_ for _ in ()).throw(MeshUnavailable("offline")))
    report = migrate(Source(), target, tag="dk", project_root=tmp_path)
    assert not report.complete and report.queued == 124


def test_imported_handoff_keeps_routable_remote_id_and_original_source_identity():
    source = handoff()
    _, original = import_record(source)
    remote = MeshHandoff.from_dict({"id": "00000000-0000-4000-8000-000000000001",
                                   "sourceId": source.id, "fromProject": "dkify", "toProject": "carbon",
                                   "topic": "contract", "openedAt": source.opened_at.isoformat()})
    assert remote.id == "00000000-0000-4000-8000-000000000001"
    assert remote.source_id == source.id
    assert import_record(remote)[1]["sourceId"] == source.id
