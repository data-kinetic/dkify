"""Qwen integration — generates TOML command files in .qwen/commands/."""

from pathlib import Path

import tomli_w

from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, InvocationSpec, Tier
from typing import ClassVar

from dkify.agents.base import command_body, AgentIntegration


class QwenIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "qwen"

    @property
    def args_placeholder(self) -> str:
        return "{{args}}"

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".qwen" / "commands"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / f"{command_name}.toml"

    def context_file_path(self, project_root: Path) -> Path:
        return project_root / "QWEN.md"


    capabilities: ClassVar[Capabilities] = Capabilities(
        tier=Tier.B,
        headless=True,
        structured_stdout=True,     # -o json, gemini-cli's schema
        mcp=True,
    )

    def headless_invoke(self, spec: InvocationSpec) -> ArgvSpec:
        self.supports(spec)
        body = spec.body if not spec.arguments else spec.body.replace("$ARGUMENTS", spec.arguments)
        argv = [self.cli_binary, "-p", body + self.result_instruction(spec), "-o", "json"]
        if spec.model:
            argv += ["-m", str(self.resolve_model(spec.model, spec.cwd))]
        if spec.autonomous:
            argv += ["--approval-mode", "yolo"]
        return ArgvSpec(argv=argv, cwd=spec.cwd)

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        body = body.replace("$ARGUMENTS", "{{args}}")
        data = {
            "name": command_name,
            "description": description,
            "prompt": body,
        }
        return tomli_w.dumps(data)

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / ".qwen" / "settings.json"

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge servers into .qwen/settings.json mcpServers (qwen-code follows
        gemini-cli's schema)."""
        from dkify.agents.base import _rel, merge_json_mcp

        shaped = {}
        for n, s in servers.items():
            if s.get("transport") == "stdio":
                entry = {"command": _rel(s["command"], project_root)}
                if s.get("args"):
                    entry["args"] = s["args"]
                if s.get("env"):
                    entry["env"] = s["env"]
            else:
                entry = {"httpUrl": s["url"]}
            shaped[n] = entry
        path = project_root / ".qwen" / "settings.json"
        if merge_json_mcp(path, "mcpServers", shaped):
            return [str(path.relative_to(project_root))]
        return []
