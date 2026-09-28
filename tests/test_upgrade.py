"""Tests for dkify upgrade — non-destructive retrofit."""

import json
import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _init_project(tmp_path: Path) -> None:
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])


def test_upgrade_requires_existing_dk(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code != 0
    assert ".dk" in result.output


def test_upgrade_preserves_user_content(tmp_path, monkeypatch):
    """User-authored content in lessons.md stays byte-identical after upgrade."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    lessons_path = tmp_path / ".dk" / "memory" / "lessons.md"
    user_content = "## 2026-04-15 — my custom lesson\n**Context**: testing\n"
    lessons_path.write_text(user_content)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert lessons_path.read_text() == user_content


def test_upgrade_preserves_user_claude_md(tmp_path, monkeypatch):
    """A CLAUDE.md of the user's own keeps every byte; only a dkify block is added (#299) —
    the one-line `@AGENTS.md` import, because Claude Code reads CLAUDE.md INSTEAD of
    AGENTS.md while one exists."""
    from dkify.scaffold.context import CLAUDE_BRIDGE_BLOCK

    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    claude_md = tmp_path / "CLAUDE.md"
    assert claude_md.read_text() == CLAUDE_BRIDGE_BLOCK, "init writes only the pointer"
    custom = "# notes\n\n## My custom section\nSome important notes.\n"
    claude_md.write_text(custom)

    runner.invoke(app, ["upgrade"])
    body = claude_md.read_text()
    assert body.startswith(custom)
    assert body == custom + "\n" + CLAUDE_BRIDGE_BLOCK
    runner.invoke(app, ["upgrade"])
    assert claude_md.read_text() == body, "idempotent"


def test_upgrade_adds_missing_command(tmp_path, monkeypatch):
    """Deleting a command SKILL and running upgrade restores it."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    mesh_skill = tmp_path / ".claude" / "skills" / "dk-mesh" / "SKILL.md"
    assert mesh_skill.is_file()
    mesh_skill.unlink()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert mesh_skill.is_file()


def test_upgrade_preserves_custom_settings_entries(tmp_path, monkeypatch):
    """Custom entries in settings.json stay; only missing dkify entries are added."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    settings_path = tmp_path / ".claude" / "settings.json"
    # Add a user-custom hook
    settings = json.loads(settings_path.read_text())
    settings["hooks"].setdefault("PreToolUse", []).append({
        "matcher": "Bash",
        "hooks": [{"type": "command", "command": "echo custom"}],
    })
    settings_path.write_text(json.dumps(settings, indent=2) + "\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0

    merged = json.loads(settings_path.read_text())
    matchers = [e["matcher"] for e in merged["hooks"]["PreToolUse"]]
    assert "Bash" in matchers
    assert "Edit|Write" in matchers


def test_upgrade_adds_session_start_hook_when_mesh_enabled(tmp_path, monkeypatch):
    """If mesh.session_start_hook is true and no SessionStart entry exists, upgrade adds it."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    # Flip the flag and disable distributor's own hook to keep the assertion narrow
    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg["mesh"]["session_start_hook"] = True
    cfg["mesh"]["mode"] = "on-local"
    cfg.setdefault("distributor", {})["session_start_hook"] = False
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    # Drop any existing SessionStart entries (from the default-on distributor hook)
    settings_path = tmp_path / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text())
    settings.get("hooks", {}).pop("SessionStart", None)
    settings_path.write_text(json.dumps(settings, indent=2) + "\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0

    settings = json.loads(settings_path.read_text())
    assert "SessionStart" in settings["hooks"]
    commands = [
        h["command"]
        for entry in settings["hooks"]["SessionStart"]
        for h in entry["hooks"]
    ]
    assert any("mesh-status-brief.sh" in c for c in commands)


def test_upgrade_adds_mesh_block_when_missing(tmp_path, monkeypatch):
    """Old projects without a mesh block get one added with defaults."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    # Simulate an old config without mesh block
    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg.pop("mesh", None)
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0

    cfg_after = yaml.safe_load(config_path.read_text())
    assert "mesh" in cfg_after
    assert cfg_after["mesh"]["mode"] == "off"
    assert cfg_after["mesh"]["stale_days"] == 7


def test_upgrade_backfills_the_newer_mesh_keys_without_clobbering_the_old_ones(tmp_path, monkeypatch):
    """An existing `mesh:` block gains default_remote / read_only / handoff_expiry_days.

    `_ensure_mesh_block` used to return early the moment a `mesh:` block existed, so a project
    scaffolded before those keys were added could never learn they exist — it worked (they are
    all defaulted in `mesh_config()`) but the only way to discover them was to read the source.

    Backfill, never replace: `mode`/`tag`/`remote` below are a decision somebody made, and an
    upgrade that reset them to `off` would silently unenrol that project from the mesh.
    """
    from dkify.mesh import DEFAULT_HANDOFF_EXPIRY_DAYS

    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    # A pre-existing block exactly as an older dkify wrote it: no newer keys at all.
    cfg["mesh"] = {
        "mode": "on-gh-custom",
        "tag": "tumeke",
        "remote": "https://example.invalid/team/coordinator.git",
        "stale_days": 3,
        "session_start_hook": True,
    }
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    mesh = yaml.safe_load(config_path.read_text())["mesh"]
    assert mesh["default_remote"] is None  # null ⇒ "use the shipped coordinator"
    assert mesh["read_only"] is False
    assert mesh["handoff_expiry_days"] == DEFAULT_HANDOFF_EXPIRY_DAYS
    # Untouched:
    assert mesh["mode"] == "on-gh-custom"
    assert mesh["tag"] == "tumeke"
    assert mesh["remote"] == "https://example.invalid/team/coordinator.git"
    assert mesh["stale_days"] == 3
    assert mesh["session_start_hook"] is True


def test_upgrade_does_not_overwrite_user_set_mesh_keys(tmp_path, monkeypatch):
    """A project that already set the three keys keeps its own values across an upgrade."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg["mesh"].update(
        default_remote="https://example.invalid/mine.git",
        read_only=True,
        handoff_expiry_days=90,
    )
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    mesh = yaml.safe_load(config_path.read_text())["mesh"]
    assert mesh["default_remote"] == "https://example.invalid/mine.git"
    assert mesh["read_only"] is True
    assert mesh["handoff_expiry_days"] == 90


