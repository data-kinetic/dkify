"""Global remote MCP target catalog for Claude Code/Desktop, Codex and Goose.

Project MCP scaffold adapters use different paths, transport shapes, credential and
ownership rules. Keep these remote entries until an equivalent shared interface
exists. [NOLOG]
"""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

GLADYS_URL = "https://gladys.datakinetic.com/mcp"

Kind = Literal["http", "bridge", "cli"]


@dataclass(frozen=True)
class Harness:
    key: str
    label: str
    kind: Kind
    path: Callable[[], Path] | None = None
    render: Callable[[str, str, str], str] = field(default=lambda n, u, t: "")
    note: str = ""
    # True only when render never embeds the token; connect may print it by default.
    secretless: bool = False


def _home() -> Path:
    return Path.home()


def _json_bridge(name: str, url: str, token: str) -> str:
    """Place the Desktop secret in env, never in process arguments. [NOLOG]"""
    return json.dumps(
        {
            "mcpServers": {
                name: {
                    "command": "npx",
                    "args": ["-y", "mcp-remote", url, "--header",
                             "Authorization: Bearer ${DKIFY_MCP_TOKEN}"],
                    "env": {"DKIFY_MCP_TOKEN": token},
                }
            }
        },
        indent=2,
    )


def _goose(name: str, url: str, token: str) -> str:
    return (
        f"extensions:\n"
        f"  {name}:\n"
        f"    enabled: true\n"
        f"    name: {name}\n"
        f"    type: streamable_http\n"
        f"    uri: {url}\n"
        f"    headers:\n"
        f"      Authorization: Bearer {token}\n"
        f"    timeout: 300\n"
    )


def _codex(name: str, url: str, token: str) -> str:
    return (
        f"[mcp_servers.{name}]\n"
        f'url = "{url}"\n\n'
        f"[mcp_servers.{name}.http_headers]\n"
        f'Authorization = "Bearer {token}"\n'
    )


def _claude_code(name: str, url: str, _token: str) -> str:
    """Fetch the selected credential at command execution, never render its value."""
    return (
        f"claude mcp add --transport http {shlex.quote(name)} {shlex.quote(url)} \\\n"
        f'  --header "Authorization: Bearer $(dkify auth token)"'
    )


def render_config(target: Harness, name: str, url: str, token: str, *, profile: str = "default") -> str:
    """Render the selected credential profile, including secretless commands. [NOLOG]"""
    block = target.render(name, url, token)
    if target.key == "claude-code" and profile != "default":
        block = block.replace("$(dkify auth token)",
                              f"$(dkify auth token --profile {shlex.quote(profile)})")
    return block


HARNESSES: dict[str, Harness] = {
    "claude-code": Harness(
        "claude-code", "Claude Code", "cli", None, _claude_code,
        "Run the command. Use --scope user for every project; never --scope project, "
        "which writes the token into a committed .mcp.json.",
        secretless=True,
    ),
    "claude-desktop": Harness(
        "claude-desktop", "Claude Desktop", "bridge",
        lambda: _home() / "Library/Application Support/Claude/claude_desktop_config.json",
        _json_bridge,
        "Quit fully (Cmd-Q) and reopen — the file is read only at launch, and closing the "
        "window is not a quit.",
    ),
    "goose": Harness(
        "goose", "Goose", "http", lambda: _home() / ".config/goose/config.yaml", _goose,
        "type must be streamable_http; sse is a different transport and fails as a hang.",
    ),
    "codex": Harness(
        "codex", "Codex CLI", "http", lambda: _home() / ".codex/config.toml", _codex,
        "mcp_servers with an underscore, in TOML — not the camelCase JSON key other "
        "clients use.",
    ),
}


def resolve(name: str) -> Harness | None:
    return HARNESSES.get(name.strip().lower())


def detect() -> list[Harness]:
    """Supported clients this machine shows evidence of, most specific first."""
    seen: list[Harness] = []
    for target in HARNESSES.values():
        if target.path is None:
            continue
        try:
            path = target.path()
        except Exception:  # pragma: no cover - a HOME that cannot be resolved
            continue
        if path.exists() or path.parent.exists():
            seen.append(target)
    return seen
