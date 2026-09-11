"""Reviewed archives, immutable retries and verified repair readback. [NOLOG]"""
import json
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from dkify import auth
from dkify.mesh import reconciliation as repair
from dkify.mesh.backends.base import MeshUnavailable
from dkify.mesh.cli import mesh_app
from dkify.run_sync import content_hash
from dkify.store.db import open_store

ID = str(uuid4())


def decision():
    return {"tag": "dk", "slug": "historical-slug", "title": "Recovered title", "body": "Archived decision",
            "projects": ["dkify", "carbon"], "status": "ACCEPTED", "decidedOn": "2026-08-01",
            "createdBy": "original:author", "createdAt": "2026-08-01T10:00:00.000Z"}


class Server:
    kind = "http"
    writable = True
    binding = {"profile": "one", "org_id": "org_one", "api_base": "https://carbon.test"}
    def __init__(self):
        self.current = {**decision(), "title": ""}
        self.calls, self.receipts = [], {}
        self.lose_post = False
        self.lose_readback = False
    def _request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET":
            if self.lose_readback and self.receipts:
                raise MeshUnavailable("readback offline")
            return {"schema": "dk.decision-reconciliation.v1", "decision": self.current,
                    "content_hash": content_hash(self.current)}
        if body["mutation_id"] in self.receipts:
            return {**self.receipts[body["mutation_id"]], "replayed": True}
        assert body["expected_hash"] == content_hash(self.current)
        self.current = body["archive"]["record"]
        receipt = {"schema": "dk.decision-reconciliation.receipt.v1", "mutation_id": body["mutation_id"],
                   "decision_id": ID, "stored": True, "replayed": False,
                   "content_hash": content_hash({"decision_id": ID, **body}), "record_hash": content_hash(self.current)}
        self.receipts[body["mutation_id"]] = receipt
        if self.lose_post:
            raise MeshUnavailable("lost response after commit")
        return receipt


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "credentials.json"))
    auth.save(auth.Credential(org_id="org_one", api_base="https://carbon.test", token="test"), "one")
    archive = tmp_path / "archive.json"
    archive.write_bytes(json.dumps(decision(), indent=2).replace("\n", "\r\n").encode())
    return Server(), archive


def preview(root, server, archive):
    return repair.prepare(root, server, ID, archive_file=archive, source="mesh-archive@original:decisions/source.md")


def test_preview_preserves_archive_bytes_and_never_writes_remote_then_apply_reads_back(tmp_path, context):
    server, archive = context
    result = preview(tmp_path, server, archive)
    assert result["before"]["title"] == "" and result["after"]["title"] == "Recovered title"
    assert result["remote_changed"] is False and all(call[0] == "GET" for call in server.calls)
    with open_store(tmp_path) as con:
        raw = con.execute("SELECT archive_bytes FROM mesh_decision_repairs").fetchone()[0]
    assert raw.encode() == archive.read_bytes()
    report = repair.apply(tmp_path, server, result["mutation_id"])
    assert report["readback_matches"] and report["state"] == "verified"
    assert server.current["createdBy"] == "original:author" and server.current["slug"] == "historical-slug"


def test_lost_acknowledgement_reuses_reviewed_mutation_and_base(tmp_path, context):
    server, archive = context
    prepared = preview(tmp_path, server, archive)
    server.lose_post = True
    with pytest.raises(MeshUnavailable):
        repair.apply(tmp_path, server, prepared["mutation_id"])
    original = [call[2] for call in server.calls if call[0] == "POST"][0]
    report = repair.apply(tmp_path, server, prepared["mutation_id"])
    assert report["replayed"] and report["readback_matches"]
    assert [call[2] for call in server.calls if call[0] == "POST"] == [original, original]


def test_lost_readback_is_stored_but_not_verified(tmp_path, context):
    server, archive = context
    prepared = preview(tmp_path, server, archive)
    server.lose_readback = True
    result = repair.apply(tmp_path, server, prepared["mutation_id"])
    assert result["state"] == "stored_unverified" and not result["readback_matches"]
    server.lose_readback = False
    assert repair.apply(tmp_path, server, prepared["mutation_id"])["readback_matches"]


def test_wrong_binding_or_rewritten_archive_never_sends_repair(tmp_path, context):
    server, archive = context
    prepared = preview(tmp_path, server, archive)
    server.binding = {**server.binding, "org_id": "org_other"}
    with pytest.raises(repair.ReconciliationError, match="another profile"):
        repair.apply(tmp_path, server, prepared["mutation_id"])
    server.binding = {**server.binding, "org_id": "org_one"}
    with open_store(tmp_path) as con:
        con.execute("UPDATE mesh_decision_repairs SET archive_bytes='{}'")
    with pytest.raises(repair.ReconciliationError):
        repair.apply(tmp_path, server, prepared["mutation_id"])
    assert all(call[0] == "GET" for call in server.calls)


def test_blank_archive_or_changed_identity_is_refused(tmp_path, context):
    server, archive = context
    for change in ({"title": "  "}, {"slug": "renamed-identity"}, {"createdAt": "2026-08-01"}):
        archive.write_text(json.dumps({**decision(), **change}))
        with pytest.raises(repair.ReconciliationError):
            preview(tmp_path, server, archive)
    assert all(call[0] == "GET" for call in server.calls)


def test_cli_requires_preview_and_explicit_mutation_apply(tmp_path, context, monkeypatch):
    server, archive = context
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dkify.mesh.cli._backend", lambda *a, **kw: server)
    result = CliRunner().invoke(mesh_app, ["decision-repair-preview", ID, "--archive", str(archive), "--source", "archive@1"])
    assert result.exit_code == 0, result.output
    prepared = json.loads(result.output)
    assert all(call[0] == "GET" for call in server.calls)
    result = CliRunner().invoke(mesh_app, ["decision-repair", prepared["mutation_id"]])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["readback_matches"]
