"""Tests for the opencode agent integration."""

from __future__ import annotations

import json
import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from tests.catalog import ALL_COMMANDS as COMMANDS
from tests.conftest import make_fake_venv
from dkify.agents import INTEGRATIONS
from dkify.agents.opencode import OPENCODE_CONFIG_SCHEMA, OpenCodeIntegration

runner = CliRunner()


def _git_init(path):
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _init_with_opencode(tmp_path, monkeypatch, *extra):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "demo", "--profile", "full",
            "--ai", "opencode", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
            *extra,
        ],
    )
    assert result.exit_code == 0, result.output
    return result


# ---------- registration ----------


def test_opencode_registered():
    assert "opencode" in INTEGRATIONS
    assert INTEGRATIONS["opencode"] is OpenCodeIntegration


def test_opencode_basics():
    oc = OpenCodeIntegration()
    assert oc.key == "opencode"
    assert oc.args_placeholder == "$ARGUMENTS"


# ---------- render_command ----------


def test_render_command_preserves_arguments_placeholder():
    """opencode shares Claude's $ARGUMENTS convention — no rewriting needed."""
    body = "User said: $ARGUMENTS"
    rendered = OpenCodeIntegration().render_command("dk-specify", "gen spec", body)
    assert "$ARGUMENTS" in rendered
    assert "description: gen spec" in rendered
    # YAML frontmatter delimited by ---
    assert rendered.startswith("---\n")
    assert "\n---\n" in rendered


def test_render_command_preserves_bash_and_file_refs():
    """opencode supports !`cmd` and @file inline like Claude — pass through verbatim."""
    body = "Run: !`pytest -q`\nRead: @src/main.py"
    rendered = OpenCodeIntegration().render_command("x", "x", body)
    assert "!`pytest -q`" in rendered
    assert "@src/main.py" in rendered


# ---------- init scaffold ----------


def test_init_creates_command_files(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch)
    cmd_dir = tmp_path / ".opencode" / "commands"
    assert cmd_dir.is_dir()
    # Every dkify command should land as a flat .md file.
    for cmd_name, _ in COMMANDS:
        path = cmd_dir / f"{cmd_name}.md"
        assert path.is_file(), f"missing {path}"


def test_init_writes_valid_yaml_frontmatter(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch)
    sample = (tmp_path / ".opencode" / "commands" / "dk-specify.md").read_text()
    # Parse just the frontmatter block.
    assert sample.startswith("---\n")
    _, frontmatter, _ = sample.split("---", 2)
    parsed = yaml.safe_load(frontmatter)
    assert isinstance(parsed, dict)
    assert "description" in parsed
    assert parsed["description"]


def test_init_writes_agents_md(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch)
    agents_md = tmp_path / "AGENTS.md"
    assert agents_md.is_file()
    body = agents_md.read_text()
    assert "demo" in body  # project name interpolated
    assert "opencode" in body  # listed AI agent


def test_init_writes_opencode_json(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch)
    config_path = tmp_path / "opencode.json"
    assert config_path.is_file()
    config = json.loads(config_path.read_text())
    assert config["$schema"] == OPENCODE_CONFIG_SCHEMA
    assert "AGENTS.md" in config["instructions"]
    assert ".dk/memory/principles.md" in config["instructions"]


