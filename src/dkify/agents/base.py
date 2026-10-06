"""Base class for AI agent integrations."""

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import ClassVar

from dkify.agents.runtime import (
    ArgvSpec,
    Capabilities,
    Envelope,
    InvocationSpec,
    Tier,
    ToolLog,
    Unmeasured,
    UnsupportedInvocation,
)


def merge_json_mcp(path: Path, top_key: str, shaped: dict) -> bool:
    """Merge `shaped` ({name: spec}) under data[top_key] in a JSON file.

    Only adds servers whose name is absent; never clobbers existing entries
    or sibling keys. Creates the file if missing. Returns True if changed.
    """
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text()) or {}
        except json.JSONDecodeError:
            data = {}
    servers = data.setdefault(top_key, {})
    changed = False
    for name, spec in shaped.items():
        if name not in servers:
            servers[name] = spec
            changed = True
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")
    return changed


def _rel(command: str, project_root: Path) -> str:
    """A launcher path expressed relative to the project root, when it lives inside it.

    Every agent but goose resolves a relative command against its working directory, which is
    the project root. Relative is what survives a clone; an absolute path here would be one
    more thing `rehome` has to repair, on five configs instead of one.
    """
    try:
        return str(Path(command).relative_to(project_root))
    except ValueError:
        return command  # outside the project (a system binary, say) — leave it alone


def normalize_mcp_spec(spec: dict, *, pack_root: Path | None = None) -> dict:
    """Put one MCP server declaration into the shape every integration reads.

        {"transport": "http",  "url": ...,                       "description": ...}
        {"transport": "stdio", "command": ..., "args": [...], "env": {...}, "description": ...}

    WHY A NORMALIZER RATHER THAN SIX PARSERS. A pack declares a server once; six integrations
    then shape it into six different config schemas. Without one canonical form in between,
    each integration ends up guessing at the declaration's keys, and they guess differently —
    which shows up as a server that works in one agent and is silently absent in another.

    A stdio `command` is kept RELATIVE here, resolved against the pack root. Most agents run
    with the project root as their working directory and take a relative command fine; goose is
    the exception and absolutizes at its own shaping step, where the path can also be registered
    for rehoming. Absolutizing here would bake a machine-specific path into every agent's
    config, which is the defect `rehome` exists to repair.
    """
    transport = spec.get("transport") or ("stdio" if spec.get("command") else "http")
    out: dict = {"transport": transport, "description": spec.get("description", "")}
    if transport == "stdio":
        command = spec.get("command", "")
        # Relative commands are relative to the PACK, because that is where a pack author
        # writes the launcher and the only root they can reason about.
        if command and not command.startswith("/") and pack_root is not None:
            command = str((pack_root / command))
        out["command"] = command
        out["args"] = list(spec.get("args") or [])
        out["env"] = dict(spec.get("env") or {})
    else:
        out["url"] = spec.get("url", "")
    return out


#: The lessons-learned capability, agent-neutrally.
#:
#: It shipped as `.claude/skills/lessons-learned/SKILL.md` and nothing else, so five of six
#: agents had no way to reach it — and it is not a Claude capability. It is dk's: `.dk/memory/`
#: is dk's directory, `lessons.md` is dk's file, and "consult lessons before starting work on
#: something you have attempted before" is dk's rule. A codex or goose session on a dk project
#: had the file sitting there with nothing telling it the file existed.
#:
#: The body carries NO frontmatter. Each integration wraps it through `render_command`, which is
#: what turns one body into a Claude/codex SKILL.md, a goose recipe with its `extensions` block,
#: a gemini/qwen `.toml`, and an opencode flat `.md` — the same path every other dk command
#: takes. Duplicating the frontmatter here would double-wrap it for the two SKILL.md agents.
LESSONS_LEARNED_DESCRIPTION = (
    "Capture, record, and consult lessons learned from development mistakes, debugging "
    "sessions, or architectural decisions. Use when something went wrong, when completing a "
    "tricky task, or before starting work similar to past efforts."
)

