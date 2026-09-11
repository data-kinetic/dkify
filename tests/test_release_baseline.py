"""Only a fully evidenced shared baseline is an accepted installation target. [TESTE]"""
import copy
import json

import pytest
from typer.testing import CliRunner

from dkify import release_baseline as baseline, fleet
from dkify.cli import app


def manifest():
    return {"schema": baseline.SCHEMA, "id": "unified-1", "status": "certified",
            "sources": {name: {"repository": "data-kinetic/" + name, "sha": "a" * 40, "version": "2.0.1"} for name in ("carbon", "dkify")},
            "images": {name: {"digest": "sha256:" + "b" * 64} for name in ("api", "runner")},
            "contracts": {name: {"version": version, "sha256": "sha256:" + "c" * 64} for name, version in (("run_sync", "dk.run.sync.v1"), ("task_sequence", "dk.task-sequence.v1"))},
            "compatibility": {"carbon_api": "unified-1", "dkify_contracts": ["dk.run.sync.v1", "dk.task-sequence.v1"], "legacy_activity_alias": True, "remove_alias_after_baseline": None},
            "acceptance": [{"id": scenario, "status": "passed", "evidence": ["retained/test-report.json"]} for scenario in sorted(baseline.REQUIRED_ACCEPTANCE)]}


def installed(**overrides):
    return {"sha": "a" * 40, "version": "2.0.1", "provenance": "packaged-build", "dirty": False, **overrides}


@pytest.mark.parametrize("mutate", [lambda p: p.update(status="candidate"), lambda p: p["sources"]["carbon"].update(sha=None),
    lambda p: p["images"]["runner"].update(digest=None), lambda p: p["acceptance"].pop(),
    lambda p: p["acceptance"][0].update(status="blocked"), lambda p: p["acceptance"][0].update(evidence=[]),
    lambda p: p.update(images=[]), lambda p: p["compatibility"].update(dkify_contracts=[{}])])
def test_candidate_missing_source_image_or_evidence_cannot_be_certified(mutate):
    data = manifest()
    mutate(data)
    with pytest.raises(baseline.BaselineError): baseline.validate(data)


def test_matching_version_alone_never_claims_matching_baseline():
    data = manifest()
    assert baseline.compare(data, installed())["status"] == "matched"
    assert baseline.compare(data, installed(sha="d" * 40))["status"] == "mismatch"
    assert baseline.compare(data, installed(sha=None))["status"] == "mismatch"
    assert baseline.compare(data, installed(dirty=True))["status"] == "mismatch"
    assert baseline.compare(data, installed(version="2.0.2"))["status"] == "mismatch"


def test_local_baseline_cli_needs_no_network_and_reports_exact_comparison(tmp_path, monkeypatch):
    path = tmp_path / "accepted.json"
    path.write_text(json.dumps(manifest()))
    monkeypatch.setattr(baseline, "installed_identity", installed)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("local manifest contacted network"))
    result = CliRunner().invoke(app, ["fleet", "baseline", "--manifest", str(path), "--offline"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "matched"
    data = manifest()
    data["status"] = "candidate"
    path.write_text(json.dumps(data))
    result = CliRunner().invoke(app, ["fleet", "baseline", "--manifest", str(path)])
    assert result.exit_code == 1 and json.loads(result.output)["accepted"] is False


def test_configured_url_is_not_fetched_in_offline_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_RELEASE_BASELINE", "https://releases.test/accepted.json")
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("offline lookup opened network"))
    assert baseline.check(tmp_path, offline=True)["status"] == "unconfirmed"


def test_installed_build_marker_must_match_runtime_version(tmp_path, monkeypatch):
    package = tmp_path / "site-packages/dkify"
    package.mkdir(parents=True)
    monkeypatch.setattr(baseline.dkify, "__file__", str(package / "__init__.py"))
    assert baseline.installed_identity()["sha"] is None
    (package / "_build.json").write_text(json.dumps({"sha": "a" * 40, "version": baseline.dkify.__version__}))
    assert baseline.installed_identity()["sha"] == "a" * 40
    (package / "_build.json").write_text(json.dumps({"sha": "a" * 40, "version": "wrong"}))
    assert baseline.installed_identity()["provenance"] == "invalid-build-marker"


def test_main_branch_diagnostic_does_not_certify_a_release():
    state = fleet.FleetState(dkify_checkout_behind=0, dkify_install_drift=0,
                            baseline_check={"status": "unconfirmed", "accepted": False, "reason": "No accepted manifest"})
    assert list(fleet.detect_dkify_currency(state)) == []
    assert len(list(fleet.detect_release_baseline(state))) == 1
    state.baseline_check = {"status": "matched", "accepted": True}
    assert list(fleet.detect_release_baseline(state)) == []
