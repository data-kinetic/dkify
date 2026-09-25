"""Tests for agent integrations."""

from pathlib import Path

import yaml

from dkify.agents.claude import ClaudeIntegration
from dkify.agents.codex import CodexIntegration
from dkify.agents.gemini import GeminiIntegration
from dkify.agents.goose import GooseIntegration
from dkify.agents.qwen import QwenIntegration


def test_claude_render():
    integration = ClaudeIntegration()
    result = integration.render_command("dk-specify", "Generate a specification", "## Body\n\nContent here")
    assert result.startswith("---\n")
    assert 'name: "dk-specify"' in result
    assert 'description: "Generate a specification"' in result
    assert "## Body" in result
    assert "Content here" in result


def test_claude_paths():
    integration = ClaudeIntegration()
    root = Path("/tmp/project")
    assert integration.command_dir(root) == root / ".claude" / "skills"
    assert integration.command_path(root, "dk-specify") == root / ".claude" / "skills" / "dk-specify" / "SKILL.md"
    assert integration.context_file_path(root) == root / "AGENTS.md"   # #299


def test_codex_render():
    integration = CodexIntegration()
    result = integration.render_command("dk-plan", "Create a plan", "## Plan body")
    assert "---\n" in result
    assert 'name: "dk-plan"' in result
    assert 'description: "Create a plan"' in result


def test_codex_paths():
    integration = CodexIntegration()
    root = Path("/tmp/project")
    assert integration.command_path(root, "dk-plan") == root / ".codex" / "skills" / "dk-plan" / "SKILL.md"
    assert integration.context_file_path(root) == root / "AGENTS.md"


def test_gemini_render():
    integration = GeminiIntegration()
    result = integration.render_command(
        "dk-specify",
        "Generate a specification",
        "## Body\n\n$ARGUMENTS should be used",
    )
    assert "name = " in result
    assert "dk-specify" in result
    assert "{{args}}" in result
    assert "$ARGUMENTS" not in result


def test_gemini_paths():
    integration = GeminiIntegration()
    root = Path("/tmp/project")
    assert integration.command_path(root, "dk-specify") == root / ".gemini" / "commands" / "dk-specify.toml"
    assert integration.context_file_path(root) == root / "GEMINI.md"


def test_qwen_render():
    integration = QwenIntegration()
    result = integration.render_command(
        "dk-tasks",
        "Generate tasks",
        "## Tasks\n\n$ARGUMENTS here",
    )
    assert "{{args}}" in result
    assert "$ARGUMENTS" not in result


def test_qwen_paths():
    integration = QwenIntegration()
    root = Path("/tmp/project")
    assert integration.command_path(root, "dk-tasks") == root / ".qwen" / "commands" / "dk-tasks.toml"
    assert integration.context_file_path(root) == root / "QWEN.md"


def test_goose_render():
    integration = GooseIntegration()
    result = integration.render_command(
        "dk-specify",
        "Generate a specification",
        "## Body\n\n$ARGUMENTS should be used",
    )
    # Renders a valid goose recipe (YAML) with the required fields.
    recipe = yaml.safe_load(result)
    assert recipe["title"] == "dk-specify"
    assert recipe["description"] == "Generate a specification"
    assert recipe["version"]
    # $ARGUMENTS -> Jinja {{ arguments }}, backed by an optional `arguments` param.
    assert "$ARGUMENTS" not in recipe["instructions"]
    assert "{% for c in arguments %}" in recipe["instructions"]
    assert "## Body" in recipe["instructions"]
    assert recipe["parameters"][0]["key"] == "arguments"
    assert recipe["parameters"][0]["requirement"] == "optional"
    assert recipe["parameters"][0]["default"] == ""
    assert recipe["prompt"].startswith("{% for c in arguments %}")
    assert recipe["prompt"].endswith("{% endfor %}")


def test_goose_paths():
    integration = GooseIntegration()
    root = Path("/tmp/project")
    assert integration.command_dir(root) == root / ".goose" / "recipes"
    assert integration.command_path(root, "dk-specify") == root / ".goose" / "recipes" / "dk-specify.yaml"
    assert integration.context_file_path(root) == root / ".goosehints"


def test_goose_mcp_extras(tmp_path):
    integration = GooseIntegration()
    created = integration.scaffold_mcp(
        tmp_path, {"hubspot": {"transport": "http", "url": "https://mcp.hubspot.com/mcp"}}
    )
    assert created == [".goose/extensions.yaml"]
    data = yaml.safe_load((tmp_path / ".goose" / "extensions.yaml").read_text())
    ext = data["extensions"]["hubspot"]
    assert ext["type"] == "streamable_http"
    assert ext["uri"] == "https://mcp.hubspot.com/mcp"
    # Idempotent / merge-aware: a second call adds nothing.
    assert integration.scaffold_mcp(tmp_path, {"hubspot": {"url": "https://mcp.hubspot.com/mcp"}}) == []


def test_context_rendering():
    integration = ClaudeIntegration()
    content = integration.render_context("my-project", ["claude", "gemini"])
    assert "my-project" in content
    assert "claude, gemini" in content
    assert "/dk-specify" in content
    assert "/dk-auto" in content
    assert "/dk-swarm" in content
    assert "/dk-debug" in content
