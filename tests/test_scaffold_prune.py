"""Retired scaffold outputs and optional feature helpers. [NOLOG]"""

import hashlib
import json
import subprocess

import pytest
from typer.testing import CliRunner

from dkify.agents.claude import _build_claude_settings
from dkify.cli import app
from dkify.scaffold import manifest as mf


runner = CliRunner()
PRUNED = (
    ".dk/github-ci.yml", ".dk/dk-blk.png", ".claude/dk-blk.png",
    ".dk/debug-e2e-config.template.json", ".dk/debug-sweep-config.template.json",
    ".dk/scripts/typesafe/README.md", ".dk/scripts/typesafe/test_jev_gate.py",
    ".dk/scripts/typesafe/cases/01-good-counter.json", ".dk/memory/mesh.md",
    ".dk/memory/plane.md", ".dk/scripts/bash/mesh-git-sync.sh",
    ".dk/scripts/bash/mesh-status-brief.sh", ".dk/scripts/bash/plane-bootstrap.sh",
)


def _state(root):
    tree = mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))
    index = subprocess.run(["git", "ls-files", "-s"], cwd=root, check=True,
                           capture_output=True).stdout
    return tree, hashlib.sha256(index).hexdigest()


def test_fresh_off_prunes_and_on_installs_feature_helpers(scaffold_factory):
    off = scaffold_factory(agents=("claude", "codex", "goose"), distributor="off")
    for rel in PRUNED:
        assert not (off / rel).exists(), rel
    assert (off / ".dk/scripts/typesafe/jev_gate.py").is_file()
    assert not any(
        hook.get("command") == "bash .dk/scripts/bash/mesh-status-brief.sh"
        for group in _build_claude_settings(off).get("hooks", {}).get("SessionStart", [])
        for hook in group.get("hooks", [])
    )
    recipe = (off / ".goose/recipes/dk-status.yaml")
    if recipe.exists():
        assert "if [ -f .dk/scripts/bash/mesh-status-brief.sh ]" in recipe.read_text()

    on = scaffold_factory(agents=("claude", "codex", "goose"), distributor="on",
                          extra=("--mesh-mode", "on-local", "--plane", "--plane-agent", "claude"))
    for rel in (".dk/memory/mesh.md", ".dk/memory/plane.md",
                ".dk/scripts/bash/mesh-status-brief.sh", ".dk/scripts/bash/plane-bootstrap.sh",
                ".dk/templates/plane-lifecycle-template.yaml",
                ".dk/integrations/plane/example-populate.yaml"):
        assert (on / rel).is_file(), rel
    from dkify.config import read_config, write_config
    config = read_config(on)
    config["mesh"]["session_start_hook"] = True
    write_config(on, config)
    assert any(
        hook.get("command") == "bash .dk/scripts/bash/mesh-status-brief.sh"
        for group in _build_claude_settings(on).get("hooks", {}).get("SessionStart", [])
        for hook in group.get("hooks", [])
    )


@pytest.mark.parametrize("state", ("intact", "missing", "corrupt"))
def test_released_pristine_retirement_check_apply_check(rc1_project, state):
    manifest = rc1_project / ".dk/manifest.json"
    if state == "missing":
        manifest.unlink()
    elif state == "corrupt":
        manifest.write_text("{broken")
    before = _state(rc1_project)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    for rel in (".dk/dk-blk.png", ".claude/dk-blk.png", ".dk/github-ci.yml"):
        assert rel in check.output, rel
    assert _state(rc1_project) == before
    apply = runner.invoke(app, ["upgrade"])
    assert apply.exit_code == 0, apply.output
    for rel in (".dk/dk-blk.png", ".claude/dk-blk.png", ".dk/github-ci.yml"):
        assert not (rc1_project / rel).exists(), rel
    clean = runner.invoke(app, ["upgrade", "--check"])
    if state == "intact":
        assert clean.exit_code == 0, clean.output
    else:
        # Other locally present command bodies cannot be adopted from an absent
        # manifest; they are outside the exact retirement provenance table.
        assert not any(rel in clean.output for rel in (
            ".dk/dk-blk.png", ".claude/dk-blk.png", ".dk/github-ci.yml",
        ))


def test_edited_untracked_and_symlink_are_preserved(rc1_project, tmp_path):
    ci = rc1_project / ".dk/github-ci.yml"
    ci.write_text("# project-owned\n")
    logo = rc1_project / ".claude/dk-blk.png"
    logo.unlink()
    outside = tmp_path.parent / "outside-prune-logo.png"
    outside.write_bytes(b"outside")
    logo.symlink_to(outside)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert ci.read_text() == "# project-owned\n"
    assert logo.is_symlink() and outside.read_bytes() == b"outside"


def test_edited_retired_generated_file_survives_force(rc1_project):
    edited = rc1_project / ".dk/scripts/typesafe/README.md"
    edited.write_text(edited.read_text() + "\nProject note.\n")
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert "README.md" in check.output
    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert "Project note." in edited.read_text()
    assert ".dk/scripts/typesafe/README.md" not in mf.load(rc1_project).entries


