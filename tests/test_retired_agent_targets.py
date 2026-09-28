"""Three supported execution targets and safe retirement of released surfaces. [NOLOG]"""

import hashlib
import json
import subprocess

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf
from dkify.scaffold.retire_targets import retire
from dkify.runtime.invoke import integration_for
from dkify.agents.runtime import UnsupportedInvocation

runner = CliRunner()
# Repair logic on the rc1 fixture sits behind the pin guard; see conftest.editable_install.
pytestmark = pytest.mark.usefixtures("editable_install")


def test_runtime_rejects_retired_targets_but_keeps_dkd():
    for name in ("cursor", "gemini", "opencode", "qwen"):
        with pytest.raises(UnsupportedInvocation, match="unknown agent"):
            integration_for(name)
    assert integration_for("dkd") is not None


def _tree(root):
    return mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))


def _index(root):
    rows = subprocess.run(["git", "ls-files", "-s"], cwd=root, check=True,
                          capture_output=True).stdout
    return hashlib.sha256(rows).hexdigest()


def test_legacy_ai_has_a_working_comment_preserving_repair(rc1_project):
    path = rc1_project / ".dk/config.yaml"
    path.write_text("# project choice\n" + path.read_text())
    result = runner.invoke(app, ["config", "set", "ai", "[claude,codex,goose]"])
    assert result.exit_code == 0, result.output
    assert "# project choice" in path.read_text()
    assert "- claude" in path.read_text()
    assert "venv_path" in path.read_text()
    assert "gemini" not in path.read_text().split("ai:", 1)[1].split("\n\n", 1)[0]


def test_noninteractive_configure_repairs_legacy_ai(rc1_project):
    result = runner.invoke(app, ["configure", "--non-interactive", "ai=[claude,codex,goose]"])
    assert result.exit_code == 0, result.output
    from dkify.config import read_config

    assert read_config(rc1_project)["ai"] == ["claude", "codex", "goose"]
    assert "venv_path" in (rc1_project / ".dk/config.yaml").read_text()


@pytest.mark.parametrize("command", [
    ["config", "set", "ai", "[claude,codex,goose]"],
    ["configure", "--non-interactive", "ai=[claude,codex,goose]"],
])
def test_legacy_ai_repair_keeps_unrelated_schema_validation_atomic(rc1_project, command):
    path = rc1_project / ".dk/config.yaml"
    before = path.read_text().replace("branch_numbering: sequential",
                                      "branch_numbering: invalid-choice")
    path.write_text(before)
    result = runner.invoke(app, command)
    assert result.exit_code != 0, result.output
    assert "branch_numbering" in result.output
    assert path.read_text() == before


def test_interactive_configure_shows_legacy_names_and_requires_a_new_choice(rc1_project):
    from dkify import configure_steps as steps
    from dkify.configure_cli import _current

    defaults = _current(rc1_project)
    assert defaults["ai"] == ["claude", "codex", "cursor", "gemini", "goose", "opencode", "qwen"]

    class Prompter:
        def __init__(self):
            self.agent_prompts = []
            self.messages = []

        def ask(self, label, default):
            if label.startswith("agents"):
                self.agent_prompts.append(default)
                return default if len(self.agent_prompts) == 1 else "claude,codex,goose"
            return default

        def say(self, message):
            self.messages.append(message)

    prompt = Prompter()
    walk = steps.Walk(defaults, prompt, "configure", known_agents=("claude", "codex", "goose"))
    steps.step_agents(walk)
    assert prompt.agent_prompts[0] == "claude,codex,cursor,gemini,goose,opencode,qwen"
    assert len(prompt.agent_prompts) == 2
    assert walk.values["ai"] == ["claude", "codex", "goose"]


def test_all_retired_ai_blocks_before_writes_and_names_repair(rc1_project):
    path = rc1_project / ".dk/config.yaml"
    from dkify.config import read_config, write_config

    cfg = read_config(rc1_project)
    cfg["ai"] = ["gemini", "qwen"]
    write_config(rc1_project, cfg)
    before = _tree(rc1_project), _index(rc1_project)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1
    assert "config set ai" in check.output
    assert (_tree(rc1_project), _index(rc1_project)) == before
    apply = runner.invoke(app, ["upgrade"])
    assert apply.exit_code == 1
    assert (_tree(rc1_project), _index(rc1_project)) == before
    adopt = runner.invoke(app, ["upgrade", "--adopt"])
    assert adopt.exit_code == 1
    assert (_tree(rc1_project), _index(rc1_project)) == before


