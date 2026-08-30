import json

import yaml

from plane.sync.hydrate import hydrate_project, resolve_binding


def _write_repo(root):
    repo = root / "dk-data"
    spec = repo / ".dk" / "specs" / "001-demo"
    spec.mkdir(parents=True)
    (repo / "README.md").write_text(
        "# dk-data\n\nA local data platform for tests.\n\n## Status\n\nLive.\n",
        encoding="utf-8",
    )
    (repo / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (repo / ".dk" / "config.yaml").write_text("name: dk-data\n", encoding="utf-8")
    (spec / "spec.md").write_text("# Demo Feature\n", encoding="utf-8")
    (spec / "tasks.md").write_text(
        "- [ ] T001 - Build thing\n"
        "- [x] T002 - Done thing\n",
        encoding="utf-8",
    )
    (spec / "stage-status.md").write_text(
        "# Feature 001-demo - Stage Status\n\n"
        "**Pipeline state**: in-progress\n"
        "**Current stage pointer**: Stage 1 (active)\n\n"
        "## Dashboard\n\n"
        "Stage 1 pending\n\n"
        "## Next action\n\n"
        "Open the first PR.\n",
        encoding="utf-8",
    )
    return repo


def _write_binding(path, repo):
    path.write_text(
        yaml.safe_dump({
            "schema_version": 1,
            "entities": [{
                "name": "data-kinetic",
                "workspace_slug": "dkc",
                "api_key_env": "PLANE_API_KEY",
                "domains": {
                    "product": {
                        "project": "DK Data Next Gen",
                        "project_id": "p1",
                        "repo_path": str(repo),
                        "github": "data-kinetic-research/dk-data",
                    },
                },
            }],
        }, sort_keys=False),
        encoding="utf-8",
    )


def test_hydrate_generates_bundle(tmp_path):
    repo = _write_repo(tmp_path)
    binding_path = tmp_path / "bindings.yaml"
    _write_binding(binding_path, repo)
    binding = resolve_binding(binding_path, "data-kinetic", "product")

    out = tmp_path / "out"
    result = hydrate_project(binding, output_dir=out)

    assert result["feature_count"] == 1
    assert result["active_feature_count"] == 1
    assert (out / "overview.md").is_file()
    assert (out / "brief-page.html").is_file()
    assert (out / "manifest.yaml").is_file()
    assert (out / "status.json").is_file()
    assert (out / "apply-report.json").is_file()

    status = json.loads((out / "status.json").read_text(encoding="utf-8"))
    assert status["features"][0]["slug"] == "001-demo"
    assert status["features"][0]["pipeline_state"] == "in-progress"
    assert status["features"][0]["completion_state"] == "in-progress"
    assert status["features"][0]["is_active"] is True
    assert status["features"][0]["done_task_count"] == 1

    manifest = yaml.safe_load((out / "manifest.yaml").read_text(encoding="utf-8"))
    client = manifest["clients"][0]
    assert client["slug"] == "data-kinetic-product"
    assert client["project"] == "DK Data Next Gen"
    assert client["hydrate"]["github"] == "data-kinetic-research/dk-data"


def test_resolve_binding_fails_closed_for_missing_domain(tmp_path):
    repo = _write_repo(tmp_path)
    binding_path = tmp_path / "bindings.yaml"
    _write_binding(binding_path, repo)

    try:
        resolve_binding(binding_path, "data-kinetic", "missing")
    except Exception as exc:  # noqa: BLE001
        assert "domain not found" in str(exc)
    else:
        raise AssertionError("expected missing domain to fail")
