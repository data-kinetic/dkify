"""Codex integration — generates SKILL.md files in .codex/skills/ + AGENTS.md."""

from pathlib import Path

from dkify.agents.base import command_body, AgentIntegration


class CodexIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "codex"

    @property
    def args_placeholder(self) -> str:
        return "$ARGUMENTS"

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".codex" / "skills"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / command_name / "SKILL.md"

    def context_file_path(self, project_root: Path) -> Path:
        return project_root / "AGENTS.md"

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        return f"""---
description: {description}
---

{body}
"""

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / ".codex" / "config.toml"

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge servers into .codex/config.toml [mcp_servers.<name>].

        Codex has no native remote-MCP transport, so a remote HTTP server is
        bridged through the `mcp-remote` stdio shim (`npx -y mcp-remote <url>`).
        """
        # `tomllib` is stdlib from 3.11. This package declares `requires-python = ">=3.10"`,
        # so on 3.10 an unguarded import here raises ModuleNotFoundError — and only for a codex
        # project installing a pack that declares an MCP server, which is a narrow enough path
        # that nothing caught it. Either the floor or the import had to move; the import is the
        # cheaper of the two, since `tomli` is the same parser under its pre-stdlib name.
        try:
            import tomllib
        except ModuleNotFoundError:  # pragma: no cover — 3.10 only
            import tomli as tomllib

        import tomli_w

        path = project_root / ".codex" / "config.toml"
        data: dict = {}
        if path.exists():
            try:
                data = tomllib.loads(path.read_text())
            except (tomllib.TOMLDecodeError, ValueError):
                data = {}
        from dkify.agents.base import _rel

        table = data.setdefault("mcp_servers", {})
        changed = False
        for name, spec in servers.items():
            if name in table:
                continue
            if spec.get("transport") == "stdio":
                # A stdio server is already the shape codex speaks; bridging it through
                # `mcp-remote` (which exists to make a REMOTE server look local) would put an
                # HTTP shim in front of a local process for no reason.
                entry = {"command": _rel(spec["command"], project_root)}
                if spec.get("args"):
                    entry["args"] = spec["args"]
                if spec.get("env"):
                    entry["env"] = spec["env"]
            else:
                entry = {"command": "npx", "args": ["-y", "mcp-remote", spec["url"]]}
            table[name] = entry
            changed = True
        if changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(tomli_w.dumps(data))
            return [str(path.relative_to(project_root))]
        return []