def test_adopt_with_mixed_legacy_targets_changes_only_manifest(rc1_project):
    cfg_before = (rc1_project / ".dk/config.yaml").read_bytes()
    command = rc1_project / ".gemini/commands/dk-plan.toml"
    before = command.read_bytes()
    result = runner.invoke(app, ["upgrade", "--adopt"])
    assert result.exit_code == 0, result.output
    assert (rc1_project / ".dk/config.yaml").read_bytes() == cfg_before
    assert command.read_bytes() == before


def test_force_does_not_delete_an_edited_retired_command(rc1_project):
    command = rc1_project / ".gemini/commands/dk-plan.toml"
    command.write_text(command.read_text() + "\n# user-owned note\n")
    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert command.is_file()
    assert "# user-owned note" in command.read_text()


@pytest.mark.parametrize("state", ["absent", "corrupt"])
def test_retired_pristine_and_edited_files_without_trusted_manifest(rc1_project, state):
    pristine = rc1_project / ".gemini/commands/dk-plan.toml"
    edited = rc1_project / ".qwen/commands/dk-plan.toml"
    edited.write_text(edited.read_text() + "\n# local edit\n")
    missing = mf.Manifest(state=state)
    before = _tree(rc1_project)
    removed, kept = retire(rc1_project, missing, dry=True)
    assert ".gemini/commands/dk-plan.toml" in removed
    assert ".qwen/commands/dk-plan.toml" in kept
    assert _tree(rc1_project) == before
    retire(rc1_project, missing, dry=False)
    assert not pristine.exists()
    assert edited.exists()


def test_retirement_keeps_symlinks_and_outside_marker_prose(rc1_project):
    context = rc1_project / "GEMINI.md"
    context.write_text("User introduction\n" + context.read_text() + "\nUser ending\n")
    command = rc1_project / ".gemini/commands/dk-plan.toml"
    command.unlink()
    command.symlink_to(rc1_project / "GEMINI.md")
    retire(rc1_project, mf.load(rc1_project), dry=False)
    assert command.is_symlink()
    assert context.read_text() == "User introduction\n\nUser ending\n"


@pytest.mark.parametrize("rel", ["GEMINI.md", "QWEN.md"])
def test_upgrade_keeps_edited_retired_context_block_in_check_and_apply(rc1_project, rel):
    context = rc1_project / rel
    original = b"Project introduction\n" + context.read_bytes().replace(
        b"<!-- dk:generated:end -->",
        b"Human edit inside generated block\n<!-- dk:generated:end -->",
        1,
    ) + b"\nProject ending\n"
    context.write_bytes(original)
    before = _tree(rc1_project), _index(rc1_project)

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert f"kept local retired-target file: {rel}" in check.output
    assert context.read_bytes() == original
    assert (_tree(rc1_project), _index(rc1_project)) == before

    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    assert f"kept local retired-target file: {rel}" in applied.output
    assert context.read_bytes() == original


@pytest.mark.parametrize("state", ["absent", "corrupt"])
def test_context_retirement_uses_pinned_block_bytes_without_manifest(rc1_project, state):
    pristine = rc1_project / "GEMINI.md"
    pristine.write_bytes(b"Project introduction\n" + pristine.read_bytes() + b"Project ending\n")
    edited = rc1_project / "QWEN.md"
    edited_bytes = edited.read_bytes().replace(
        b"<!-- dk:generated:end -->",
        b"Human edit inside generated block\n<!-- dk:generated:end -->",
        1,
    )
    edited.write_bytes(edited_bytes)
    missing = mf.Manifest(state=state)
    before = _tree(rc1_project)

    removed, kept = retire(rc1_project, missing, dry=True)
    assert "GEMINI.md" in removed
    assert "QWEN.md" in kept
    assert _tree(rc1_project) == before

    retire(rc1_project, missing, dry=False)
    assert pristine.read_bytes() == b"Project introduction\nProject ending\n"
    assert edited.read_bytes() == edited_bytes


def test_retirement_removes_only_known_mcp_contribution_from_mixed_json(rc1_project):
    path = rc1_project / ".gemini/settings.json"
    data = json.loads(path.read_text())
    data["mcpServers"]["mine"] = {"command": "my-mcp"}
    path.write_text(json.dumps(data, indent=2) + "\n")
    removed, kept = retire(rc1_project, mf.load(rc1_project), dry=False)
    assert ".gemini/settings.json" in removed
    assert ".gemini/settings.json" in kept
    assert json.loads(path.read_text()) == {"mcpServers": {"mine": {"command": "my-mcp"}}}


