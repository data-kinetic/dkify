"""Where each agent harness keeps its MCP servers, and in what shape.

ONE TABLE, because the shapes genuinely differ and the differences are the whole problem.
Windsurf wants `serverUrl` where everyone else wants `url`; Codex wants `mcp_servers` in
TOML where everyone else wants `mcpServers` in JSON; Zed calls them `context_servers` and
launches a command rather than opening a URL. Every one of those mistakes fails the same
way — the harness ignores the entry and shows no error at all, so the server simply is not
there and nothing says why.

A person hand-editing config hits that once per harness. A table hits it never.

`kind` says how the entry is written, not what it means:

  * `http`      — the harness speaks streamable HTTP natively. A URL and headers.
  * `bridge`    — the harness launches a stdio command, so a remote server goes through
                  `mcp-remote`. The token goes in `env` rather than `args` because
                  arguments are visible in `ps` to every other process on the machine.
  * `cli`       — the harness owns its own config; we hand back a command to run.
  * `prompted`  — the harness can ask for the secret itself and keep it out of the file.
                  Strictly better than the others and used where offered.
"""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

GLADYS_URL = "https://gladys.datakinetic.com/mcp"

Kind = Literal["http", "bridge", "cli", "prompted"]


@dataclass(frozen=True)
class Harness:
    key: str
    label: str
    kind: Kind
    #: Where the config lives. `None` means the harness is configured by command.
    path: Callable[[], Path] | None = None
    #: Renders the entry. Takes (name, url, token); returns text to write or print.
    render: Callable[[str, str, str], str] = field(default=lambda n, u, t: "")
    #: How to merge into an existing file, when we can do it safely.
    note: str = ""
    #: True when `render` never embeds the token, so its output is safe to show.
    #: Only two shapes manage it: a command line that can call `dkify auth token`, and
    #: a config format that prompts for the secret itself.
    secretless: bool = False


def _home() -> Path:
    return Path.home()


# ── renderers ────────────────────────────────────────────────────────────────


def _json_http(key_url: str = "url", root: str = "mcpServers") -> Callable[[str, str, str], str]:
    def render(name: str, url: str, token: str) -> str:
        return json.dumps(
            {root: {name: {key_url: url, "headers": {"Authorization": f"Bearer {token}"}}}},
            indent=2,
        )

    return render


def _json_bridge(root: str = "mcpServers", env_name: str = "DKIFY_MCP_TOKEN") -> Callable[[str, str, str], str]:
    def render(name: str, url: str, token: str) -> str:
        return json.dumps(
            {
                root: {
                    name: {
                        "command": "npx",
                        "args": ["-y", "mcp-remote", url, "--header",
                                 f"Authorization: Bearer ${{{env_name}}}"],
                        "env": {env_name: token},
                    }
                }
            },
            indent=2,
        )

    return render


def _vscode(name: str, url: str, _token: str) -> str:
    """VS Code can prompt for the secret and keep it in the OS keychain.

    The only harness here whose config file is safe to commit, so the token is
    deliberately NOT interpolated — passing it would throw that away.
    """
    return json.dumps(
        {
            "inputs": [
                {
                    "id": f"{name}-token",
                    "type": "promptString",
                    "description": f"{name} bearer token (dkify auth token)",
                    "password": True,
                }
            ],
            "servers": {
                name: {
                    "type": "http",
                    "url": url,
                    "headers": {"Authorization": f"Bearer ${{input:{name}-token}}"},
                }
            },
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


def _continue_yaml(name: str, url: str, token: str) -> str:
    return (
        f"mcpServers:\n"
        f"  - name: {name}\n"
        f"    type: streamable-http\n"
        f"    url: {url}\n"
        f"    requestOptions:\n"
        f"      headers:\n"
        f"        Authorization: Bearer {token}\n"
    )


def _claude_code(name: str, url: str, _token: str) -> str:
    """Substitutes the token by COMMAND, never by value.

    A command line is the one shape that can fetch the secret at run time instead of
    carrying it, and this is the output people paste into chat when something goes wrong.
    `$(dkify auth token)` is equally pasteable and leaks nothing.
    """
    return (
        f"claude mcp add --transport http {shlex.quote(name)} {shlex.quote(url)} \\\n"
        f'  --header "Authorization: Bearer $(dkify auth token)"'
    )


def render_config(target: Harness, name: str, url: str, token: str, *, profile: str = "default") -> str:
    """Render the selected credential profile, including secretless token commands. [NOLOG]"""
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
        _json_bridge(),
        "Quit fully (Cmd-Q) and reopen — the file is read only at launch, and closing the "
        "window is not a quit.",
    ),
    "cursor": Harness(
        "cursor", "Cursor", "http", lambda: _home() / ".cursor/mcp.json", _json_http(),
        "Toggle the server off and on in Settings -> MCP; Cursor caches the list.",
    ),
    "vscode": Harness(
        "vscode", "VS Code / Copilot", "prompted", lambda: Path(".vscode/mcp.json"), _vscode,
        "Prompts once and stores the token in the OS keychain, so this file carries no "
        "secret and is safe to commit. Agent mode only.",
        secretless=True,
    ),
    "goose": Harness(
        "goose", "Goose", "http", lambda: _home() / ".config/goose/config.yaml", _goose,
        "type must be streamable_http; sse is a different transport and fails as a hang.",
    ),
    "windsurf": Harness(
        "windsurf", "Windsurf", "http",
        lambda: _home() / ".codeium/windsurf/mcp_config.json",
        _json_http(key_url="serverUrl"),
        "The key is serverUrl, not url — Windsurf ignores an entry with the wrong key and "
        "shows no error. Press Refresh in the MCP panel.",
    ),
    "zed": Harness(
        "zed", "Zed", "bridge", lambda: _home() / ".config/zed/settings.json",
        _json_bridge(root="context_servers"),
        "Zed launches a command, so this goes through the mcp-remote bridge. Needs Node.",
    ),
    "cline": Harness(
        "cline", "Cline", "http", None, _json_http(),
        "Reach the file through the Configure MCP Servers button. Leave autoApprove empty.",
    ),
    "continue": Harness(
        "continue", "Continue", "http", lambda: _home() / ".continue/config.yaml",
        _continue_yaml, "Agent mode only. Continue reloads on save.",
    ),
    "jetbrains": Harness(
        "jetbrains", "JetBrains IDEs", "bridge", None, _json_bridge(),
        "Settings -> Tools -> AI Assistant -> MCP -> Add -> As JSON. If npx is not found, "
        "use an absolute path: JetBrains often does not inherit a shell-managed PATH.",
    ),
    "codex": Harness(
        "codex", "Codex CLI", "http", lambda: _home() / ".codex/config.toml", _codex,
        "mcp_servers with an underscore, in TOML — not the camelCase JSON key other "
        "harnesses use.",
    ),
}


def resolve(name: str) -> Harness | None:
    return HARNESSES.get(name.strip().lower())


def detect() -> list[Harness]:
    """Harnesses this machine shows evidence of, most specific first.

    Evidence is a config file or directory that already exists — never a guess from the
    operating system. Returning several is normal and honest; `connect` names what it
    found rather than silently choosing.
    """
    seen: list[Harness] = []
    for harness in HARNESSES.values():
        if harness.path is None:
            continue
        try:
            path = harness.path()
        except Exception:  # pragma: no cover - a HOME that cannot be resolved
            continue
        if path.exists() or path.parent.exists():
            seen.append(harness)
    return seen