def test_debug_config_seed_is_on_demand_and_preserves_user_values(scaffold_factory):
    root = scaffold_factory()
    path = root / ".dk/debug-e2e-config.json"
    sweep = root / ".dk/debug-sweep-config.json"
    sweep.unlink()
    assert not path.exists()
    first = runner.invoke(app, ["check", "--debug-config"])
    assert "Seeded .dk/debug-e2e-config.json" in first.output
    assert "Seeded .dk/debug-sweep-config.json" in first.output
    assert json.loads(path.read_text())
    assert json.loads(sweep.read_text())
    path.write_text('{"mine": true}\n')
    runner.invoke(app, ["check", "--debug-config"])
    assert path.read_text() == '{"mine": true}\n'
    assert sweep.is_file()


def test_mesh_off_preserves_hookless_claude_settings(scaffold_factory):
    root = scaffold_factory(agents=("claude",), distributor="off")
    settings = root / ".claude/settings.json"
    settings.write_text('{"custom": true}\n')
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    restored = json.loads(settings.read_text())
    assert restored["custom"] is True
    assert all(
        hook.get("command") != "bash .dk/scripts/bash/mesh-status-brief.sh"
        for group in restored.get("hooks", {}).get("SessionStart", [])
        for hook in group.get("hooks", [])
    )


def test_mesh_off_keeps_user_modified_claude_hook(scaffold_factory):
    root = scaffold_factory(agents=("claude",), distributor="off")
    settings = root / ".claude/settings.json"
    document = json.loads(settings.read_text())
    custom = {
        "type": "command", "command": "bash .dk/scripts/bash/mesh-status-brief.sh",
        "timeout": 42,
    }
    document.setdefault("hooks", {}).setdefault("SessionStart", []).append({
        "matcher": ".*", "hooks": [custom],
    })
    settings.write_text(json.dumps(document) + "\n")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert custom in [
        hook
        for group in json.loads(settings.read_text())["hooks"]["SessionStart"]
        for hook in group["hooks"]
    ]


def test_feature_on_to_off_retires_pristine_files_and_hook(scaffold_factory):
    root = scaffold_factory(
        agents=("claude", "codex", "goose"), distributor="off",
        extra=("--mesh-mode", "on-local", "--plane", "--plane-agent", "claude"),
    )
    config_path = root / ".dk/config.yaml"
    config_path.write_text("# project comment\n" + config_path.read_text())
    assert runner.invoke(app, ["config", "set", "mesh.session_start_hook", "true"]).exit_code == 0
    enabled = runner.invoke(app, ["upgrade"])
    assert enabled.exit_code == 0, enabled.output
    assert "mesh-status-brief.sh" in (root / ".claude/settings.json").read_text()
    assert runner.invoke(app, ["config", "set", "mesh.mode", "off"]).exit_code == 0
    assert runner.invoke(app, ["config", "set", "plane.enabled", "false"]).exit_code == 0
    assert "# project comment" in config_path.read_text()
    before = _state(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert ".dk/scripts/bash/mesh-status-brief.sh" in check.output
    assert ".dk/templates/plane-lifecycle-template.yaml" in check.output
    assert _state(root) == before
    apply = runner.invoke(app, ["upgrade"])
    assert apply.exit_code == 0, apply.output
    assert "# project comment" in config_path.read_text()
    for rel in (".dk/memory/mesh.md", ".dk/memory/plane.md",
                ".dk/scripts/bash/mesh-status-brief.sh", ".dk/scripts/bash/plane-bootstrap.sh",
                ".dk/templates/plane-lifecycle-template.yaml",
                ".dk/integrations/plane/example-populate.yaml"):
        assert not (root / rel).exists(), rel
    settings = json.loads((root / ".claude/settings.json").read_text())
    assert all(
        hook.get("command") != "bash .dk/scripts/bash/mesh-status-brief.sh"
        for group in settings.get("hooks", {}).get("SessionStart", [])
        for hook in group.get("hooks", [])
    )
    clean = runner.invoke(app, ["upgrade", "--check"])
    assert clean.exit_code == 0, clean.output


def test_force_overwrite_inventory_excludes_retired_outputs():
    from dkify.scaffold.init import _find_templates_dir, _force_overwrite_surface

    paths, _ = _force_overwrite_surface(
        _find_templates_dir(), profile="dev", distributor_on=False,
        plane_on=False, mesh_on=False,
    )
    assert not set(PRUNED) & paths


def test_force_init_preserves_user_duplicate_ci_file(scaffold_factory):
    root = scaffold_factory()
    path = root / ".dk/github-ci.yml"
    path.write_text("# project-owned\n")
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--profile", "dev",
                                 "--distributor", "off", "--no-git", "--no-interactive", "--force"])
    assert result.exit_code == 0, result.output
    assert path.read_text() == "# project-owned\n"


def test_plane_off_keeps_edited_and_linked_examples(scaffold_factory, tmp_path):
    root = scaffold_factory(
        agents=("claude",), distributor="off",
        extra=("--plane", "--plane-agent", "claude"),
    )
    example = root / ".dk/integrations/plane/example-populate.yaml"
    example.write_text(example.read_text() + "\n# my mapping\n")
    lifecycle = root / ".dk/templates/plane-lifecycle-template.yaml"
    lifecycle.unlink()
    outside = tmp_path.parent / "outside-plane-lifecycle.yaml"
    outside.write_text("outside\n")
    lifecycle.symlink_to(outside)
    assert runner.invoke(app, ["config", "set", "plane.enabled", "false"]).exit_code == 0
    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert "# my mapping" in example.read_text()
    assert lifecycle.is_symlink() and outside.read_text() == "outside\n"
