"""Tests for dkify init command."""

import stat
import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


def _git_init(path):
    subprocess.run(["git", "init", str(path)], capture_output=True)


def test_init_creates_dk_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    result = runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    assert result.exit_code == 0

    dk_dir = tmp_path / ".dk"
    assert dk_dir.is_dir()
    assert (dk_dir / "config.yaml").is_file()
    assert (dk_dir / "memory").is_dir()
    assert (dk_dir / "specs").is_dir()
    assert (dk_dir / "scripts" / "bash").is_dir()
    assert (dk_dir / "templates").is_dir()
    assert (dk_dir / "templates" / "spec-template.md").is_file()
    assert (dk_dir / "templates" / "plan-template.md").is_file()
    assert (dk_dir / "templates" / "tasks-template.md").is_file()
    assert (dk_dir / "templates" / "constitution-template.md").is_file()
    assert (dk_dir / "templates" / "checklist-template.md").is_file()
    assert (dk_dir / "templates" / "agent-file-template.md").is_file()
    assert (dk_dir / "memory" / "tags.md").is_file()
    assert (dk_dir / "memory" / "decisions.md").is_file()
    assert (dk_dir / "memory" / "stack.md").is_file()
    assert (dk_dir / "debug-e2e-config.template.json").is_file()
    # Deleted in 009 (T040/FR-009), and asserted absent rather than simply dropped
    # from the list above: a seeded file that quietly comes back is exactly how it
    # survived three releases documenting a hook runner nothing ever wrote.
    assert not (dk_dir / "extensions.yml").exists()


def test_init_creates_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "my-app", "--ai", "claude", "--profile", "full", "--no-git"])

    config_path = tmp_path / ".dk" / "config.yaml"
    with open(config_path) as f:
        config = yaml.safe_load(f)

    assert config["name"] == "my-app"
    assert config["ai"] == ["claude"]
    # The version that BUILT the scaffold, asserted against the package rather than a literal.
    # The literal here was "0.1.0", which is what init hardcoded — so this line pinned the bug
    # rather than the behaviour, and went green for four releases while every project created
    # claimed to be pre-mesh. `upgrade` compares this key against __version__ to decide whether
    # the config needs writing, so a frozen literal also meant a config write on every run.
    from dkify import __version__

    assert config["version"] == __version__
    assert config["branch_numbering"] == "sequential"


def test_init_claude_creates_skills(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    skills_dir = tmp_path / ".claude" / "skills"
    assert skills_dir.is_dir()

    expected = [
        "dk-constitution", "dk-specify", "dk-clarify", "dk-plan",
        "dk-tasks", "dk-implement", "dk-analyze", "dk-checklist",
        "dk-taskstoissues", "dk-auto", "dk-debug", "dk-swarm", "dk-tag",
        "dk-sweep",
    ]
    for cmd in expected:
        skill_file = skills_dir / cmd / "SKILL.md"
        assert skill_file.is_file(), f"Missing: {skill_file}"
        content = skill_file.read_text()
        assert content.startswith("---\n"), f"Missing frontmatter in {cmd}"
        assert "description:" in content

    assert (tmp_path / "AGENTS.md").is_file()
    assert "@AGENTS.md" in (tmp_path / "CLAUDE.md").read_text(), "#299: CLAUDE.md is the pointer"


def test_init_gemini_creates_toml(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "gemini", "--profile", "full", "--no-git"])

    commands_dir = tmp_path / ".gemini" / "commands"
    assert commands_dir.is_dir()

    toml_file = commands_dir / "dk-specify.toml"
    assert toml_file.is_file()
    content = toml_file.read_text()
    assert "name = " in content
    assert "{{args}}" in content
    assert "$ARGUMENTS" not in content

    assert (tmp_path / "GEMINI.md").is_file()


