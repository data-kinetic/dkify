"""Cursor integration — commands at `.cursor/commands/<name>.md`, rules at `.cursor/rules/`.

CURSOR IS A RUNTIME, NOT AN EMIT-ONLY TARGET.

It was assumed to be IDE-only. `cursor-agent --help` on a real install says otherwise:
`-p/--print`, `--output-format text|json|stream-json`, `--model`, `-w/--worktree`,
`--resume`, `-f/--force`. That is the second-most complete headless surface of the seven
— ahead of goose, which has no structured stdout at all — and it is the only agent
besides Claude with a native worktree flag.

THE BINARY IS NOT THE KEY. Cursor's CLI is `cursor-agent`; `cursor` is the editor. This
is exactly the hazard `cli_binary` exists for: `check`'s PATH probe used to be a
hand-maintained map that had already lost `opencode` and worked only because the fallback
was the agent's own name. Here the fallback would be wrong.

Context file is `AGENTS.md` — shared with codex and opencode, and handled by
`context.context_owners`, which keys the generated block on the FILE rather than the
agent so the second writer is a no-op instead of an erasure.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from dkify.agents.base import AgentIntegration, command_body
from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, InvocationSpec, Tier


class CursorIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "cursor"

    @property
    def cli_binary(self) -> str:
        # NOT `cursor` — that is the editor. See the module docstring.
        return "cursor-agent"

    @property
    def args_placeholder(self) -> str:
        return "$ARGUMENTS"

    capabilities: ClassVar[Capabilities] = Capabilities(
        tier=Tier.B,
        headless=True,
        structured_stdout=True,     # --output-format json | stream-json
        worktree_native=True,       # -w/--worktree
        session_resume=True,        # --resume, --continue
        mcp=True,
    )

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".cursor" / "commands"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / f"{command_name}.md"

    def context_file_path(self, project_root: Path) -> Path:
        return project_root / "AGENTS.md"

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / ".cursor" / "mcp.json"

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        return f"""---
description: {description}
---

{body}
"""

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Cursor uses the same `mcpServers` shape as Claude and Gemini."""
        from dkify.agents.base import merge_json_mcp, normalize_mcp_spec

        if not servers:
            return []
        shaped = {}
        for name, spec in servers.items():
            norm = normalize_mcp_spec(spec, pack_root=None)
            if norm.get("transport") == "http":
                shaped[name] = {"url": norm["url"]}
            else:
                shaped[name] = {
                    "command": norm["command"],
                    "args": norm.get("args", []),
                    **({"env": norm["env"]} if norm.get("env") else {}),
                }
        path = self.mcp_config_path(project_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        return [str(path.relative_to(project_root))] if merge_json_mcp(path, "mcpServers", shaped) else []

    def extras_inputs(self) -> tuple[str, ...]:
        return (".cursor/rules/dk.mdc",)

    def scaffold_extras(self, project_root: Path) -> list[str]:
        """A rules file pointing at AGENTS.md.

        Cursor reads `AGENTS.md` on its own, but its rules directory is what a user
        browses when asking "what is configured here?". A pointer costs one file and
        stops the project looking unconfigured in the UI. `alwaysApply: true` is what
        makes a rule ambient rather than something the model has to go looking for.
        """
        rules_dir = project_root / ".cursor" / "rules"
        rules_dir.mkdir(parents=True, exist_ok=True)
        path = rules_dir / "dk.mdc"
        if path.exists():
            return []
        path.write_text(
            "---\n"
            "description: dkify project conventions\n"
            "alwaysApply: true\n"
            "---\n\n"
            "This project is managed by dkify. Read `AGENTS.md` for the command catalog,\n"
            "the layout, the active principle tags, and the authorship rule, and\n"
            "`.dk/memory/principles.md` before starting any task.\n\n"
            "Commits and PR bodies follow `.dk/memory/attribution.md` — author, trailer,\n"
            "and a list of phrases that must never appear. AGENTS.md carries a copy.\n\n"
            "Commands live in `.cursor/commands/` and are also available agent-neutrally\n"
            "in `.dk/commands/`.\n"
        )
        return [str(path.relative_to(project_root))]

    def headless_invoke(self, spec: InvocationSpec) -> ArgvSpec:
        self.supports(spec)
        body = spec.body if not spec.arguments else spec.body.replace("$ARGUMENTS", spec.arguments)
        argv = [self.cli_binary, "-p", body + self.result_instruction(spec),
                "--output-format", "json"]
        if spec.model:
            argv += ["--model", str(self.resolve_model(spec.model, spec.cwd))]
        if spec.worktree is not None and spec.worktree.path is None:
            argv += ["--worktree", spec.worktree.name]
            if spec.worktree.base:
                argv += ["--worktree-base", spec.worktree.base]
        if spec.resume_token:
            argv += ["--resume", spec.resume_token]
        if spec.autonomous:
            argv.append("--force")
        return ArgvSpec(argv=argv, cwd=spec.cwd)

    def parse_envelope(self, stdout: str, stderr: str, returncode: int) -> Envelope:
        import json as _json

        try:
            data = _json.loads(stdout)
        except (ValueError, TypeError):
            return Envelope(ok=returncode == 0, exit_code=returncode, note="stdout was not JSON")
        if isinstance(data, list):
            data = data[-1] if data else {}
        usage = data.get("usage") or {}
        return Envelope(
            ok=returncode == 0 and not data.get("is_error"),
            exit_code=returncode,
            session_id=data.get("session_id") or data.get("chatId"),
            duration_ms=data.get("duration_ms"),
            prompt_tokens=usage.get("input_tokens"),
            completion_tokens=usage.get("output_tokens"),
            turns=data.get("num_turns"),
        )