LESSONS_LEARNED_BODY = """\
## Before Starting Work

1. Read `.dk/memory/lessons.md` if it exists.
2. Surface any lessons relevant to the current task.
3. Quote the relevant lesson so the user sees it applied.

## After Something Goes Wrong (or a Non-Obvious Fix)

1. Identify the root cause.
2. Determine what signal was missed or what assumption was wrong.
3. Append a new entry to `.dk/memory/lessons.md` using the format below.
4. If a similar lesson already exists, update it instead of duplicating.

## Entry Format

```markdown
## [DATE] — [Short Title]

**Context**: What were you trying to do?
**What happened**: What went wrong or was surprising?
**Root cause**: Why did it happen?
**Lesson**: What should be done differently next time?
**Tags**: [comma-separated keywords for searchability]
```

## Rules

- Keep entries concise (5-8 lines max per entry).
- Use specific, searchable tags (e.g., `git`, `async`, `imports`, `testing`, `pyproject`).
- Do not duplicate existing lessons — update if a similar one exists.
- When consulting lessons before work, quote the relevant lesson so the user sees it.
- Create `.dk/memory/lessons.md` on first use if it does not exist.
"""

#: dk capabilities that are not `dk.*` pipeline commands but must still reach every agent.
#: Rendered through `render_command` into each agent's native command surface, exactly like
#: the command catalog. One tuple per capability: (name, description, body).
SHARED_SKILLS: tuple[tuple[str, str, str], ...] = (
    ("lessons-learned", LESSONS_LEARNED_DESCRIPTION, LESSONS_LEARNED_BODY),
)



def command_body(text: str) -> str:
    """The prose half of a canonical body, with its declaration removed.

    Every `render_command` calls this first. `templates/commands/*.md` now carry
    frontmatter — that frontmatter IS the command's declaration — while the Claude and
    Codex renderers wrap the body in a frontmatter block of their own. Without this, a
    template that declares itself produces a SKILL.md with two consecutive frontmatter
    blocks, the second of which renders as literal body text. That was a live defect in
    `dk-stage` and `dk-mesh`, the only two templates that carried their own block.

    Core commands already arrive stripped, because the catalog splits them. This exists
    for the paths that do not go through the catalog — pack commands, `SHARED_SKILLS`,
    and any caller handing over raw file text — so the invariant holds for every body
    rather than for most of them.
    """
    from dkify.commands import strip_frontmatter

    _, body = strip_frontmatter(text)
    # Renderers add their own final newline. Normalizing here prevents a source
    # template's trailing blank lines from becoming `git diff --check` errors in
    # generated skills and command files.
    return body.lstrip("\n").rstrip()