def test_init_memory_system(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    memory_dir = tmp_path / ".dk" / "memory"
    assert memory_dir.is_dir()

    # Global memory files
    tags = memory_dir / "tags.md"
    assert tags.is_file()
    content = tags.read_text()
    assert "## Active Tags" in content
    assert "## Available Tags" in content
    assert "[TYPED]" in content
    assert "[AUDIT]" in content
    assert "[SEGMN]" in content

    assert (memory_dir / "decisions.md").is_file()
    assert (memory_dir / "stack.md").is_file()

    # dk-tag command exists
    assert (tmp_path / ".claude" / "skills" / "dk-tag" / "SKILL.md").is_file()


def test_init_multi_agent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude,gemini", "--no-git"])

    assert (tmp_path / ".claude" / "skills" / "dk-specify" / "SKILL.md").is_file()
    assert (tmp_path / ".gemini" / "commands" / "dk-specify.toml").is_file()
    assert (tmp_path / "AGENTS.md").is_file()
    assert "@AGENTS.md" in (tmp_path / "CLAUDE.md").read_text()
    assert (tmp_path / "GEMINI.md").is_file()


def test_init_scripts_are_executable(tmp_path, monkeypatch):
    import os

    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    scripts_dir = tmp_path / ".dk" / "scripts" / "bash"
    for script in scripts_dir.glob("*.sh"):
        assert os.access(script, os.X_OK), f"Script not executable: {script.name}"


def test_init_refuses_without_force(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    result = runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    assert result.exit_code == 1


def test_init_force_overwrites(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    result = runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--force"])
    assert result.exit_code == 0


# ---------- T011: `init --force` over a foreign .dk/ — list + backup first (FR-002 / SC-002) ----------


def test_force_lists_and_backs_up_non_scaffold(tmp_path, monkeypatch):
    """FR-002/SC-002: `init --force` over a FOREIGN .dk/ lists every non-scaffold file and
    backs it up under `.dk/.upgrade-backup/NNN/` BEFORE writing — and a non-scaffold file is
    never replaced without its backup existing first.

    The foreign `.dk/` carries three kinds of file: user docs that survive the re-init
    (`.dk/memory/notes.md`), a user script that init never touches, and a squatter on a
    scaffold destination (`.dk/gates.yaml`) that the scaffold WILL replace. All three are
    non-scaffold (dkify did not write them — there is no manifest); the one that is
    replaced must come out of the run with a byte-identical backup already on disk.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    dk = tmp_path / ".dk"
    (dk / "memory").mkdir(parents=True)
    (dk / "memory" / "notes.md").write_text("precious notes\n")
    (dk / "scripts" / "bash").mkdir(parents=True)
    (dk / "scripts" / "bash" / "my-tool.sh").write_text("#!/bin/sh\necho hi\n")
    (dk / "gates.yaml").write_text("gates: []\n")

    result = runner.invoke(
        app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--force"]
    )
    assert result.exit_code == 0, result.output

    # Listed, and the one the scaffold replaces is announced (FR-002).
    assert ".dk/memory/notes.md" in result.output
    assert ".dk/scripts/bash/my-tool.sh" in result.output
    assert ".dk/gates.yaml" in result.output
    assert "will be replaced" in result.output

    # Backed up under the upgrade --force numbering contract, byte-identical, at the same
    # project-relative path beneath `.upgrade-backup/000/`.
    backups = dk / ".upgrade-backup" / "000"
    assert (backups / ".dk" / "memory" / "notes.md").read_text() == "precious notes\n"
    assert (backups / ".dk" / "scripts" / "bash" / "my-tool.sh").read_text() == "#!/bin/sh\necho hi\n"
    assert (backups / ".dk" / "gates.yaml").read_text() == "gates: []\n"

    # SC-002: the squatter WAS replaced (that is what --force means) — but only because a
    # backup already existed. The files init never touches survive untouched.
    assert (dk / "gates.yaml").read_text() != "gates: []\n"
    assert (dk / "memory" / "notes.md").read_text() == "precious notes\n"
    assert (dk / "scripts" / "bash" / "my-tool.sh").read_text() == "#!/bin/sh\necho hi\n"


def test_force_backup_numbering_increments(tmp_path, monkeypatch):
    """A second `--force` re-init lands in the next free `.upgrade-backup/NNN/` — the same
    numbering contract as `upgrade --force` — and never touches the first snapshot."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    (tmp_path / ".dk" / "memory").mkdir(parents=True)
    (tmp_path / ".dk" / "memory" / "notes.md").write_text("v1\n")

    result = runner.invoke(
        app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--force"]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".dk" / ".upgrade-backup" / "000").is_dir()

    result = runner.invoke(
        app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--force"]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".dk" / ".upgrade-backup" / "001").is_dir()
    assert (tmp_path / ".dk" / ".upgrade-backup" / "000" / ".dk" / "memory" / "notes.md").read_text() == "v1\n"
    assert (tmp_path / ".dk" / ".upgrade-backup" / "001" / ".dk" / "memory" / "notes.md").read_text() == "v1\n"


def test_force_backs_up_user_file_inside_vendored_tree(tmp_path, monkeypatch):
    """SC-002's deletion half: re-init rmtree's `.dk/distributor/` to re-vendor it, so a
    user file inside that tree must be backed up before the delete — the exact failure the
    guarded upgrade path (`VendoredTreeDivergence`) exists for."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    # A file the shipped template does not carry — what `vendored_orphans` would flag.
    (tmp_path / ".dk" / "distributor" / "local-patch.md").write_text("my local changes\n")

    result = runner.invoke(
        app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--force"]
    )
    assert result.exit_code == 0, result.output
    assert ".dk/distributor/local-patch.md" in result.output

    # Backed up BEFORE the re-vendor deleted it from the live tree.
    backups = tmp_path / ".dk" / ".upgrade-backup" / "000"
    assert (backups / ".dk" / "distributor" / "local-patch.md").read_text() == "my local changes\n"
    assert not (tmp_path / ".dk" / "distributor" / "local-patch.md").exists()


def test_force_reinit_of_own_project_backs_up_only_unrecorded(tmp_path, monkeypatch):
    """A re-init of an UNTOUCHED dkify project snapshots only files the manifest cannot
    prove are dkify's — the recorded, byte-identical scaffold is not copied back to itself.
    That is what keeps a re-init of your own project quiet instead of printing the whole
    scaffold as "non-scaffold"."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    result = runner.invoke(
        app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--force"]
    )
    assert result.exit_code == 0, result.output

    backups = tmp_path / ".dk" / ".upgrade-backup" / "000"
    backup_rels = {
        p.relative_to(backups).as_posix() for p in backups.rglob("*") if p.is_file()
    }
    # Manifest-recorded and byte-identical: no snapshot.
    assert ".dk/memory/principles.md" not in backup_rels
    assert ".dk/commands/dk-plan.md" not in backup_rels
    # The config is rebuilt from flags and no manifest row covers it — always snapshotted.
    assert ".dk/config.yaml" in backup_rels
    assert (tmp_path / ".dk" / "config.yaml").is_file()


def test_init_invalid_agent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "test-project", "--ai", "invalid_agent"])
    assert result.exit_code == 1


def test_init_scaffolds_principles(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    principles = tmp_path / ".dk" / "memory" / "principles.md"
    assert principles.is_file()
    content = principles.read_text()
    assert "Bug-fix carve-out" in content
    assert "simple, complete, senior" in content.lower() or "Simple" in content


def test_init_all_agents_reference_principles(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude,codex,gemini,qwen", "--no-git"])

    assert "@AGENTS.md" in (tmp_path / "CLAUDE.md").read_text()
    for context_file in ["AGENTS.md", "GEMINI.md", "QWEN.md"]:
        path = tmp_path / context_file
        assert path.is_file(), f"Missing context file: {context_file}"
        content = path.read_text()
        assert "principles.md" in content, f"{context_file} missing principles reference"


def test_init_claude_settings_uses_nested_hooks_schema(tmp_path, monkeypatch):
    """Claude Code hooks require a matcher + nested hooks array with type: command.
    The flat {matcher, command} shape is rejected by Claude Code at startup."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    import json
    settings_path = tmp_path / ".claude" / "settings.json"
    assert settings_path.is_file()
    settings = json.loads(settings_path.read_text())

    matcher_entry = settings["hooks"]["PreToolUse"][0]
    assert matcher_entry["matcher"] == "Edit|Write"
    # Critical: hooks must be a nested array, NOT a flat "command" field
    assert "hooks" in matcher_entry, "matcher entry must contain nested 'hooks' array"
    assert "command" not in matcher_entry, "flat 'command' field is invalid"
    assert isinstance(matcher_entry["hooks"], list)
    assert matcher_entry["hooks"][0]["type"] == "command"
    assert "plan-before-edit.sh" in matcher_entry["hooks"][0]["command"]


def _command_text(root: Path, name: str) -> str:
    """A command's spine plus everything its reference bundle ships.

    THE SPINE IS NO LONGER THE WHOLE COMMAND. `dk-debug`, `dk-stage` and `dk-sweep` were
    18KB, 15KB and 11KB loaded in full on every invocation; the detail now lives in
    `.dk/commands/reference/<name>/*.md` and the spine points at it. A test asserting that
    a command "mentions" a template still wants to know the project has that instruction
    somewhere the command names — which is this, not just the spine.
    """
    parts = [(root / ".dk" / "commands" / f"{name}.md").read_text()]
    bundle = root / ".dk" / "commands" / "reference" / name
    if bundle.is_dir():
        parts.extend(p.read_text() for p in sorted(bundle.glob("*.md")))
    return "\n".join(parts)


def test_init_scaffolds_contract_and_bug_templates(tmp_path, monkeypatch):
    """Templates harvested from dk-alchemy: contracts, bug report, spec context."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    templates_dir = tmp_path / ".dk" / "templates"
    expected = [
        "contract-api-template.md",
        "contract-webhook-template.md",
        "contract-schema-template.md",
        "bug-report-template.md",
        "spec-context-template.md",
    ]
    for t in expected:
        path = templates_dir / t
        assert path.is_file(), f"Missing template: {t}"
        content = path.read_text()
        assert len(content) > 100, f"{t} appears to be empty"

    # dk-plan command should reference the contract templates
    plan_skill = tmp_path / ".claude" / "skills" / "dk-plan" / "SKILL.md"
    plan_content = plan_skill.read_text()
    assert "contract-api-template.md" in plan_content
    assert "contract-webhook-template.md" in plan_content
    assert "contract-schema-template.md" in plan_content

    # dk-sweep should reference the bug report template — in its bundle since the split.
    assert "bug-report-template.md" in _command_text(tmp_path, "dk-sweep")

    # dk-specify should reference the spec context template
    specify_skill = tmp_path / ".claude" / "skills" / "dk-specify" / "SKILL.md"
    assert "spec-context-template.md" in specify_skill.read_text()


def test_init_scaffolds_dk_stage_across_all_agents(tmp_path, monkeypatch):
    """dk-stage command, reference templates, and scripts land for every agent.

    The key generalization: reference files (stage-status-template,
    example-stage-status, gate-vocabulary) live in .dk/templates/ — a location
    every agent reads from — not in .claude/skills/dk-stage/references/ which
    only exists for Claude.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(
        app,
        ["init", "test-project", "--ai", "claude,codex,gemini,qwen", "--no-git"],
    )

    # 1. dk-stage command file exists for each agent
    expected_command_paths = [
        tmp_path / ".claude" / "skills" / "dk-stage" / "SKILL.md",
        tmp_path / ".codex" / "skills" / "dk-stage" / "SKILL.md",
        tmp_path / ".gemini" / "commands" / "dk-stage.toml",
        tmp_path / ".qwen" / "commands" / "dk-stage.toml",
    ]
    for path in expected_command_paths:
        assert path.is_file(), f"Missing dk-stage command at {path}"

    # 2. Agent-agnostic reference files land in .dk/templates/
    templates_dir = tmp_path / ".dk" / "templates"
    for t in ["stage-status-template.md", "example-stage-status.md", "gate-vocabulary.md"]:
        path = templates_dir / t
        assert path.is_file(), f"Missing stage reference: {t}"
        assert len(path.read_text()) > 100, f"{t} appears to be empty"

    # 3. Stage scripts land in .dk/scripts/bash/ and are executable
    scripts_dir = tmp_path / ".dk" / "scripts" / "bash"
    for script in ["read-stage-status.sh", "verify-feature-dir.sh"]:
        path = scripts_dir / script
        assert path.is_file(), f"Missing stage script: {script}"
        assert path.stat().st_mode & stat.S_IEXEC, f"{script} not executable"

    # 4. Gemini/Qwen rendering converted $ARGUMENTS → {{args}}
    gemini_stage = (tmp_path / ".gemini" / "commands" / "dk-stage.toml").read_text()
    assert "{{args}}" in gemini_stage, "Gemini dk-stage missing {{args}} placeholder"
    assert "$ARGUMENTS" not in gemini_stage, "Gemini dk-stage still has $ARGUMENTS"

    qwen_stage = (tmp_path / ".qwen" / "commands" / "dk-stage.toml").read_text()
    assert "{{args}}" in qwen_stage

    # 5. dk-stage references the agent-agnostic .dk/templates/ paths — in its bundle
    #    since the split, which is still a path every agent reads from.
    claude_stage = _command_text(tmp_path, "dk-stage")
    assert ".dk/templates/stage-status-template.md" in claude_stage
    assert ".dk/templates/example-stage-status.md" in claude_stage
    assert ".dk/templates/gate-vocabulary.md" in claude_stage
    # And should NOT reference the Claude-specific references/ path
    assert "references/stage-status-template.md" not in claude_stage

    # 6. dk-implement and dk-swarm are stage-aware
    implement_skill = (tmp_path / ".claude" / "skills" / "dk-implement" / "SKILL.md").read_text()
    assert "stage-status.md" in implement_skill
    assert "/dk-stage close" in implement_skill

    swarm_skill = (tmp_path / ".claude" / "skills" / "dk-swarm" / "SKILL.md").read_text()
    assert "stage-status.md" in swarm_skill
    assert "/dk-stage close" in swarm_skill


def test_init_scaffolds_lessons_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    lessons = tmp_path / ".dk" / "memory" / "lessons.md"
    assert lessons.is_file()
    content = lessons.read_text()
    assert "# Lessons Learned" in content


def test_init_creates_plans_and_bugs_dirs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    plans_dir = tmp_path / ".dk" / "plans"
    bugs_dir = tmp_path / ".dk" / "bugs"
    assert plans_dir.is_dir()
    assert bugs_dir.is_dir()

    plans_readme = plans_dir / "README.md"
    bugs_readme = bugs_dir / "README.md"
    assert plans_readme.is_file()
    assert bugs_readme.is_file()

    assert "Ad-hoc Plans" in plans_readme.read_text()
    assert "Bug-fix Documentation" in bugs_readme.read_text()


def test_init_scaffolds_sweep_command_and_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    # Command file generated for all agents
    sweep_skill = tmp_path / ".claude" / "skills" / "dk-sweep" / "SKILL.md"
    assert sweep_skill.is_file()
    content = sweep_skill.read_text()
    assert "debug-sweep-config.json" in content
    assert "principles.md" in content  # inherits principles preamble convention
    assert ".dk/bugs/" in content  # integrates with bugs directory

    # Config template copied to .dk/ (committed reference)
    sweep_config_template = tmp_path / ".dk" / "debug-sweep-config.template.json"
    assert sweep_config_template.is_file()

    # Working config also bootstrapped (gitignored, user-editable)
    sweep_config = tmp_path / ".dk" / "debug-sweep-config.json"
    assert sweep_config.is_file(), "working config must be bootstrapped by init"

    # Both files should be identical on fresh init
    assert sweep_config.read_text() == sweep_config_template.read_text()

    # Template should have placeholder values, not real infrastructure
    import json
    config = json.loads(sweep_config_template.read_text())
    assert config["grafana"]["url"] == "https://grafana.example.com"
    assert config["grafana"]["datasources"]["loki_uid"] == ""
    assert "execution" in config
    assert config["execution"]["max_iterations"] == 3


def test_init_sweep_state_gitignored(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    # Run init without --no-git so .gitignore entries are written
    runner.invoke(app, ["init", "test-project", "--ai", "claude"])

    gitignore = tmp_path / ".gitignore"
    assert gitignore.is_file()
    content = gitignore.read_text()
    assert ".dk/debug-sweep-state.json" in content
    assert ".dk/debug-sweep-config.json" in content


def test_init_principles_references_dk_locations(tmp_path, monkeypatch):
    """Principles must recommend .dk/ locations over root paths."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    principles = (tmp_path / ".dk" / "memory" / "principles.md").read_text()
    assert ".dk/plans/" in principles
    assert ".dk/bugs/" in principles
    assert ".dk/specs/" in principles
    # tasks/todo.md should no longer be recommended as a canonical location
    assert "tasks/todo.md" not in principles


def test_init_command_templates_embed_principles(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude,gemini", "--no-git"])

    # Claude markdown command should contain the reference
    claude_specify = tmp_path / ".claude" / "skills" / "dk-specify" / "SKILL.md"
    assert "principles.md" in claude_specify.read_text()

    # Gemini TOML command should embed the reference inside the prompt string
    gemini_specify = tmp_path / ".gemini" / "commands" / "dk-specify.toml"
    assert "principles.md" in gemini_specify.read_text()

    # Verify all 5 workflow commands carry the preamble (Claude)
    for cmd in ["dk-specify", "dk-plan", "dk-tasks", "dk-implement", "dk-swarm"]:
        skill_file = tmp_path / ".claude" / "skills" / cmd / "SKILL.md"
        assert "principles.md" in skill_file.read_text(), f"{cmd} missing principles preamble"


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def test_init_installs_dk_blk_png_to_dk_dir(tmp_path, monkeypatch):
    """Dkify brand asset lands at .dk/dk-blk.png (agent-agnostic) for every agent."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    for agent in ["claude", "gemini", "codex", "qwen"]:
        # Clean .dk/ between runs so each agent exercises the copy path
        dk_dir = tmp_path / ".dk"
        if dk_dir.exists():
            subprocess.run(["rm", "-rf", str(dk_dir)], check=True)
        runner.invoke(app, ["init", "test-project", "--ai", agent, "--profile", "full", "--no-git", "--force"])

        asset = dk_dir / "dk-blk.png"
        assert asset.is_file(), f"Missing .dk/dk-blk.png for agent {agent}"
        assert asset.read_bytes()[:8] == PNG_MAGIC, f"Not a PNG for agent {agent}"


def test_init_claude_installs_dk_blk_png(tmp_path, monkeypatch):
    """Claude integration also drops the brand asset at .claude/dk-blk.png."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    asset = tmp_path / ".claude" / "dk-blk.png"
    assert asset.is_file()
    assert asset.read_bytes()[:8] == PNG_MAGIC


def test_init_non_claude_skips_claude_avatar(tmp_path, monkeypatch):
    """Agents other than Claude don't scaffold the .claude/ avatar."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "gemini", "--profile", "full", "--no-git"])

    assert not (tmp_path / ".claude" / "dk-blk.png").exists()


def test_init_installs_attribution_memory(tmp_path, monkeypatch):
    """Attribution rule file lands at .dk/memory/attribution.md with required literals."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    attribution = tmp_path / ".dk" / "memory" / "attribution.md"
    assert attribution.is_file()
    content = attribution.read_text()
    assert "Buy the ticket. Take the ride." in content
    assert "Co-Authored-By: Dkify <dkify@datakinetic.com>" in content
    assert "Dkify by Data Kinetic <dkify@datakinetic.com>" in content


def test_init_principles_points_at_the_attribution_rule(tmp_path, monkeypatch):
    """Principles §6 points at attribution.md rather than restating it (#434): a seeded copy
    of the rule could never follow `attribution:` when it changed."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    principles = (tmp_path / ".dk" / "memory" / "principles.md").read_text()
    assert "Authorship: follow `.dk/memory/attribution.md`" in principles
    assert "Co-Authored-By: Dkify" not in principles


def test_init_dk_sweep_defers_to_the_attribution_rule(tmp_path, monkeypatch):
    """Rendered dk-sweep skill carries no hardcoded trailer — neither Claude's nor Dkify's.
    Sub-agents take author and trailer from attribution.md, which follows the project's
    `attribution:` setting (#434)."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    sweep = _command_text(tmp_path, "dk-sweep")
    assert "Co-Authored-By: Claude" not in sweep
    assert "Co-Authored-By: Dkify" not in sweep
    assert "dkify@datakinetic.com" not in sweep
    assert ".dk/memory/attribution.md" in sweep

    # And nowhere in the rendered skill either — the trailer moved into the bundle, it did
    # not come back as a Claude one.
    rendered = (tmp_path / ".claude" / "skills" / "dk-sweep" / "SKILL.md").read_text()
    assert "Co-Authored-By: Claude" not in rendered


def test_init_installs_mesh_memory_file(tmp_path, monkeypatch):
    """mesh.md is installed to .dk/memory/ as part of SCAFFOLD_TO_MEMORY."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    mesh_md = tmp_path / ".dk" / "memory" / "mesh.md"
    assert mesh_md.is_file()
    content = mesh_md.read_text()
    assert "data-kinetic-projects/dk-mesh-coordinator" in content
    assert "on-gh-default" in content


def test_init_installs_mesh_scripts(tmp_path, monkeypatch):
    """mesh-status-brief.sh and mesh-git-sync.sh are installed to .dk/scripts/bash/."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    scripts_dir = tmp_path / ".dk" / "scripts" / "bash"
    brief = scripts_dir / "mesh-status-brief.sh"
    sync = scripts_dir / "mesh-git-sync.sh"
    assert brief.is_file()
    assert sync.is_file()
    # Must be executable
    assert brief.stat().st_mode & stat.S_IEXEC
    assert sync.stat().st_mode & stat.S_IEXEC


def test_init_default_mesh_config_is_off(tmp_path, monkeypatch):
    """By default, new projects have mesh.mode = 'off' — opt-in only."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "my-app", "--ai", "claude", "--profile", "full", "--no-git"])

    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "mesh" in config
    assert config["mesh"]["mode"] == "off"
    assert config["mesh"]["tag"] == "default"
    assert config["mesh"]["session_start_hook"] is False
    assert config["mesh"]["stale_days"] == 7


def test_init_seeds_dormant_telemetry_block(tmp_path, monkeypatch):
    """New projects are born with the documented dormant `telemetry:` consent block.

    The block lives in the init scaffold so a fresh project is `upgrade --check`-clean —
    `upgrade` backfills it only for projects that predate it. Dormant means dormant:
    `enabled: false`, no `org_id`, both sinks off — nothing egresses until `enable`.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "my-app", "--ai", "claude", "--profile", "full", "--no-git"])

    telemetry = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())["telemetry"]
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


def test_interactive_prompt_names_the_configured_default_remote_not_one_org(tmp_path, monkeypatch):
    """The on-gh-default prompt line describes `mesh.default_remote`, not a hardcoded repo.

    It used to read `clone of data-kinetic-projects/dk-mesh-coordinator` — one organisation's
    private repository, quoted at every user of the tool. `mesh.py` had already turned that
    remote into data; a prompt still quoting the literal points anyone who overrode it at the
    wrong repository, and goes stale the day the shipped default moves.
    """
    from dkify.mesh import DEFAULT_GH_REMOTE

    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    result = runner.invoke(
        app,
        ["init", "my-app", "--ai", "claude", "--profile", "full", "--no-git", "--interactive",
         "--mesh-default-remote", "https://example.invalid/team/coordinator.git"],
        # Every step's default (the `dkify configure` walk), then no packs.
        input="\n" * 16 + "none\n",
    )
    assert "configured default remote" in result.output
    assert "https://example.invalid/team/coordinator.git" in result.output
    # The shipped value is still named, so "what do I get if I change nothing" is answerable.
    assert DEFAULT_GH_REMOTE in result.output


def test_init_writes_every_key_mesh_config_reads(tmp_path, monkeypatch):
    """The scaffolded `mesh:` block spells out default_remote / read_only / handoff_expiry_days.

    `mesh_config()` defaults all three, so omitting them changed no behaviour — which is exactly
    why they went unnoticed: the only way to learn a key existed was to read dkify's source.
    `.dk/config.yaml` is the file people edit, so every key the code reads is written into it.

    The written values must equal the defaults `mesh_config()` applies, or the file would
    advertise one default while the code applied another.
    """
    from dkify.mesh import DEFAULT_HANDOFF_EXPIRY_DAYS, mesh_config

    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "my-app", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive"])

    mesh = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())["mesh"]
    # Null, not the shipped URL: null means "track whatever this dkify ships".
    assert mesh["default_remote"] is None
    assert mesh["read_only"] is False
    assert mesh["handoff_expiry_days"] == DEFAULT_HANDOFF_EXPIRY_DAYS

    resolved = mesh_config(tmp_path)
    assert resolved["read_only"] is False
    assert resolved["handoff_expiry_days"] == DEFAULT_HANDOFF_EXPIRY_DAYS


def test_init_mesh_key_flags_land_in_the_config(tmp_path, monkeypatch):
    """--mesh-default-remote / --mesh-read-only / --mesh-handoff-expiry-days are honoured."""
    from dkify.mesh import mesh_config

    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, [
        "init", "my-app", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive",
        "--mesh-default-remote", "https://example.invalid/team/coordinator.git",
        "--mesh-read-only",
        "--mesh-handoff-expiry-days", "7",
    ])
    mesh = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())["mesh"]
    assert mesh["default_remote"] == "https://example.invalid/team/coordinator.git"
    assert mesh["read_only"] is True
    assert mesh["handoff_expiry_days"] == 7
    # And the resolver agrees — a project's own default_remote beats the shipped one.
    assert mesh_config(tmp_path)["default_remote"] == "https://example.invalid/team/coordinator.git"


