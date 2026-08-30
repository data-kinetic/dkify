"""MCP servers a pack launches itself (stdio), across all six agents.

Only remote HTTP servers were supported, so a pack whose integration is a local process — a
QuickBooks bridge, a database proxy, anything behind an OAuth flow that must run on the user's
machine — had no way to declare it. The deployment this was found in had hand-written a stdio
entry into its goose config, with an absolute path, which is exactly the shape that breaks on
the next machine.

The path handling is the interesting part and it differs by agent on purpose: every agent but
goose resolves a relative command against the project root, which is what survives a clone.
goose resolves against wherever the session started, so its entry must be absolute — and is
registered for rehoming so a move repairs it.
"""

import json
import subprocess
from pathlib import Path

import pytest
# Same version guard as the code under test (`integrations/codex.py`): `tomllib` is stdlib
# from 3.11, and this package supports 3.10. Missing it here meant the whole module failed to
# COLLECT on the floor — so the 3.10 job went red at import, before running a single
# assertion, on a repo whose source was already fixed. Found by the CI matrix on its first run,
# which is the entire reason the floor is in it.
try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover — 3.10 only
    import tomli as tomllib
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.agents.base import normalize_mcp_spec
from dkify.packs import _pack_mcp_servers

runner = CliRunner()

ALL_AGENTS = ("claude", "codex", "gemini", "qwen", "goose", "opencode")


def _pack_with_stdio(templates: Path) -> None:
    """Give the cf pack an inline stdio server and the launcher it names."""
    manifest_path = templates / "packs" / "cf" / "pack.yaml"
    data = yaml.safe_load(manifest_path.read_text())
    data["requires"]["mcp_servers"] = {
        "qbo-mcp": {
            "transport": "stdio",
            "command": "scripts/bash/qbo-mcp-launch.sh",
            "description": "QuickBooks Online MCP server (read-only by default)",
            "env": {"QBO_READ_ONLY": "true"},
            "args": ["--stdio"],
        }
    }
    manifest_path.write_text(yaml.dump(data, sort_keys=False))
    launcher = templates / "packs" / "cf" / "scripts" / "bash" / "qbo-mcp-launch.sh"
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text("#!/usr/bin/env bash\nexec qbo-mcp \"$@\"\n")


@pytest.fixture
def project(tmp_path, monkeypatch):
    import shutil

    templates = tmp_path / "templates-copy"
    shutil.copytree(
        Path(__file__).parent.parent / "templates",
        templates,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    _pack_with_stdio(templates)
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(templates))

    root = tmp_path / "proj"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--ai", ",".join(ALL_AGENTS), "--no-git", "--packs", "cf"]
    )
    assert result.exit_code == 0, result.output
    return root


# ---------- the normalizer ----------


def test_a_stdio_spec_normalizes_to_the_canonical_shape(tmp_path):
    got = normalize_mcp_spec(
        {"transport": "stdio", "command": "scripts/run.sh", "args": ["-x"], "env": {"A": "1"}},
        pack_root=tmp_path / ".dk" / "packs" / "cf",
    )
    assert got["transport"] == "stdio"
    assert got["command"].endswith("packs/cf/scripts/run.sh")
    assert got["args"] == ["-x"]
    assert got["env"] == {"A": "1"}


def test_a_command_alone_implies_stdio(tmp_path):
    assert normalize_mcp_spec({"command": "x.sh"})["transport"] == "stdio"


def test_an_absolute_command_is_left_alone(tmp_path):
    got = normalize_mcp_spec({"command": "/usr/local/bin/thing"}, pack_root=tmp_path)
    assert got["command"] == "/usr/local/bin/thing"


def test_an_http_spec_is_unchanged(tmp_path):
    got = normalize_mcp_spec({"transport": "http", "url": "https://example/mcp"})
    assert got == {"transport": "http", "description": "", "url": "https://example/mcp"}


def test_a_pack_gets_both_its_shared_and_its_own_servers(tmp_path):
    manifest = {
        "requires": {"mcp": ["hubspot"], "mcp_servers": {"mine": {"command": "run.sh"}}}
    }
    got = _pack_mcp_servers(manifest, tmp_path)
    assert set(got) == {"hubspot", "mine"}
    assert got["hubspot"]["transport"] == "http"
    assert got["mine"]["transport"] == "stdio"


# ---------- per-agent shaping ----------


def test_claude_gets_a_stdio_entry_with_a_relative_command(project):
    data = json.loads((project / ".mcp.json").read_text())
    entry = data["mcpServers"]["qbo-mcp"]
    assert entry["type"] == "stdio"
    assert not entry["command"].startswith("/"), entry["command"]
    assert entry["command"].endswith("scripts/bash/qbo-mcp-launch.sh")
    assert entry["args"] == ["--stdio"]
    assert entry["env"] == {"QBO_READ_ONLY": "true"}


