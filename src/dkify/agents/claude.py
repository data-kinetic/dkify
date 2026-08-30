"""Claude Code integration — generates SKILL.md files in .claude/skills/."""

import copy
import json
import shutil
import stat
from pathlib import Path

import yaml

from dkify.agents.base import command_body, AgentIntegration

MESH_SESSION_START_HOOK = {
    "matcher": ".*",
    "hooks": [
        {
            "type": "command",
            "command": "bash .dk/scripts/bash/mesh-status-brief.sh",
        }
    ],
}

DISTRIBUTOR_SESSION_START_HOOK = {
    "matcher": ".*",
    "hooks": [
        {
            "type": "command",
            "command": "bash .dk/scripts/bash/distributor-status-brief.sh",
        }
    ],
}


def _build_claude_settings(project_root: Path) -> dict:
    """Build settings dict, conditionally adding mesh + distributor SessionStart hooks."""
    settings = copy.deepcopy(CLAUDE_SETTINGS)
    config_path = project_root / ".dk" / "config.yaml"
    if config_path.exists():
        try:
            cfg = yaml.safe_load(config_path.read_text()) or {}
        except yaml.YAMLError:
            cfg = {}
        mesh_cfg = cfg.get("mesh") or {}
        if mesh_cfg.get("session_start_hook"):
            settings.setdefault("hooks", {}).setdefault("SessionStart", []).append(
                copy.deepcopy(MESH_SESSION_START_HOOK)
            )
        distributor_cfg = cfg.get("distributor") or {}
        if distributor_cfg.get("session_start_hook"):
            settings.setdefault("hooks", {}).setdefault("SessionStart", []).append(
                copy.deepcopy(DISTRIBUTOR_SESSION_START_HOOK)
            )
    return settings

PLAN_BEFORE_EDIT_HOOK = """\
#!/usr/bin/env bash
set -euo pipefail

# Consume stdin (tool input JSON) to avoid broken pipe
cat > /dev/null

# Check for plan files in common locations
plan_found=false

# .dk/specs/*/plan.md — feature-driven spec plans
for f in .dk/specs/*/plan.md; do
  [ -f "$f" ] && plan_found=true && break
done

# .dk/plans/*.md — ad-hoc plans (excluding the README)
if [ "$plan_found" != true ]; then
  for f in .dk/plans/*.md; do
    [ -f "$f" ] && [ "$(basename "$f")" != "README.md" ] && plan_found=true && break
  done
fi

# .dk/bugs/*/report.md — bug-fix investigations (carve-out)
if [ "$plan_found" != true ]; then
  for f in .dk/bugs/*/report.md; do
    [ -f "$f" ] && plan_found=true && break
  done
fi

# .claude/plans/ — Claude Code plan mode files
if [ "$plan_found" != true ] && [ -d ".claude/plans" ] && [ "$(ls -A .claude/plans/ 2>/dev/null)" ]; then
  plan_found=true
fi

# todo.md / TODO.md at project root — lightweight fallback
if [ "$plan_found" != true ] && { [ -f "todo.md" ] || [ -f "TODO.md" ]; }; then
  plan_found=true
fi

# *.plan.md at project root — ad-hoc fallback
if [ "$plan_found" != true ]; then
  for f in *.plan.md; do
    [ -f "$f" ] && plan_found=true && break
  done
fi

if [ "$plan_found" = true ]; then
  exit 0
fi

echo "BLOCKED: No plan file found. Write a plan before editing code." >&2
echo "Preferred locations (under .dk/, keeps root clean):" >&2
echo "  .dk/specs/<feature>/plan.md    (feature work)" >&2
echo "  .dk/plans/<topic>.md           (ad-hoc work)" >&2
echo "  .dk/bugs/<desc>/report.md      (bug investigations)" >&2
echo "Also accepted: .claude/plans/*, todo.md, *.plan.md" >&2
exit 1
"""

CLAUDE_SETTINGS = {
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Edit|Write",
                "hooks": [
                    {
                        "type": "command",
                        "command": "bash .claude/hooks/plan-before-edit.sh",
                    }
                ],
            }
        ]
    }
}


class ClaudeIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "claude"

    @property
    def args_placeholder(self) -> str:
        return "$ARGUMENTS"

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".claude" / "skills"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / command_name / "SKILL.md"

    def context_file_path(self, project_root: Path) -> Path:
        return project_root / "CLAUDE.md"

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        return f"""---
description: {description}
---

{body}
"""

    def scaffold_extras(self, project_root: Path) -> list[str]:
        """Generate Claude-specific hook, skill, and settings files."""
        created = []

        # .claude/settings.json — hook configuration (mesh SessionStart is conditional)
        settings_path = project_root / ".claude" / "settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps(_build_claude_settings(project_root), indent=2) + "\n")
        created.append(str(settings_path.relative_to(project_root)))

        # .claude/hooks/plan-before-edit.sh — enforce plan-before-code
        hook_path = project_root / ".claude" / "hooks" / "plan-before-edit.sh"
        hook_path.parent.mkdir(parents=True, exist_ok=True)
        hook_path.write_text(PLAN_BEFORE_EDIT_HOOK)
        hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC)
        created.append(str(hook_path.relative_to(project_root)))

        # `.claude/skills/lessons-learned/SKILL.md` used to be written here. It is now rendered
        # for EVERY agent from `base.SHARED_SKILLS` through the ordinary command path — it was
        # never a Claude capability, it was a dk capability that only Claude could see.

        # .claude/dk-blk.png — Dkify brand asset (also installed agent-agnostic at .dk/dk-blk.png)
        from dkify.scaffold.init import _find_templates_dir
        asset_src = _find_templates_dir() / "assets" / "dk-blk.png"
        if asset_src.exists():
            asset_dest = project_root / ".claude" / "dk-blk.png"
            asset_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(asset_src, asset_dest)
            created.append(str(asset_dest.relative_to(project_root)))

        return created

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / ".mcp.json"

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge servers into project-root .mcp.json (Claude Code project scope).
        Separate file from settings.json, so independent of the merge there.
        """
        from dkify.agents.base import _rel, merge_json_mcp

        # `type` is the transport for both kinds; a stdio server carries command/args/env
        # instead of a url. The command stays RELATIVE — Claude Code runs with the project root
        # as its working directory, and a relative path is the one that survives a clone.
        shaped = {}
        for n, s in servers.items():
            if s.get("transport") == "stdio":
                entry = {"type": "stdio", "command": _rel(s["command"], project_root)}
                if s.get("args"):
                    entry["args"] = s["args"]
                if s.get("env"):
                    entry["env"] = s["env"]
            else:
                entry = {"type": s["transport"], "url": s["url"]}
            shaped[n] = entry
        path = project_root / ".mcp.json"
        if merge_json_mcp(path, "mcpServers", shaped):
            return [str(path.relative_to(project_root))]
        return []