def test_read_only_is_a_flag_not_a_fifth_mesh_mode(tmp_path, monkeypatch):
    """`--mesh-read-only` composes with a mode; it is not itself a mesh mode.

    Read-only was deliberately kept orthogonal to mode. As a fifth mode, every mode comparison
    in the codebase would have grown an "…or the read-only variant" arm, and `mesh enroll` would
    have had to guess which mode to restore.
    """
    from dkify.scaffold.init import VALID_MESH_MODES

    assert "on-sqlite" in VALID_MESH_MODES
    assert "on-git" in VALID_MESH_MODES
    assert "on-http" in VALID_MESH_MODES
    # Read-only is still a flag, not a mode.
    assert "read-only" not in VALID_MESH_MODES
    assert "on-local" in VALID_MESH_MODES

    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, [
        "init", "my-app", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive",
        "--mesh-mode", "on-local", "--mesh-read-only",
    ])
    mesh = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())["mesh"]
    assert mesh["mode"] == "on-local"
    assert mesh["read_only"] is True


def test_init_accepts_mesh_mode_flag(tmp_path, monkeypatch):
    """--mesh-mode on-local writes the right config block."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, [
        "init", "my-app", "--ai", "claude", "--profile", "full", "--no-git",
        "--no-interactive", "--mesh-mode", "on-local", "--mesh-tag", "tumeke",
    ])
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["mesh"]["mode"] == "on-local"
    assert config["mesh"]["tag"] == "tumeke"


def test_init_gh_custom_requires_remote(tmp_path, monkeypatch):
    """--mesh-mode on-gh-custom without --mesh-remote fails."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    result = runner.invoke(app, [
        "init", "my-app", "--ai", "claude", "--profile", "full", "--no-git",
        "--no-interactive", "--mesh-mode", "on-gh-custom",
    ])
    assert result.exit_code != 0
    assert "mesh-remote" in result.output.lower()