class AgentIntegration(ABC):
    """Abstract base for rendering dk commands into agent-specific formats."""

    @property
    @abstractmethod
    def key(self) -> str:
        """Agent identifier (e.g., 'claude', 'gemini')."""

    @property
    def cli_binary(self) -> str:
        """The executable `dkify check` probes to see whether this agent is installed.

        Lives here rather than in a table in `check.py` because that table was hand-maintained
        and already wrong: it listed five of six agents, omitting `opencode`, and only worked
        because the lookup fell back to the agent's own key. The next agent whose binary differs
        from its key would have been probed under the wrong name with no error anywhere — a
        check that silently reports on a program nobody has.

        Defaults to the key, which is correct for all six today; override in the subclass if an
        agent ever ships its CLI under a different name.
        """
        return self.key

    @property
    @abstractmethod
    def args_placeholder(self) -> str:
        """Placeholder for user arguments in templates (e.g., '$ARGUMENTS', '{{args}}')."""

    @abstractmethod
    def command_dir(self, project_root: Path) -> Path:
        """Root directory where this agent's commands live."""

    @abstractmethod
    def command_path(self, project_root: Path, command_name: str) -> Path:
        """Full path for a specific command file."""

    @abstractmethod
    def render_command(self, command_name: str, description: str, body: str) -> str:
        """Render a canonical template into this agent's file format."""

    def render_installed_command(self, command_name: str, description: str, body: str) -> str:
        """Render an adapter-owned command, including its explicit launch agent."""
        return self.render_command(command_name, description, self.launch_agent_body(command_name, body))

    def launch_agent_body(self, command_name: str, body: str) -> str:
        """Pure managed-body transformation shared by installed and dynamic renders. [NOLOG]"""
        import re

        def inject(prefix: str, text: str) -> str:
            return re.sub(re.escape(prefix) + r"(?![^\n`]*--agent(?:[ =]))",
                          prefix + f"--agent {self.key} ", text)

        if command_name == "dk-auto":
            body = inject("dkify auto run ", body)
            body = inject("dkify auto resume ", body)
        if command_name == "dk-implement":
            body = inject("dkify implement run ", body)
            # The interactive verbs spawn nothing, but `--agent` is still what the ledger
            # records. Omitted, a codex session running /dk-implement was logged as Claude
            # (#233). `verify` needs no flag: it reads the agent `begin` recorded.
            body = inject("dkify implement next ", body)
            body = inject("dkify implement begin ", body)
        if command_name == "dk-swarm":
            body = inject("dkify swarm run ", body)
        return body

    @abstractmethod
    def context_file_path(self, project_root: Path) -> Path:
        """Path to the agent's context/instruction file (e.g., CLAUDE.md)."""

    def scaffold_extras(self, project_root: Path) -> list[str]:
        """Generate any extra files beyond commands and context. Returns relative paths created."""
        return []

    def extras_inputs(self) -> tuple[str, ...]:
        """Project paths (files or directories) `scaffold_extras` reads or writes.

        `upgrade --check` previews the extras by running `scaffold_extras` against a scratch
        copy of exactly these paths, because the method writes and `--check` must not (#297).
        An integration whose extras depend on something outside this list would be previewed
        wrongly, so declare everything it looks at — existence checks included.
        """
        return ()

    def volatile_extras(self) -> frozenset[str]:
        """Extras whose content is a function of the absolute checkout path.

        Declared by the integration that WRITES them, because it is the only thing
        that knows whether a path got baked in. `upgrade` records these in the
        manifest but never hash-compares them: the hash differs per machine by
        design, so comparing it would report a conflict on every fresh clone, on a
        file nobody edited.
        """
        return frozenset()

    def mcp_config_path(self, project_root: Path) -> Path | None:
        """Where `scaffold_mcp` merges servers, or None when this agent has no MCP surface.

        Exists so the pack-selection panel can tell the operator which file a pack's MCP
        requirement will touch. Without it the panel would be guessing at a path, and a
        confirmation screen that guesses is worse than one that stays quiet.
        """
        return None

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge {name: {transport, url}} MCP servers into this agent's native
        config. Merge-aware (never clobbers user servers/keys); idempotent.
        Default: no-op. Returns relative paths created/modified.
        """
        return []


    # ------------------------------------------------------------------ runtime half
    #
    # Everything above renders files. Everything below RUNS one. The split is the point:
    # `dk-swarm` hardcodes `claude -p --dangerously-skip-permissions --model sonnet` and
    # Carbon's speckit-runner hardcodes `goose run --recipe`, which are the same missing
    # method written twice, in two languages, in two repositories.

    #: What this agent's CLI can actually do. Declared per adapter from its `--help`, not
    #: assumed. Defaults to emit-only so a new adapter is honest until someone checks.
    capabilities: ClassVar[Capabilities] = Capabilities(tier=Tier.C)

    def headless_invoke(self, spec: InvocationSpec) -> ArgvSpec:
        """The command line that runs `spec` to completion without a TTY.

        Returns the argv rather than executing it, so it is testable, loggable, and
        printable by `--dry-run` without spending anything.
        """
        raise UnsupportedInvocation(
            f"{self.key} is tier {self.capabilities.tier.value} (emit only) and cannot be "
            f"driven headlessly"
        )

    def idle_signal(self, spec: InvocationSpec, argv: ArgvSpec) -> str | None:
        """What shows this agent is alive while it runs, for the idle timeout (#373).

        `"stdout"` when its output streams (`--output-format stream-json|text`), `None`
        when it buffers everything until it exits (`json`) or the mode is unknown. With
        `None` and no `transcript_probe`, the idle timeout is off by default: a silent
        agent that is working cannot be told from a hung one, and a false kill of
        legitimate work is worse than a slow hang, which the wall clock still ends.
        """
        args = list(argv.argv)
        for flag in ("--output-format", "-o"):
            if flag in args[:-1]:
                fmt = args[args.index(flag) + 1]
                return "stdout" if fmt in ("stream-json", "text") else None
        return None

    def parse_envelope(self, stdout: str, stderr: str, returncode: int) -> Envelope:
        """Tokens, cost and session id from the agent's own output, where it has any.

        Telemetry only. The RESULT comes from `spec.result_path` — envelope shapes differ
        across five vendors and change between releases, and goose has no structured
        stdout at all, so anything load-bearing read from here would exclude the one agent
        Carbon runs in production.
        """
        return Envelope(ok=returncode == 0, exit_code=returncode, note="no envelope parser")

    def tool_calls(self, record: dict, project_root: Path) -> ToolLog:
        """The tool calls a finished run made, from a record the agent keeps itself.

        What the scored budgets (CTXBG, REREAD) count. dkify's own ledger transcript is
        the run's lifecycle and holds no tool call (spec 001 SC-013), so each agent that
        keeps a record of its calls reads it here. One that does not raises `Unmeasured`
        with the reason, never returns an empty log: an empty log is a perfect score.
        """
        raise Unmeasured(f"dkify has no reader for {self.key}'s tool calls")

    def resolve_model(self, alias: str, project_root: Path | None = None):
        from dkify.agents import models as _models

        return _models.resolve(alias, self.key, project_root)

    def supports(self, spec: InvocationSpec) -> None:
        """Raise unless every constraint in `spec` can actually be honoured.

        This is the honest gate. Today `dk-swarm` writes `--max-budget-usd 10` into a
        GOOSE recipe — goose has no such flag, so the user reads a cap they do not have.
        A constraint that cannot be enforced is refused here and the caller decides
        whether to degrade deliberately or stop.
        """
        caps = self.capabilities
        if not caps.headless:
            raise UnsupportedInvocation(
                f"{self.key} is tier {caps.tier.value} (emit only) and cannot be driven headlessly"
            )
        if spec.worktree is not None and spec.worktree.path is None and not caps.worktree_native:
            raise UnsupportedInvocation(
                f"{self.key} has no --worktree; the harness must create one and pass its path"
            )
        if spec.resume_token and not caps.session_resume:
            raise UnsupportedInvocation(f"{self.key} cannot resume a session")
        if spec.context_mode and not caps.context_mode:
            raise UnsupportedInvocation(f"{self.key} cannot run with Context Mode")
        if spec.result_schema is not None and not caps.output_schema:
            # Not fatal — the schema goes in the prompt instead and the harness validates
            # what comes back. The caller is told so it can record which it got.
            pass

    def result_instruction(self, spec: InvocationSpec) -> str:
        """The paragraph appended to a body for agents with no native result-file flag.

        Codex also uses this explicit report: its `-o` file captures only the final
        message. The instructed result file is the channel shared by all agents.
        """
        from dkify.runtime.result import result_instruction

        return result_instruction(spec)

    def render_context(self, project_name: str, ai_agents: list[str]) -> str:
        """A whole context file for a project that has none — the generated block, standalone.

        WHAT THIS USED TO BE, and why it is now four lines: a hardcoded body listing 13 of the
        21 commands, mentioning no packs, overridden by no subclass, and written exactly once at
        `init`. `dkify.scaffold.context` builds the same content from the command catalog and the installed
        `pack.yaml` files instead, so it cannot fall behind, and wraps it in markers so it can be
        rewritten later without touching the prose the project added around it.

        Prefer `context.refresh_context`, which does the marker-aware write. This method remains
        for the one case it is still right for — rendering a file's initial content with no
        project on disk to read config or packs from.
        """
        from dkify.scaffold.context import render_generated_block

        return render_generated_block(project_name, ai_agents, (), config=None)
