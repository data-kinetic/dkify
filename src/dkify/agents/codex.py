"""Codex integration — generates SKILL.md files in .codex/skills/ + AGENTS.md."""

import json
import os

from pathlib import Path

from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, InvocationSpec, Tier
from typing import ClassVar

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


    capabilities: ClassVar[Capabilities] = Capabilities(
        tier=Tier.A,
        headless=True,
        structured_stdout=True,     # --json (JSONL events)
        result_file_native=False,   # -o captures prose, not the authoritative report
        output_schema=True,         # --output-schema — the only agent that enforces one
        session_resume=True,        # codex exec resume
        mcp=True,
    )

    def idle_signal(self, spec: InvocationSpec, argv: ArgvSpec) -> str | None:
        """`exec --json` streams one JSONL event per step: stdout growth is liveness.
        (`-o` here is the final-message FILE, not an output format.)"""
        return "stdout" if "--json" in argv.argv else None

    def headless_invoke(self, spec: InvocationSpec) -> ArgvSpec:
        self.supports(spec)
        body = spec.body if not spec.arguments else spec.body.replace("$ARGUMENTS", spec.arguments)
        # The body goes on STDIN, not argv. A 12KB command body passed as an argument
        # runs into the platform's argv limit, and codex documents `-` for exactly this.
        final_message = spec.result_path.parent / "codex-last-message.txt"
        argv = [self.cli_binary, "exec", "--json", "-o", str(final_message)]
        if spec.model:
            argv += ["-m", str(self.resolve_model(spec.model, spec.cwd))]
        if spec.cwd is not None:
            argv += ["-C", str(spec.cwd)]
        if spec.autonomous:
            # Hosted execution already runs inside an isolated, disposable E2B or
            # ARC workspace. Codex's workspace-write sandbox deliberately blocks
            # .git ref updates, which prevents dkify from creating and publishing
            # its required feature/task branches. Only the trusted worker boundary
            # sets this marker; ordinary local runs retain workspace-write.
            sandbox = (
                "danger-full-access"
                if os.environ.get("DKIFY_ISOLATED_EXECUTION") == "1"
                else "workspace-write"
            )
            argv += ["-s", sandbox]
        prewrite = {}
        if spec.result_schema is not None:
            schema_path = spec.result_path.parent / "result-schema.json"
            import json as _json

            prewrite[str(schema_path)] = _json.dumps(spec.result_schema, indent=2)
            argv += ["--output-schema", str(schema_path)]
        argv.append("-")
        # Codex writes its final message AFTER the agent can write result.json. Keep
        # that capture separate: ordinary final prose must never overwrite a valid
        # blocked/deferred report and cause the engine to roll back preserved work.
        # The final-message file is diagnostic only; never infer success from prose.
        return ArgvSpec(argv=argv, cwd=spec.cwd, stdin=body + self.result_instruction(spec),
                        prewrite=prewrite)

    def parse_envelope(self, stdout: str, stderr: str, returncode: int) -> Envelope:
        import json as _json

        tokens_in = tokens_out = reasoning = None
        for line in (stdout or "").splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                event = _json.loads(line)
            except ValueError:
                continue
            usage = event.get("usage") or (event.get("info") or {}).get("usage") or {}
            tokens_in = usage.get("input_tokens", tokens_in)
            if "output_tokens" in usage:
                # Reasoning comes from the same usage as the output it is split from.
                tokens_out, reasoning = usage["output_tokens"], usage.get("reasoning_output_tokens")
        # Codex copies the Responses API's `output_tokens`, which INCLUDES the
        # `output_tokens_details.reasoning_tokens` it reports as `reasoning_output_tokens`.
        # The ledger's buckets are disjoint, so reasoning is subtracted out (DKOSPLAT-90).
        # A count that cannot be split leaves the output whole and thinking unknown.
        # `input_tokens` still includes `cached_input_tokens`; the cache split is dk.run.v3's.
        if not (type(tokens_out) is int and type(reasoning) is int and 0 <= reasoning <= tokens_out):
            reasoning = None
        return Envelope(
            ok=returncode == 0,
            exit_code=returncode,
            prompt_tokens=tokens_in,
            completion_tokens=tokens_out if reasoning is None else tokens_out - reasoning,
            thinking_tokens=reasoning,
        )

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        return f"""---
name: {json.dumps(command_name)}
description: {json.dumps(description)}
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
