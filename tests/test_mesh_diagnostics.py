"""Every mesh diagnostic reflects observed status, filters and actual response content. [NOLOG]"""
from io import BytesIO
from rich.text import Text
import json
from urllib.error import HTTPError, URLError

import pytest
from typer.testing import CliRunner

from dkify import fleet
from dkify.mesh.backends.base import MeshForbidden, MeshUnavailable, MeshConflict
from dkify.mesh.backends.http import HttpBackend
from dkify.mesh.cli import mesh_app
from dkify.mesh.records import MeshDecision, MeshDigest


def backend(tmp_path):
    return HttpBackend(api_base="https://api.example.test", org_id="org_one", org_slug="acme", token="secret",
                       cache_dir=tmp_path / "cache", queue_dir=tmp_path / "queue")


@pytest.mark.parametrize("status,kind,error", [(401, "authentication", MeshForbidden),
    (403, "authorization", MeshForbidden), (500, "server_error", MeshUnavailable), (412, "conflict", MeshConflict)])
def test_http_error_keeps_status_classification_request_id_and_excludes_body(tmp_path, monkeypatch, status, kind, error):
    def refused(*a, **kw):
        raise HTTPError("https://carbon.test", status, "failed", {"X-Request-ID": "req-123"}, BytesIO(b'{"message":"sensitive-body"}'))
    monkeypatch.setattr("urllib.request.urlopen", refused)
    with pytest.raises(error) as caught:
        backend(tmp_path)._request("GET", "digest")
    assert caught.value.kind == kind and caught.value.status == status and caught.value.request_id == "req-123"
    assert "req-123" in str(caught.value) and "sensitive-body" not in str(caught.value)


def test_500_cache_fallback_is_not_reported_as_network_failure(tmp_path, monkeypatch):
    target = backend(tmp_path)
    monkeypatch.setattr(target, "_request", lambda *a, **kw: {"tag": "dk", "projects": 2, "openHandoffs": 121})
    assert target.digest("dk").open_handoffs == 121
    def failed(*a, **kw):
        raise MeshUnavailable("HTTP 500", kind="server_error", status=500, request_id="request-500")
    monkeypatch.setattr(target, "_request", failed)
    digest = target.digest("dk")
    assert digest.source == "cache" and "HTTP 500" in digest.stale_read and "request-500" in digest.stale_read
    assert "unreachable" not in digest.stale_read


def test_filter_mismatch_does_not_enter_cache(tmp_path, monkeypatch):
    target = backend(tmp_path)
    row = {"id": "one", "fromProject": "a", "toProject": "b", "state": "CLOSED", "tag": "dk"}
    monkeypatch.setattr(target, "_list", lambda *a: [row])
    with pytest.raises(MeshUnavailable, match="does not honor"):
        target.list_handoffs("dk", state="open")
    assert not list(target.cache_dir.glob("*"))
    assert target.list_handoffs("dk", state="CLOSED")[0].state == "closed"
    with pytest.raises(ValueError):
        target.list_handoffs("dk", state="invalid")


def test_blank_decision_refused_before_request_and_recent_decisions_displayed(tmp_path, monkeypatch):
    target = backend(tmp_path)
    monkeypatch.setattr(target, "_request", lambda *a, **kw: pytest.fail("blank decision sent"))
    from datetime import date
    with pytest.raises(ValueError, match="must not be blank"):
        target.create_decision(MeshDecision(slug="existing", title="  ", decided_on=date.today()))
    monkeypatch.setattr(target, "digest", lambda *a, **kw: MeshDigest(tag="dk", recent_decisions=(("immutable-slug", "Title [literal]"),)))
    monkeypatch.setattr(target, "health", lambda: "ok")
    monkeypatch.setattr("dkify.mesh.cli._backend", lambda *a, **kw: target)
    monkeypatch.setattr("dkify.mesh.cli._mesh_settings", lambda root: {})
    monkeypatch.setattr("dkify.mesh.cli._tag", lambda *a: "dk")
    monkeypatch.setattr("dkify.mesh.cli._project", lambda *a: "dkify")
    for args in (["status", "--brief"], ["check"]):
        output = CliRunner().invoke(mesh_app, args)
        assert output.exit_code == 0, output.output
        assert "immutable-slug: Title [literal]" in output.output


def test_fleet_probe_includes_digest_and_checks_json_body(monkeypatch):
    seen = []
    class Reply:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size): return b'[]'
    def request(req, **kwargs):
        seen.append(req.full_url)
        return Reply()
    monkeypatch.setattr("urllib.request.urlopen", request)
    report = fleet.probe_hosted_mesh("https://carbon.test", "org_one", "token")
    assert any("digest?tag=dk" in url for url in seen)
    assert report["projects?tag=dk"] == 200
    assert report["digest?tag=dk"] == "invalid response (HTTP 200)"
    finding = list(fleet.detect_hosted_mesh(fleet.FleetState(hosted_probe=report)))
    assert len(finding) == 1 and finding[0].slug == "hosted-mesh-digest"


def test_new_hosted_init_requires_explicit_tag_before_config_or_network(tmp_path, monkeypatch):
    import yaml
    monkeypatch.chdir(tmp_path)
    directory = tmp_path / ".dk"
    directory.mkdir()
    config = directory / "config.yaml"
    config.write_text("project: test\nmesh:\n  mode: 'off'\n")
    class Target:
        kind = "http"
        def ensure(self, tag): assert tag == "dk"
        def health(self): return "ok"
    calls = []
    monkeypatch.setattr("dkify.mesh.cli._backend", lambda *a, **kw: calls.append(True) or Target())
    monkeypatch.setattr("dkify.mesh.cli._org_slug", lambda *a, **kw: calls.append(True) or ("acme", "org_1"))
    output = CliRunner().invoke(mesh_app, ["init", "--mode", "on-http"])
    assert output.exit_code != 0 and "Pass --tag" in Text.from_ansi(output.output).plain and not calls
    assert yaml.safe_load(config.read_text())["mesh"]["mode"] == "off"
    output = CliRunner().invoke(mesh_app, ["init", "--mode", "on-http", "--tag", "dk"])
    assert output.exit_code == 0, output.output
    assert yaml.safe_load(config.read_text())["mesh"]["tag"] == "dk"
    assert yaml.safe_load(config.read_text())["mesh"]["org_slug"] == "acme"
    assert CliRunner().invoke(mesh_app, ["init", "--mode", "on-http"]).exit_code == 0