def test_init_does_not_overwrite_existing_opencode_json(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    custom = {"$schema": OPENCODE_CONFIG_SCHEMA, "model": "anthropic/claude-haiku-4.5"}
    (tmp_path / "opencode.json").write_text(json.dumps(custom))

    result = runner.invoke(
        app,
        [
            "init", "demo", "--profile", "full",
            "--ai", "opencode", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert result.exit_code == 0
    config = json.loads((tmp_path / "opencode.json").read_text())
    assert config["model"] == "anthropic/claude-haiku-4.5"


def test_init_does_not_overwrite_existing_opencode_jsonc(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    (tmp_path / "opencode.jsonc").write_text("// custom\n{ \"model\": \"x\" }\n")

    result = runner.invoke(
        app,
        [
            "init", "demo", "--profile", "full",
            "--ai", "opencode", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert result.exit_code == 0
    # Neither path should be touched
    assert not (tmp_path / "opencode.json").exists()
    assert (tmp_path / "opencode.jsonc").read_text().startswith("// custom")


# ---------- multi-agent coexistence ----------


def test_init_multi_agent_claude_and_opencode(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "multi", "--profile", "full",
            "--ai", "claude,opencode",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert result.exit_code == 0, result.output
    # Both layouts exist independently.
    assert (tmp_path / ".claude" / "skills" / "dk-specify" / "SKILL.md").is_file()
    assert (tmp_path / ".opencode" / "commands" / "dk-specify.md").is_file()
    assert "@AGENTS.md" in (tmp_path / "CLAUDE.md").read_text()
    assert (tmp_path / "AGENTS.md").is_file()
    assert (tmp_path / "opencode.json").is_file()


def test_init_codex_and_opencode_share_agents_md(tmp_path, monkeypatch):
    """Both agents target AGENTS.md by community convention; last writer wins."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "shared", "--profile", "full",
            "--ai", "codex,opencode",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "AGENTS.md").is_file()
    # Both directories present.
    assert (tmp_path / ".codex" / "skills" / "dk-specify" / "SKILL.md").is_file()
    assert (tmp_path / ".opencode" / "commands" / "dk-specify.md").is_file()


# ---------- check + upgrade ----------


def test_check_passes_on_opencode_project(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP);
    # stand one in so this stays a test of the opencode wiring, not of the unrelated venv
    # finding.
    make_fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0


def test_upgrade_installs_missing_opencode_commands(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    # Delete one command to simulate a stale install.
    (tmp_path / ".opencode" / "commands" / "dk-specify.md").unlink()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert (tmp_path / ".opencode" / "commands" / "dk-specify.md").is_file()


# ---------- distributor commands available to opencode ----------


def test_opencode_picks_up_distributor_commands_when_enabled(tmp_path, monkeypatch):
    _init_with_opencode(tmp_path, monkeypatch, "--distributor", "on")
    cmd_dir = tmp_path / ".opencode" / "commands"
    assert (cmd_dir / "dk-distribute.md").is_file()
    assert (cmd_dir / "dk-allocate.md").is_file()


def test_upgrade_writes_opencode_extras_when_agent_added_post_init(tmp_path, monkeypatch):
    """Regression: adding opencode to an existing claude-only project's
    .dk/config.yaml and running `dkify upgrade` must scaffold opencode.json
    (via scaffold_extras), not just the .opencode/commands/*.md files.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    init_result = runner.invoke(
        app,
        [
            "init", "demo", "--profile", "full",
            "--ai", "claude", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert init_result.exit_code == 0, init_result.output
    assert not (tmp_path / "opencode.json").exists()
    assert not (tmp_path / ".opencode").exists()

    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["ai"] = ["claude", "opencode"]
    config_path.write_text(yaml.dump(config, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    # Commands installed
    assert (tmp_path / ".opencode" / "commands" / "dk-specify.md").is_file()
    # Extras installed (the bug this guards against)
    opencode_json = tmp_path / "opencode.json"
    assert opencode_json.is_file(), "scaffold_extras() not invoked during upgrade"
    cfg = json.loads(opencode_json.read_text())
    assert cfg["$schema"] == OPENCODE_CONFIG_SCHEMA
    assert "AGENTS.md" in cfg["instructions"]


def test_upgrade_does_not_clobber_existing_opencode_json(tmp_path, monkeypatch):
    """Re-running upgrade on an opencode project must not overwrite a
    user-edited opencode.json — scaffold_extras is contractually skip-if-exists."""
    _init_with_opencode(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    opencode_json = tmp_path / "opencode.json"
    custom = {"$schema": OPENCODE_CONFIG_SCHEMA, "instructions": ["custom.md"]}
    opencode_json.write_text(json.dumps(custom, indent=2) + "\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    cfg = json.loads(opencode_json.read_text())
    assert cfg["instructions"] == ["custom.md"]