def test_upgrade_bumps_version(tmp_path, monkeypatch):
    """Upgrade bumps config.yaml:version to current __version__."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg["version"] = "0.0.1"
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0

    from dkify import __version__
    cfg_after = yaml.safe_load(config_path.read_text())
    assert cfg_after["version"] == __version__


def test_upgrade_is_idempotent(tmp_path, monkeypatch):
    """Running upgrade twice in a row is safe; second run adds nothing."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    r1 = runner.invoke(app, ["upgrade"])
    assert r1.exit_code == 0
    r2 = runner.invoke(app, ["upgrade"])
    assert r2.exit_code == 0
    # Second run should be a no-op / "already up to date"
    assert "up to date" in r2.output.lower() or "added" in r2.output.lower()


# ---------- T010: `upgrade --adopt` over a `.dk/` with no config.yaml (FR-001 / SC-001) ----------


def test_adopt_over_config_less_dk_seeds_minimal_config_and_manifest(tmp_path, monkeypatch):
    """FR-001/SC-001: `--adopt` on a config-less, docs-only `.dk/` seeds a MINIMAL config
    (name / ai / version) + manifest and writes nothing else.

    The rocksteady shape: rocks have a docs-only `.dk/`, a root `CLAUDE.md`, and no root
    `AGENTS.md`. Adopt must reach the scaffold without a hand-copied backup and without a
    failed restore step — and it must NOT route through `init --force`, which would leave a
    full scaffold and overwrite the user's root `CLAUDE.md`.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("# my existing project notes\n")
    dk = tmp_path / ".dk"
    (dk / "docs").mkdir(parents=True)
    doc = dk / "docs" / "notes.md"
    doc.write_text("existing project docs\n")

    result = runner.invoke(app, ["upgrade", "--adopt"])
    assert result.exit_code == 0, result.output

    # Minimal config seeded — exactly the three keys, nothing else (no mesh/distributor/plane).
    from dkify import __version__

    cfg = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert cfg["name"] == tmp_path.name
    assert cfg["ai"] == ["claude"]
    assert cfg["version"] == __version__
    assert set(cfg) == {"name", "ai", "version"}, f"config must stay minimal: {sorted(cfg)}"

    # Manifest seeded and valid.
    from dkify.scaffold import manifest as mf

    assert mf.load(tmp_path).state == "ok"

    # Nothing else written or touched — no scaffold, no root AGENTS.md, user files intact.
    assert claude_md.read_text() == "# my existing project notes\n"
    assert doc.read_text() == "existing project docs\n"
    assert not (tmp_path / "AGENTS.md").exists()

    # The repo can now finish reaching the current scaffold (SC-001): a second --adopt now
    # that config.yaml exists records what dkify would write — and writes only the manifest
    # (#287) — then `dkify upgrade` creates the missing scaffold files (root AGENTS.md). Neither
    # overwrites the user's existing root CLAUDE.md or the docs-only .dk/, with no hand-copied
    # backup and no failed restore step.
    result = runner.invoke(app, ["upgrade", "--adopt"])
    assert result.exit_code == 0, result.output
    assert not (tmp_path / "AGENTS.md").exists(), "adopt writes only the manifest"
    assert "pending" in result.output
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert mf.load(tmp_path).entries, "the manifest should have recorded the scaffold"
    assert (tmp_path / "AGENTS.md").exists(), "the scaffold includes a root AGENTS.md"
    assert claude_md.read_text().startswith("# my existing project notes\n")
    assert "@AGENTS.md" in claude_md.read_text()
    assert doc.read_text() == "existing project docs\n"


def test_upgrade_over_config_less_dk_without_adopt_names_files_and_next_command(tmp_path, monkeypatch):
    """FR-001: without `--adopt`, a config-less `.dk/` exits non-zero with a diagnosis that
    names the files it saw and the next command — and never routes to `init --force`."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    (tmp_path / ".dk" / "docs").mkdir(parents=True)
    (tmp_path / ".dk" / "docs" / "notes.md").write_text("existing\n")
    (tmp_path / "CLAUDE.md").write_text("# mine\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code != 0
    assert "config.yaml" in result.output
    assert "docs" in result.output          # names a file `.dk/` actually contains
    assert "--adopt" in result.output       # names the next command
    assert "init --force" in result.output
    # Never routed through init --force: no scaffold written, user file untouched.
    assert not (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "CLAUDE.md").read_text() == "# mine\n"


def test_adopt_does_not_write_for_config_less_dk_under_check(tmp_path, monkeypatch):
    """`--check` promises to write nothing, even with `--adopt` on a config-less `.dk/`."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    (tmp_path / ".dk" / "docs").mkdir(parents=True)

    result = runner.invoke(app, ["upgrade", "--check", "--adopt"])
    assert result.exit_code == 1
    assert not (tmp_path / ".dk" / "config.yaml").exists()
    assert not (tmp_path / ".dk" / "manifest.json").exists()
    assert not (tmp_path / "AGENTS.md").exists()


# ---------- T014: `_ensure_telemetry_block` backfill (FR-011/FR-013) ----------


def test_upgrade_adds_telemetry_block_when_missing(tmp_path, monkeypatch):
    """A config with no `telemetry:` block gains the documented default consent block."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    # Simulate a project whose config predates the telemetry block (older dkify).
    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg.pop("telemetry", None)
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    telemetry = yaml.safe_load(config_path.read_text())["telemetry"]
    # The block lands dormant: the consent gate's floor, both sinks off (FR-013).
    assert telemetry["enabled"] is False
    assert telemetry["org_id"] is None
    assert telemetry["otlp"] == {
        "enabled": False,
        "endpoint": "https://otlp.datakinetic.com",
    }
    assert telemetry["events"] == {
        "enabled": False,
        "endpoint": "https://api.datakinetic.com",
    }


def test_upgrade_does_not_clobber_user_set_telemetry_keys(tmp_path, monkeypatch):
    """A project that already consented keeps its consent across an upgrade.

    `enabled: true` + an `org_id` is a decision somebody made; an upgrade that reset the
    block to the dormant defaults would silently unconsent the project. Only keys that are
    genuinely missing are written.
    """
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg["telemetry"] = {
        "enabled": True,
        "org_id": "acme",
        "otlp": {"enabled": True, "endpoint": "https://otlp.example.invalid"},
        # deliberately no `events:` block — a partial hand-written block
    }
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    telemetry = yaml.safe_load(config_path.read_text())["telemetry"]
    # Consent state untouched:
    assert telemetry["enabled"] is True
    assert telemetry["org_id"] == "acme"
    assert telemetry["otlp"] == {"enabled": True, "endpoint": "https://otlp.example.invalid"}
    # Missing keys backfilled with the documented defaults:
    assert telemetry["events"] == {
        "enabled": False,
        "endpoint": "https://api.datakinetic.com",
    }


def test_upgrade_backfills_missing_keys_inside_existing_telemetry_sinks(tmp_path, monkeypatch):
    """Sink-level backfill: an `otlp:`/`events:` block missing `enabled` gains it.

    The consent gate reads `telemetry.otlp.enabled` and `telemetry.events.enabled` per
    sink; a partial block written by an older dkify must not leave that key absent after
    an upgrade. The endpoint stays the project's own — only the missing key is written.
    """
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)

    config_path = tmp_path / ".dk" / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text())
    cfg["telemetry"] = {
        "enabled": False,
        "org_id": None,
        "otlp": {"endpoint": "https://otlp.example.invalid"},
        "events": {"enabled": False, "endpoint": "https://api.example.invalid"},
    }
    config_path.write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    telemetry = yaml.safe_load(config_path.read_text())["telemetry"]
    assert telemetry["otlp"] == {"enabled": False, "endpoint": "https://otlp.example.invalid"}
    assert telemetry["events"] == {"enabled": False, "endpoint": "https://api.example.invalid"}