@pytest.mark.parametrize("rel", [
    ".cursor/mcp.json", ".gemini/settings.json", ".qwen/settings.json", "opencode.json",
])
def test_legacy_full_manifest_hash_cannot_delete_mixed_retired_json(rc1_project, rel):
    path = rc1_project / rel
    data = json.loads(path.read_text())
    server_key = "mcp" if rel == "opencode.json" else "mcpServers"
    data[server_key]["mine"] = {"command": "my-mcp"}
    data["projectSetting"] = "keep me"
    path.write_text(json.dumps(data, indent=2) + "\n")

    manifest = mf.load(rc1_project)
    agent = "opencode" if rel == "opencode.json" else rel.split("/")[0][1:]
    manifest.entries[rel] = mf.Entry(
        sha256=mf.sha256_file(path), cls="generated" if agent == "opencode" else "merge",
        source=f"{agent}:scaffold_extras", agent=agent, version="3.0.0rc1",
    )
    mf.save(rc1_project, manifest, dkify_version="3.0.0rc1")
    before = _tree(rc1_project), _index(rc1_project)

    would_remove, would_keep = retire(rc1_project, mf.load(rc1_project), dry=True)
    assert rel in would_remove
    assert rel in would_keep
    assert (_tree(rc1_project), _index(rc1_project)) == before

    removed, kept = retire(rc1_project, mf.load(rc1_project), dry=False)
    assert rel in removed
    assert rel in kept
    assert json.loads(path.read_text()) == {
        **({"$schema": data["$schema"]} if rel == "opencode.json" else {}),
        server_key: {"mine": {"command": "my-mcp"}},
        "projectSetting": "keep me",
    }


def test_retirement_keeps_a_user_changed_mcp_entry(rc1_project):
    path = rc1_project / ".gemini/settings.json"
    data = json.loads(path.read_text())
    data["mcpServers"]["dkify"]["command"] = "my-wrapper"
    path.write_text(json.dumps(data, indent=2) + "\n")
    before = path.read_bytes()
    manifest = mf.load(rc1_project)
    manifest.entries[".gemini/settings.json"] = mf.Entry(
        sha256=mf.sha256_file(path), cls="generated", source="gemini:scaffold_extras",
        agent="gemini", version="3.0.0rc1",
    )
    removed, kept = retire(rc1_project, manifest, dry=False)
    assert ".gemini/settings.json" not in removed
    assert ".gemini/settings.json" in kept
    assert path.read_bytes() == before


def test_pinned_pristine_retired_json_can_be_removed_without_manifest(rc1_project):
    rels = (".cursor/mcp.json", ".gemini/settings.json", ".qwen/settings.json", "opencode.json")
    missing = mf.Manifest(state="absent")
    removed, kept = retire(rc1_project, missing, dry=False)
    for rel in rels:
        assert rel in removed
        assert rel not in kept
        assert not (rc1_project / rel).exists()


def test_manifest_traversal_cannot_retire_a_file_outside_old_command_dir(tmp_path):
    (tmp_path / ".cursor/commands").mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("user data")
    rel = ".cursor/commands/../../outside.txt"
    manifest = mf.Manifest(entries={rel: mf.Entry(
        sha256=mf.sha256_file(outside), cls="generated", source="cursor:scaffold_extras",
        agent="cursor",
    )})
    removed, kept = retire(tmp_path, manifest, dry=False)
    assert rel not in removed
    assert outside.read_text() == "user data"


def test_disabled_legacy_reviewer_is_cleared_with_comments(rc1_project):
    path = rc1_project / ".dk/gates.yaml"
    path.write_text(path.read_text().replace("  # agent: codex", "  # keep reviewer note\n  agent: gemini"))
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1
    assert "reviewer.agent" in check.output
    assert "agent: gemini" in path.read_text()
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    assert "# keep reviewer note" in path.read_text()
    assert "agent: gemini" not in path.read_text()


def test_active_legacy_reviewer_blocks_upgrade(rc1_project):
    path = rc1_project / ".dk/gates.yaml"
    path.write_text(path.read_text().replace("  enabled: false", "  enabled: true")
                    .replace("  # agent: codex", "  agent: gemini"))
    before = _tree(rc1_project), _index(rc1_project)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "reviewer.agent" in result.output
    assert (_tree(rc1_project), _index(rc1_project)) == before


def test_retired_routing_candidate_blocks_upgrade(rc1_project):
    path = rc1_project / ".dk/routing.yaml"
    path.write_text("candidates:\n  - agent: gemini\n    alias: mid\n")
    before = _tree(rc1_project), _index(rc1_project)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "candidates[0].agent" in result.output
    assert (_tree(rc1_project), _index(rc1_project)) == before
