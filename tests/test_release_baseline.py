"""Only a fully evidenced shared baseline is an accepted installation target. [TESTE]"""
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import release_baseline as baseline, fleet
from dkify.cli import app
from dkify.run_sync import content_hash


def manifest():
    return {"schema": baseline.SCHEMA, "id": "unified-1", "status": "certified",
            "sources": {name: {"repository": "data-kinetic/" + name, "sha": "a" * 40, "version": "2.0.1"} for name in ("carbon", "dkify")},
            "images": {name: {"digest": "sha256:" + "b" * 64} for name in ("api", "runner")},
            "contracts": {name: {"version": version, "sha256": "sha256:" + "c" * 64} for name, version in baseline.REQUIRED_CONTRACTS.items()},
            "compatibility": {"carbon_api": "unified-1", "dkify_contracts": list(baseline.REQUIRED_CONTRACTS.values()), "legacy_activity_alias": True, "remove_alias_after_baseline": None},
            "acceptance": [{"id": scenario, "status": "passed", "evidence": ["retained/test-report.json"]} for scenario in sorted(baseline.REQUIRED_ACCEPTANCE)]}


def installed(**overrides):
    return {"sha": "a" * 40, "version": "2.0.1", "provenance": "packaged-build", "dirty": False, **overrides}


def v230_manifest():
    data = manifest()
    data["sources"]["dkify"] = {
        "repository": baseline.V230_RELEASE["repository"],
        "sha": baseline.V230_RELEASE["source_sha"],
        "version": baseline.V230_RELEASE["version"],
    }
    data["artifacts"] = {"dkify_wheel": {
        "url": baseline.V230_RELEASE["wheel_url"],
        "sha256": baseline.V230_RELEASE["wheel_sha256"],
    }}
    return data


def test_v230_baseline_is_bound_to_published_source_name_and_digest():
    data = v230_manifest()
    assert baseline.validate_v230_asset(data) is data["artifacts"]["dkify_wheel"]
    assert baseline.validate(data) is data


@pytest.mark.parametrize("mutate", [
    lambda data: data["sources"]["dkify"].update(sha="d" * 40),
    lambda data: data["sources"]["dkify"].update(repository="https://github.com/example/dkify"),
    lambda data: data["artifacts"]["dkify_wheel"].update(
        url="https://github.com/data-kinetic/dkify/releases/download/v2.3.0/replacement.whl"),
    lambda data: data["artifacts"]["dkify_wheel"].update(
        url="https://github.com/data-kinetic/dkify/releases/download/v2.3.1/dkify-2.3.0-py3-none-any.whl"),
    lambda data: data["artifacts"]["dkify_wheel"].update(sha256="sha256:" + "d" * 64),
])
def test_v230_rejects_replaced_or_mismatched_release_identity(mutate):
    data = v230_manifest()
    mutate(data)
    with pytest.raises(baseline.BaselineError, match="immutable published release"):
        baseline.validate(data)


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


@pytest.mark.parametrize("name,version", list(baseline.REQUIRED_CONTRACTS.items()))
def test_every_pinned_contract_matches_its_canonical_schema_version(name, version):
    schema = json.loads((Path(__file__).resolve().parents[1] / "schemas" / f"{version}.json").read_text())
    assert schema["properties"]["schema"]["const"] == version
    data = manifest()
    data["contracts"][name]["sha256"] = content_hash(schema)
    assert baseline.validate(data) is data
    reordered = dict(reversed(list(schema.items())))
    assert content_hash(reordered) == content_hash(json.loads(json.dumps(schema, indent=4)))


@pytest.mark.parametrize("name", list(baseline.REQUIRED_CONTRACTS))
@pytest.mark.parametrize("digest", [None, "sha256:" + "0" * 64, "sha256:invalid", "a" * 64])
def test_certification_rejects_missing_zero_or_malformed_schema_digests(name, digest):
    data = manifest()
    data["contracts"][name]["sha256"] = digest
    with pytest.raises(baseline.BaselineError):
        baseline.validate(data)


@pytest.mark.parametrize("name", list(baseline.REQUIRED_CONTRACTS))
def test_certification_requires_each_contract_and_its_exact_version(name):
    missing = manifest()
    missing["contracts"].pop(name)
    with pytest.raises(baseline.BaselineError):
        baseline.validate(missing)
    unsupported = manifest()
    unsupported["contracts"][name]["version"] = "dk.unsupported.v9"
    with pytest.raises(baseline.BaselineError):
        baseline.validate(unsupported)
    incompatible = manifest()
    incompatible["compatibility"]["dkify_contracts"].remove(baseline.REQUIRED_CONTRACTS[name])
    with pytest.raises(baseline.BaselineError):
        baseline.validate(incompatible)
