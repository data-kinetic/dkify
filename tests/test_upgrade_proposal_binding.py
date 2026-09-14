"""Release-bound proposals must describe the renderer actually in use. [NOLOG]"""
import json

from typer.testing import CliRunner

from dkify import release_baseline, upgrades_cli
from dkify.cli import app
from tests.test_release_baseline import installed, manifest


def arrange(monkeypatch):
    monkeypatch.delenv("DK_TEMPLATES_DIR", raising=False)
    monkeypatch.setattr(release_baseline, "installed_identity", installed)
    monkeypatch.setattr(release_baseline, "load", lambda _: manifest())


def test_bound_mismatch_refuses_all_scans(tmp_path, monkeypatch):
    arrange(monkeypatch)
    monkeypatch.setattr(release_baseline, "installed_identity", lambda: {**installed(), "sha": "b" * 40})
    monkeypatch.setattr(upgrades_cli, "_scan_one", lambda *a, **k: (_ for _ in ()).throw(AssertionError("scan ran")))
    result = CliRunner().invoke(app, ["upgrades", "scan", str(tmp_path), "--manifest", "accepted.json", "--json"])
    assert result.exit_code == 2
    data = json.loads(result.output)
    assert data["source"]["status"] == "mismatch"
    assert data["source"]["baseline_id"] == manifest()["id"]
    assert data["repositories"] == []


def test_bound_renderer_and_baseline_identity_are_reported(tmp_path, monkeypatch):
    arrange(monkeypatch)
    monkeypatch.setattr(upgrades_cli, "_scan_one", lambda *a, **k: {"pending": False})
    result = CliRunner().invoke(app, ["upgrades", "scan", str(tmp_path), "--manifest", "accepted.json", "--json"])
    assert result.exit_code == 0
    source = json.loads(result.output)["source"]
    assert source["accepted"] is True
    assert source["installed"]["sha"] == manifest()["sources"]["dkify"]["sha"]


def test_template_override_cannot_claim_release_provenance(monkeypatch, tmp_path):
    arrange(monkeypatch)
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(tmp_path))
    assert upgrades_cli.proposal_source("accepted.json")["status"] == "mismatch"


def test_unbound_preview_is_labelled_unaccepted(tmp_path, monkeypatch):
    arrange(monkeypatch)
    monkeypatch.setattr(upgrades_cli, "_scan_one", lambda *a, **k: {"pending": False})
    result = CliRunner().invoke(app, ["upgrades", "scan", str(tmp_path), "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["source"]["status"] == "unaccepted-current-installation"


def test_candidate_manifest_does_not_generate_proposals(tmp_path, monkeypatch):
    arrange(monkeypatch)
    def fail(_):
        raise release_baseline.BaselineError("candidate")
    monkeypatch.setattr(release_baseline, "load", fail)
    monkeypatch.setattr(upgrades_cli, "_scan_one", lambda *a, **k: (_ for _ in ()).throw(AssertionError("scan ran")))
    result = CliRunner().invoke(app, ["upgrades", "scan", str(tmp_path), "--manifest", "candidate.json", "--json"])
    assert result.exit_code == 2
    assert json.loads(result.output)["source"]["status"] == "unconfirmed"
