"""generate.generate_manifest — repo → populate manifest scaffolding. No network."""

import pytest

from plane.sync import generate


def _write(p, text=""):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _valid_refs(project):
    cyc = {c["key"] for c in project.get("cycles", [])}
    mod = {m["key"] for m in project.get("modules", [])}
    for w in project["work_items"]:
        assert not w.get("cycle") or w["cycle"] in cyc
        assert not w.get("module") or w["module"] in mod


def test_harness_outputs_strategy(tmp_path):
    _write(tmp_path / ".dk" / "config.yaml", "name: demo\n")
    _write(tmp_path / ".dk-cf" / "config.yaml", "name: demo-cf\n")
    _write(tmp_path / ".dk-gtm" / "config.yaml", "name: demo-gtm\n")
    _write(tmp_path / "outputs" / "reconciliation" / "README.md", "# Bank Reconciliation\n")
    _write(tmp_path / "outputs" / "gtm" / "latest.md", "# Growth Model\n")

    res = generate.generate_manifest(str(tmp_path), profile="plane-moon-knight",
                                     workspace="tumeke")
    assert res["strategy"] == "harness+outputs"
    proj = res["manifest"]["projects"][0]
    mod_keys = {m["key"] for m in proj["modules"]}
    assert {"base", "cf", "gtm"} <= mod_keys              # one module per harness
    by_key = {w["key"]: w for w in proj["work_items"]}
    assert by_key["reconciliation"]["name"] == "Bank Reconciliation"   # from README heading
    assert by_key["gtm"]["module"] == "gtm"               # keyword-guessed module
    assert by_key["gtm"]["state"] == "In Progress"        # latest.md present
    assert by_key["reconciliation"]["state"] == "Backlog"
    assert res["manifest"]["profile"] == "plane-moon-knight"
    _valid_refs(proj)


def test_specs_strategy_via_features(tmp_path, monkeypatch):
    _write(tmp_path / ".dk" / "config.yaml", "name: myproj\n")
    monkeypatch.setattr(generate, "_safe_features", lambda repo: [
        {"slug": "feat-login", "title": "Login Flow", "completion_state": "in-progress"},
        {"slug": "feat-billing", "title": "Billing", "completion_state": "done"},
    ])
    res = generate.generate_manifest(str(tmp_path))
    assert res["strategy"] == "specs"
    proj = res["manifest"]["projects"][0]
    assert proj["name"] == "Myproj" and proj["identifier"] == "MYPROJ"
    wis = {w["key"]: w for w in proj["work_items"]}
    assert wis["feat-login"]["state"] == "In Progress"
    assert wis["feat-billing"]["state"] == "Verifying"      # never Done (FR-013)
    assert proj["labels"] == ["dk:managed", "dk:verifying"]  # the fallback, seeded
    assert res["manifest"]["workspace"] == "REPLACE_ME"   # no workspace passed
    _valid_refs(proj)


def test_generic_strategy_from_docs(tmp_path):
    _write(tmp_path / "docs" / "intro.md", "# Introduction\n")
    _write(tmp_path / "docs" / "api.md", "# API Reference\n")
    res = generate.generate_manifest(str(tmp_path))
    assert res["strategy"] == "generic"
    proj = res["manifest"]["projects"][0]
    names = {w["name"] for w in proj["work_items"]}
    assert {"Introduction", "API Reference"} <= names
    _valid_refs(proj)


def test_empty_repo_emits_setup_item(tmp_path):
    res = generate.generate_manifest(str(tmp_path))
    proj = res["manifest"]["projects"][0]
    assert len(proj["work_items"]) == 1
    assert proj["work_items"][0]["key"] == "setup"
    _valid_refs(proj)


def test_missing_repo_raises(tmp_path):
    import pytest
    from plane.errors import ConfigError
    with pytest.raises(ConfigError):
        generate.generate_manifest(str(tmp_path / "nope"))


# -- Verifying, never Done (030 T005, R4, FR-013) -----------------------------------

@pytest.mark.parametrize("completion", ["done", "complete", "tasks-complete"])
def test_finished_features_map_to_verifying(tmp_path, monkeypatch, completion):
    monkeypatch.setattr(generate, "_safe_features", lambda repo: [
        {"slug": "f", "title": "F", "completion_state": completion}])
    proj = generate.generate_manifest(str(tmp_path))["manifest"]["projects"][0]
    assert proj["work_items"][0]["state"] == "Verifying"
    assert "Done" not in {w["state"] for w in proj["work_items"]}


def test_no_verifying_label_without_a_verifying_item(tmp_path, monkeypatch):
    monkeypatch.setattr(generate, "_safe_features", lambda repo: [
        {"slug": "f", "title": "F", "completion_state": "in-progress"}])
    proj = generate.generate_manifest(str(tmp_path))["manifest"]["projects"][0]
    assert proj["labels"] == ["dk:managed"]
