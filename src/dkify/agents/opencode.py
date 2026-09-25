"""opencode integration — generates Markdown commands at .opencode/commands/<name>.md.

opencode (https://opencode.ai) is a terminal/IDE AI agent that reads custom
slash commands from `.opencode/commands/*.md` (markdown with YAML frontmatter)
and a project context file at `AGENTS.md` (a community convention shared with
Codex, Cursor, Aider, and others). Project config lives at `opencode.json` (or
`opencode.jsonc`) with the JSON Schema published at
https://opencode.ai/config.json.

Notable shared conventions with Claude Code:
- `$ARGUMENTS` argument placeholder
- `!`<cmd>`` for bash output injection
- `@<path>` for file references

Differences from Claude:
- Flat filename-as-command layout (`.opencode/commands/dk-specify.md`)
  instead of nested `<dir>/SKILL.md`
- No native hook surface (no PreToolUse / SessionStart equivalent today)
- Project config is JSON, not separate settings.json + skills tree
"""

from __future__ import annotations

import json
from pathlib import Path

from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, InvocationSpec, Tier
from typing import ClassVar

from dkify.agents.base import command_body, AgentIntegration

OPENCODE_CONFIG_SCHEMA = "https://opencode.ai/config.json"


class OpenCodeIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "opencode"

    @property
    def args_placeholder(self) -> str:
        return "$ARGUMENTS"

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".opencode" / "commands"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / f"{command_name}.md"

    def context_file_path(self, project_root: Path) -> Path:
        # Community-standard AGENTS.md (also used by Codex, Cursor, Aider).
        return project_root / "AGENTS.md"


    # UNVERIFIED: opencode is not installed on the machine this was written on, so its
    # flags come from documentation rather than from `--help`. Tier C until someone runs
    # the conformance suite against a real binary — the emitter is unaffected and still
    # writes its command files.
    capabilities: ClassVar[Capabilities] = Capabilities(
        tier=Tier.C,
        headless=False,
        mcp=True,
    )

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        # opencode shares Claude's $ARGUMENTS / !`cmd` / @file conventions, so
        # the canonical template body needs no rewriting.
        return f"""---
description: {description}
---

{body}
"""

    def extras_inputs(self) -> tuple[str, ...]:
        return ("opencode.json", "opencode.jsonc")

    def scaffold_extras(self, project_root: Path) -> list[str]:
        """Write a minimal opencode.json so AGENTS.md and the dk memory files
        get auto-loaded as instructions on every session.

        Skipped if the user already has an opencode.json — opencode supports
        both `opencode.json` and `opencode.jsonc`, and we don't want to
        clobber project-specific config.
        """
        created: list[str] = []
        config_path = project_root / "opencode.json"
        jsonc_path = project_root / "opencode.jsonc"
        if config_path.exists() or jsonc_path.exists():
            return created

        config = {
            "$schema": OPENCODE_CONFIG_SCHEMA,
            "instructions": [
                "AGENTS.md",
                ".dk/memory/principles.md",
                ".dk/memory/tags.md",
                ".dk/memory/attribution.md",
            ],
        }
        config_path.write_text(json.dumps(config, indent=2) + "\n")
        created.append(str(config_path.relative_to(project_root)))
        return created

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / "opencode.json"

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge servers into opencode.json's `mcp` block (remote type).

        If the user keeps config as opencode.jsonc (comments → not safely
        JSON-parseable), skip rather than create a competing opencode.json;
        plane.md documents the manual block for that case.
        """
        from dkify.agents.base import _rel, merge_json_mcp

        if (project_root / "opencode.jsonc").exists() and not (
            project_root / "opencode.json"
        ).exists():
            return []
        # opencode spells a stdio server `local`, and takes the command and its arguments as
        # one list rather than a command plus args.
        shaped = {}
        for n, s in servers.items():
            if s.get("transport") == "stdio":
                entry = {
                    "type": "local",
                    "command": [_rel(s["command"], project_root), *s.get("args", [])],
                    "enabled": True,
                }
                if s.get("env"):
                    entry["environment"] = s["env"]
            else:
                entry = {"type": "remote", "url": s["url"], "enabled": True}
            shaped[n] = entry
        path = project_root / "opencode.json"
        if merge_json_mcp(path, "mcp", shaped):
            return [str(path.relative_to(project_root))]
        return []
