"""Tests for the Plane orchestrator scaffold (dk-plane/dk-business/dk-bind).

Plane replaced the retired Linear MCP orchestrator. These tests assert the
commands render for every agent, the opt-in `plane:` block ships dormant,
`--plane` enables it, no Linear artifacts remain, and `upgrade` migrates a
legacy `linear:` block to `plane:`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.agents import INTEGRATIONS

runner = CliRunner()

# Derived from the registry so new agents (e.g. goose) are covered automatically.
ALL_AGENTS = list(INTEGRATIONS)
PLANE_COMMANDS = ["dk-plane", "dk-business", "dk-bind"]


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", str(path)], capture_output=True)


def test_plane_commands_render_for_every_agent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app, ["init", "p", "--ai", ",".join(ALL_AGENTS), "--profile", "full",
             "--no-git", "--distributor", "off"]
    )
    assert result.exit_code == 0, result.output
    for agent in ALL_AGENTS:
        integration = INTEGRATIONS[agent]()
        for cmd in PLANE_COMMANDS:
            assert integration.command_path(tmp_path, cmd).exists(), f"{agent}:{cmd}"


def test_plane_block_dormant_by_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "linear" not in config
    assert config["plane"]["enabled"] is False
    assert config["plane"]["orchestrator"] == "_dk-orchestrate"
    assert config["plane"]["bindings_path"] == ".dk/plane-bindings.yaml"


def test_plane_flag_enables_block(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--plane", "--plane-agent", "claude"])
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["plane"]["enabled"] is True


def test_orchestrate_alias_enables_block(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--orchestrate", "--plane-agent", "claude"]
    )
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["plane"]["enabled"] is True


def test_plane_memory_and_bindings_land(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--plane", "--plane-agent", "claude"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".dk" / "memory" / "plane.md").is_file()
    assert (tmp_path / ".dk" / "plane-bindings.yaml").is_file()


def test_no_linear_artifacts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    # No Linear command, memory, or MCP wiring anywhere.
    integration = INTEGRATIONS["claude"]()
    assert not integration.command_path(tmp_path, "dk.linear").exists()
    assert not (tmp_path / ".dk" / "memory" / "linear.md").exists()
    mcp = tmp_path / ".mcp.json"
    if mcp.exists():
        assert "linear-server" not in mcp.read_text()
    # The constant is gone from the codebase.
    import dkify.agents.base as base

    assert not hasattr(base, "LINEAR_MCP")


# Markers that must never appear in the vendored client / scaffold assets — real
# tokens, workspace UUIDs, private infra, or confidential fundraise data.
CONFIDENTIAL_MARKERS = (
    "goblin-chinstrap",
    "os.datakinetic",
    "0e3ef9a6",
    "fundrais",
)


def test_plane_vendors_client_when_enabled(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--plane", "--plane-agent", "claude"]
    )
    plane_dir = tmp_path / ".dk" / "plane"
    assert (plane_dir / "plane" / "cli.py").is_file()
    assert (plane_dir / "pyproject.toml").is_file()
    assert (plane_dir / "plane-cli").is_file()
    # No build/venv cruft was copied along.
    assert not (plane_dir / ".venv").exists()
    assert not list(plane_dir.rglob("__pycache__"))


def test_plane_client_not_vendored_without_flag(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    assert not (tmp_path / ".dk" / "plane").exists()
    # The Plane-specific scaffold assets must not leak into non-Plane projects.
    assert not (tmp_path / ".dk" / "example-populate.yaml").exists()
    assert not (tmp_path / ".dk" / "templates" / "plane-lifecycle-template.yaml").exists()


def test_plane_bootstrap_script_lands(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--plane", "--plane-agent", "claude"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".dk" / "scripts" / "bash" / "plane-bootstrap.sh").is_file()


def test_plane_config_has_expanded_schema(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--plane", "--plane-agent", "claude"]
    )
    plane = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())["plane"]
    assert plane["rate_limit_per_min"] == 60
    assert plane["per_page"] == 100
    assert plane["profiles"] == {}
    assert plane["populate"]["default_manifest"].endswith("example-populate.yaml")
    assert plane["lifecycle"]["stages"] == ["Initiation", "Validation", "Delivery", "Handoff"]
    assert plane["overview"]["content_dir"] == "_discovery/overview"


def test_plane_scaffold_assets_land_and_are_sanitized(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--plane", "--plane-agent", "claude"]
    )
    manifest = tmp_path / ".dk" / "integrations" / "plane" / "example-populate.yaml"
    lifecycle = tmp_path / ".dk" / "templates" / "plane-lifecycle-template.yaml"
    assert manifest.is_file()
    assert lifecycle.is_file()
    # The vendored client + shipped assets carry no confidential data.
    blobs = [manifest.read_text(), lifecycle.read_text()]
    for src in (tmp_path / ".dk" / "plane").rglob("*.py"):
        blobs.append(src.read_text())
    haystack = "\n".join(blobs).lower()
    for marker in CONFIDENTIAL_MARKERS:
        assert marker.lower() not in haystack, f"confidential marker leaked: {marker}"


def test_upgrade_plane_on_vendors_and_enables_idempotently(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    assert not (tmp_path / ".dk" / "plane").exists()

    result = runner.invoke(app, ["upgrade", "--plane", "on", "--plane-agent", "claude"])
    assert result.exit_code == 0, result.output
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["plane"]["enabled"] is True
    assert (tmp_path / ".dk" / "plane" / "plane" / "cli.py").is_file()
    assert (tmp_path / ".dk" / "integrations" / "plane" / "example-populate.yaml").is_file()

    # Re-running is safe (re-vendors the client, leaves user data alone).
    result2 = runner.invoke(app, ["upgrade", "--plane", "on", "--plane-agent", "claude"])
    assert result2.exit_code == 0, result2.output
    assert (tmp_path / ".dk" / "plane" / "plane" / "cli.py").is_file()


def test_upgrade_backfills_expanded_plane_keys(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    # Simulate an older project with a minimal plane block (pre-expansion schema).
    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["plane"] = {"enabled": False, "base_url": "https://api.plane.so/"}
    config_path.write_text(yaml.dump(config))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    plane = yaml.safe_load(config_path.read_text())["plane"]
    # Backfilled the richer schema without clobbering the user-set value.
    assert plane["base_url"] == "https://api.plane.so/"
    assert plane["rate_limit_per_min"] == 60
    assert "lifecycle" in plane and "populate" in plane and "overview" in plane


def test_init_maps_stages_to_work_items(tmp_path, monkeypatch):
    # 030 FR-018: a stage is a work item under the feature's epic, never a cycle.
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    plane = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())["plane"]
    assert plane["stage_maps_to"] == "work_item"
    assert plane["stage_items"] == "create"
    assert plane["task_items"] == "create"
    assert plane["labels"]["verifying"] == "dk:verifying"
    assert plane["state_map"]["verifying"] == "Verifying"
    assert plane["state_map"]["verifying_label_fallback"] is True


def _plane_block_with(tmp_path, **overrides) -> Path:
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["plane"].update(overrides)
    config_path.write_text(yaml.dump(config))
    return config_path


def test_upgrade_migrates_unedited_cycle_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # The pre-030 block: the old default, and no verifying label/state or stage_items.
    config_path = _plane_block_with(
        tmp_path, stage_maps_to="cycle",
        labels={"ready": "dk:ready", "hold": "my:hold"},
        state_map={"in_progress": "Doing"},
    )
    config = yaml.safe_load(config_path.read_text())
    del config["plane"]["stage_items"]
    del config["plane"]["task_items"]
    config_path.write_text(yaml.dump(config))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "plane.stage_maps_to: cycle -> work_item" in result.output
    plane = yaml.safe_load(config_path.read_text())["plane"]
    assert plane["stage_maps_to"] == "work_item"
    assert plane["stage_items"] == "create"
    assert plane["task_items"] == "create"
    # Nested keys are backfilled; the user's own values survive.
    assert plane["labels"]["verifying"] == "dk:verifying"
    assert plane["labels"]["hold"] == "my:hold"
    assert plane["state_map"]["verifying"] == "Verifying"
    assert plane["state_map"]["in_progress"] == "Doing"

    again = runner.invoke(app, ["upgrade"])
    assert again.exit_code == 0, again.output
    assert "stage_maps_to" not in again.output


def test_upgrade_dry_run_reports_cycle_migration_without_writing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config_path = _plane_block_with(tmp_path, stage_maps_to="cycle")
    result = runner.invoke(app, ["upgrade", "--dry-run"])
    assert result.exit_code == 1, result.output  # --dry-run is --check: pending is non-zero
    assert "would migrate plane.stage_maps_to: cycle -> work_item" in result.output
    assert yaml.safe_load(config_path.read_text())["plane"]["stage_maps_to"] == "cycle"


def test_upgrade_keeps_a_projects_own_stage_and_task_items(tmp_path, monkeypatch):
    # A project where the repo is the system of record: stages only link, tasks stay local.
    monkeypatch.chdir(tmp_path)
    config_path = _plane_block_with(tmp_path, stage_items="link-only", task_items="none")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    plane = yaml.safe_load(config_path.read_text())["plane"]
    assert (plane["stage_items"], plane["task_items"]) == ("link-only", "none")


def test_upgrade_warns_on_other_stage_maps_to_and_keeps_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config_path = _plane_block_with(tmp_path, stage_maps_to="module")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "warning" in result.output and "'module'" in result.output
    assert yaml.safe_load(config_path.read_text())["plane"]["stage_maps_to"] == "module"


def test_upgrade_migrates_legacy_linear_block(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    # Simulate a pre-Plane project: replace plane block with a legacy linear one.
    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    del config["plane"]
    config["linear"] = {"enabled": True, "bindings_path": ".dk/linear-bindings.yaml"}
    config_path.write_text(yaml.dump(config))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    migrated = yaml.safe_load(config_path.read_text())
    assert "linear" not in migrated
    assert migrated["plane"]["enabled"] is False
    # And the Plane commands get installed on upgrade.
    integration = INTEGRATIONS["claude"]()
    assert integration.command_path(tmp_path, "dk-plane").exists()