def test_init_installs_dk_mesh_skill(tmp_path, monkeypatch):
    """dk-mesh slash command / skill is generated for Claude."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    skill = tmp_path / ".claude" / "skills" / "dk-mesh" / "SKILL.md"
    assert skill.is_file()
    assert "dkify mesh" in skill.read_text()


def test_init_no_session_start_hook_when_mesh_flag_false(tmp_path, monkeypatch):
    """Default init leaves mesh.session_start_hook=false, so no mesh SessionStart entry.

    Note: distributor=on by default does inject its own SessionStart hook; this
    test asserts only that the *mesh* hook is absent when mesh is off.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, [
        "init", "test-project", "--ai", "claude", "--profile", "full", "--no-git",
        "--no-interactive", "--distributor", "off",
    ])

    import json
    settings = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    # SessionStart itself is now unconditional — session-name.sh writes the lineage ledger
    # and derives the naming prefix, neither of which has anything to do with the mesh. So
    # this asserts what its docstring always said it asserted: no *mesh* entry.
    commands = [
        hook["command"]
        for entry in settings["hooks"].get("SessionStart", [])
        for hook in entry["hooks"]
    ]
    assert not any("mesh-status-brief.sh" in c for c in commands), commands
    assert any("session-name.sh" in c for c in commands), commands
    # PreToolUse still present (regression: abf2a62)
    assert "PreToolUse" in settings["hooks"]