def test_codex_does_not_bridge_a_local_process_through_mcp_remote(project):
    """`mcp-remote` exists to make a REMOTE server look local. Putting an HTTP shim in front
    of a process that is already local is pure overhead and one more thing to fail."""
    data = tomllib.loads((project / ".codex" / "config.toml").read_text())
    entry = data["mcp_servers"]["qbo-mcp"]
    assert "mcp-remote" not in json.dumps(entry)
    assert entry["command"].endswith("scripts/bash/qbo-mcp-launch.sh")


@pytest.mark.parametrize("agent,path", [("gemini", ".gemini"), ("qwen", ".qwen")])
def test_gemini_and_qwen_get_command_not_httpurl(project, agent, path):
    data = json.loads((project / path / "settings.json").read_text())
    entry = data["mcpServers"]["qbo-mcp"]
    assert "httpUrl" not in entry
    assert entry["command"].endswith("scripts/bash/qbo-mcp-launch.sh")
    assert entry["args"] == ["--stdio"]


def test_opencode_spells_it_local_with_the_command_as_a_list(project):
    data = json.loads((project / "opencode.json").read_text())
    entry = data["mcp"]["qbo-mcp"]
    assert entry["type"] == "local"
    assert isinstance(entry["command"], list)
    assert entry["command"][0].endswith("scripts/bash/qbo-mcp-launch.sh")
    assert entry["command"][1] == "--stdio"
    assert entry["environment"] == {"QBO_READ_ONLY": "true"}


def test_goose_gets_an_absolute_cmd(project):
    """goose resolves `cmd` against wherever the session started, not the project root."""
    data = yaml.safe_load((project / ".goose" / "extensions.yaml").read_text())
    entry = data["extensions"]["qbo-mcp"]
    assert entry["type"] == "stdio"
    assert entry["cmd"].startswith(str(project)), entry["cmd"]
    assert Path(entry["cmd"]).exists(), "the launcher it names must be on disk"
    assert entry["envs"] == {"QBO_READ_ONLY": "true"}


def test_the_goose_cmd_is_repaired_when_the_project_moves(project, monkeypatch):
    """The absolute path is only acceptable because something repairs it."""
    import shutil

    from dkify.scaffold.rehome import scan

    moved = project.parent / "moved"
    shutil.move(str(project), str(moved))
    monkeypatch.chdir(moved)

    assert any(s.rel == ".goose/extensions.yaml" for s in scan(moved))
    runner.invoke(app, ["upgrade"])

    data = yaml.safe_load((moved / ".goose" / "extensions.yaml").read_text())
    cmd = data["extensions"]["qbo-mcp"]["cmd"]
    assert cmd.startswith(str(moved))
    assert Path(cmd).exists()


# ---------- the launcher has to be there ----------


def test_the_launcher_the_server_names_is_installed(project):
    """The declaration is worthless if `pack add` does not carry the script.

    `scripts/` was missing from the copied-tree list, so a pack's launchers had never reached
    a project — a server entry pointing at a file that does not exist.
    """
    from dkify.packs import pack_dir

    assert (pack_dir(project, "cf") / "scripts" / "bash" / "qbo-mcp-launch.sh").is_file()


# ---------- merge safety, unchanged ----------


def test_a_second_pack_add_does_not_duplicate_or_replace(project):
    data = json.loads((project / ".mcp.json").read_text())
    data["mcpServers"]["qbo-mcp"]["command"] = "my/own/launcher.sh"
    data["mcpServers"]["mine"] = {"type": "stdio", "command": "x.sh"}
    (project / ".mcp.json").write_text(json.dumps(data, indent=2))

    runner.invoke(app, ["pack", "add", "cf"])

    after = json.loads((project / ".mcp.json").read_text())
    assert after["mcpServers"]["qbo-mcp"]["command"] == "my/own/launcher.sh"
    assert "mine" in after["mcpServers"]


def test_an_http_server_still_shapes_as_before(project):
    """cf declares hubspot too; the remote path must not have moved."""
    data = json.loads((project / ".mcp.json").read_text())
    if "hubspot" in data["mcpServers"]:
        assert data["mcpServers"]["hubspot"]["url"].startswith("https://")


@pytest.mark.parametrize("agent", ALL_AGENTS)
def test_every_agent_wired_the_server(project, agent):
    from dkify.agents import INTEGRATIONS

    path = INTEGRATIONS[agent]().mcp_config_path(project)
    assert path is not None and path.exists(), f"{agent} has no MCP config"
    assert "qbo-mcp" in path.read_text(), f"{agent} did not get the server"