def test_session_start_hook_added_when_mesh_enabled(tmp_path, monkeypatch):
    """If mesh.session_start_hook=true, scaffold_extras adds the nested hook entry."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, [
        "init", "test-project", "--ai", "claude", "--profile", "full", "--no-git",
        "--no-interactive", "--mesh-mode", "on-local",
    ])

    # Manually flip the hook flag (simulating `dkify mesh enroll`) and re-scaffold
    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["mesh"]["session_start_hook"] = True
    config_path.write_text(yaml.dump(config, default_flow_style=False, sort_keys=False))

    from dkify.agents.claude import ClaudeIntegration
    ClaudeIntegration().scaffold_extras(tmp_path)

    import json
    settings = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    assert "SessionStart" in settings["hooks"]
    # The mesh entry is appended after the unconditional session-name entry, so find it by
    # its command rather than by position — the index was never the thing under test.
    entry = next(
        e
        for e in settings["hooks"]["SessionStart"]
        if any("mesh-status-brief.sh" in h["command"] for h in e["hooks"])
    )
    # Nested-hooks schema (not flat)
    assert "hooks" in entry
    assert "command" not in entry
    assert entry["hooks"][0]["type"] == "command"
    assert "mesh-status-brief.sh" in entry["hooks"][0]["command"]
