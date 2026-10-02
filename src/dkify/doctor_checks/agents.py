"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx

from pathlib import Path


from dkify.doctor import (
    Finding,
    _agent_credential_findings,
)


def agent_credentials(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.scaffold.env import read_env_local

    project_root = ctx.project_root
    agents = ctx.agents
    findings: list[Finding] = []
    # ---- DK007 agent model-alias credentials ------------------------------
    findings.extend(
        _agent_credential_findings(project_root, agents, read_env_local(project_root))
    )

    return findings


def mcp(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    config = ctx.config
    findings: list[Finding] = []
    # ---- DK027 the MCP server ----------------------------------------------
    #
    # `dkify mcp serve` answers the questions the command bodies otherwise ask the model
    # to answer by running a shell script and parsing its output — including
    # `check-prerequisites.sh`, whose fallback silently targets the most recently touched
    # spec directory. Registration is merge-aware and idempotent, so the only way an agent
    # ends up without it is a project that predates the server, or somebody removing it.
    # Reported as info: the bash scripts are still there, so nothing is broken, it is just
    # doing it the way that goes wrong more often.
    from dkify.agents import INTEGRATIONS as _MCP_AGENTS
    from dkify.mcp import CORE_MCP_SERVERS as _CORE_MCP

    _unregistered = []
    for _agent in config.get("ai") or []:
        _integration = _MCP_AGENTS.get(_agent)
        if _integration is None:
            continue
        _adapter = _integration()
        _cfg = _adapter.mcp_config_path(project_root)
        if _cfg is None:
            continue  # this agent has no MCP surface at all
        if not _cfg.is_file() or "dkify" not in _cfg.read_text():
            _unregistered.append(f"{_agent} ({_cfg.relative_to(project_root)})")
    if _unregistered:
        findings.append(
            Finding(
                "info",
                "DK027",
                f"{len(_unregistered)} agent(s) cannot reach dkify's MCP server",
                ", ".join(_unregistered)
                + f" — the server ({next(iter(_CORE_MCP))}) is not in their config, so "
                "these agents answer 'which feature is this?' by running "
                "`check-prerequisites.sh` and trusting its `ls -td | head -1` fallback.",
                "dkify upgrade   # registration is merge-aware; your own servers are kept",
            )
        )

    return findings


def agent_runtimes(ctx: "DoctorCtx") -> list[Finding]:

    config = ctx.config
    findings: list[Finding] = []
    # ---- DK024/DK025 agent runtimes ---------------------------------------
    #
    # `check` answers "was this scaffolded correctly?". This answers the question
    # `dk-swarm` and `dk-auto` have to settle before they bet a budget on an agent:
    # can it be driven headlessly HERE, and will the constraints actually hold?
    import shutil as _shutil

    from dkify.agents import INTEGRATIONS as _AGENTS

    drivable = []
    for _agent in config.get("ai") or []:
        _cls = _AGENTS.get(_agent)
        if _cls is None:
            continue
        _it = _cls()
        _caps = _it.capabilities
        if not _caps.headless:
            continue
        if _shutil.which(_it.cli_binary) is None:
            findings.append(
                Finding(
                    "note",
                    "DK024",
                    f"{_agent} can be driven headlessly but {_it.cli_binary} is not on PATH",
                    "commands still render; `dkify auto`/`dk-swarm` cannot use this agent here",
                    f"install {_it.cli_binary}, or drop {_agent} from .dk/config.yaml:ai",
                )
            )
        else:
            drivable.append((_agent, _caps))

    # Budget is the one constraint that cannot be delegated: only claude has a dollar
    # flag. Saying so is the whole point — `dk-swarm` currently writes `--max-budget-usd`
    # into a goose recipe, and a user who reads that believes in a cap that is not there.
    _advisory = [a for a, c in drivable if not c.budget_flag]
    if _advisory:
        # A turn cap is the weaker in-process guard some of them do have (#453).
        _turn_capped = sorted(
            a for a, c in drivable if not c.budget_flag and c.turn_cap
        )
        findings.append(
            Finding(
                "note",
                "DK025",
                f"budget is advisory for {', '.join(sorted(_advisory))}",
                "these CLIs have no dollar ceiling of their own; dkify enforces one around "
                "the run and a timeout is the hard stop"
                + (
                    f"; a turn cap still stops {', '.join(_turn_capped)} in-process "
                    "(execution.goose)"
                    if _turn_capped
                    else ""
                ),
                "no action needed — this is a property of those agents",
            )
        )

    return findings


def agent_commands(ctx: "DoctorCtx") -> list[Finding]:
    project_root = ctx.project_root
    config = ctx.config
    agents = ctx.agents
    findings: list[Finding] = []
    # ---- DK020 agents ------------------------------------------------------
    from dkify import commands as _cmds
    from dkify.agents import INTEGRATIONS
    from dkify.config import resolve_profile
    from dkify.scaffold.init import _find_templates_dir

    _profile, _overrides = resolve_profile(config)
    try:
        expected_commands = [
            s.name
            for s in _cmds.resolve(
                _cmds.load_catalog(ctx.templates_dir or _find_templates_dir()),
                _profile,
                _overrides,
                # The project's registry decides which overrides are app commands to skip
                # (spec 015); without it an app ID fails the whole resolution.
                project_root=project_root,
            )
        ]
    except (_cmds.CatalogError, ValueError) as exc:
        # Said, never swallowed: an empty list would make DK020 silently check nothing.
        expected_commands = []
        findings.append(
            Finding(
                "warn",
                "DK020",
                f"the project's command set cannot be resolved, so agent command files were not checked: {exc}",
                "profile_overrides names something that is not a command, or the catalog is unreadable",
                "dkify profile show",
            )
        )

    for agent in agents:
        integration_cls = INTEGRATIONS.get(agent)
        if integration_cls is None:
            findings.append(
                Finding(
                    "warn",
                    "DK020",
                    f"config names an unknown agent '{agent}'",
                    f"Known: {', '.join(INTEGRATIONS)}",
                    "edit .dk/config.yaml:ai",
                )
            )
            continue
        integration = integration_cls()
        missing = [
            name
            for name in expected_commands
            if not integration.command_path(project_root, name).exists()
        ]
        if missing:
            findings.append(
                Finding(
                    "warn",
                    "DK020",
                    f"{agent}: {len(missing)} command file(s) missing",
                    ", ".join(missing[:8]) + (" …" if len(missing) > 8 else ""),
                    "dkify upgrade",
                )
            )

    return findings


def context_markers(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.agents import INTEGRATIONS

    project_root = ctx.project_root
    agents = ctx.agents
    findings: list[Finding] = []
    # ---- DK021 orphan context marker ---------------------------------------
    #
    # A context file carrying ONE marker of the `dk:generated:begin`/`end` pair can never be
    # regenerated again: `context.splice` refuses, because replacing from the opening marker
    # would truncate every byte below it — and the file in question is somebody's hand-written
    # CLAUDE.md. That refusal is silent from `upgrade`'s side; it leaves the file alone and
    # carries on. So the observable symptom is that this one agent's context file quietly stops
    # tracking the project: new commands never appear in it, the installed packs are never
    # named, and nothing anywhere says why. An error, not a warning — every future
    # `init`/`upgrade`/`pack add` is a no-op against this path until a human fixes it.
    #
    # Reported once per PATH: `codex` and `opencode` share `AGENTS.md`, and the same finding
    # twice reads as two problems.
    from dkify.scaffold.context import ContextBlockError, splice

    seen_context: set[Path] = set()
    for agent in agents:
        integration_cls = INTEGRATIONS.get(agent)
        if integration_cls is None:
            continue
        ctx_path = integration_cls().context_file_path(project_root)
        if ctx_path in seen_context or not ctx_path.is_file():
            continue
        seen_context.add(ctx_path)
        try:
            splice(ctx_path.read_text(), "")
        except ContextBlockError as e:
            rel = ctx_path.relative_to(project_root)
            findings.append(
                Finding(
                    "error",
                    "DK021",
                    f"{rel} has half a `dk:generated` marker pair",
                    f"{e} Until it is repaired, every `dkify upgrade`, `pack add` and "
                    f"`pack remove` silently leaves {rel} alone — so the commands and packs it "
                    "lists are frozen at whatever they were when the marker broke.",
                    f"$EDITOR {rel}   # restore the missing marker (or delete the stray one), "
                    "then: dkify upgrade",
                )
            )

    return findings


def claude_pointer(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    agents = ctx.agents
    findings: list[Finding] = []
    # ---- DK028 CLAUDE.md is not the `@AGENTS.md` pointer (#299) --------------
    #
    # AGENTS.md is the one complete context file; CLAUDE.md is a dkify-managed pointer to it,
    # for the Claude Code that reads only CLAUDE.md (Bedrock/Vertex/Foundry, < 2.1.277, a
    # CLAUDE.md-only `/config`). A CLAUDE.md still carrying the full 2.x block is a stale
    # duplicate Claude reads instead; notes with no dkify block never reach AGENTS.md; a
    # missing one leaves those Claude Codes with no context. A symlinked CLAUDE.md is the
    # project's choice and is not reported.
    from dkify.scaffold.context import claude_md_status

    claude_md = claude_md_status(project_root, agents)
    if claude_md == "stale":
        findings.append(
            Finding(
                "warn",
                "DK028",
                "CLAUDE.md still carries the full old dkify block",
                "It is a copy of AGENTS.md that nothing refreshes any more, and Claude Code reads "
                "it instead of AGENTS.md.",
                "dkify upgrade   # the block becomes the `@AGENTS.md` pointer; notes outside it stay",
            )
        )
    elif claude_md == "unlinked":
        findings.append(
            Finding(
                "warn",
                "DK028",
                "CLAUDE.md does not import AGENTS.md",
                "It holds your notes only, so Claude Code never sees the command catalog, the tags "
                "or the attribution rule in AGENTS.md.",
                "dkify upgrade   # adds the `@AGENTS.md` pointer block; your notes stay",
            )
        )
    elif claude_md == "missing":
        findings.append(
            Finding(
                "info",
                "DK028",
                "CLAUDE.md is missing",
                "A Claude Code that reads only CLAUDE.md (Bedrock/Vertex/Foundry, < 2.1.277) sees no "
                "project context. `dkify upgrade` recreates the one-line pointer to AGENTS.md; "
                "`claude.context_file: CLAUDE.md` renders the full block there instead.",
                "dkify upgrade",
            )
        )

    return findings


def context_links(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    agents = ctx.agents
    findings: list[Finding] = []
    # ---- DK028, the symlink half: a managed context file dkify will not write through -----
    #
    # One rule for all of them (`context.link_status`): never write through a link. A link to
    # the real AGENTS.md is a fine layout and says nothing. Everything else is reported here,
    # because a link dkify skips is a block nobody refreshes.
    from dkify.scaffold.context import (
        agents_link_repairable,
        claude_md_wanted,
        link_status,
        managed_context_rels,
    )

    for rel in managed_context_rels(project_root, agents):
        kind = link_status(project_root, rel)
        if kind in (None, "to-agents"):
            continue
        if kind == "agents-to-claude":
            if agents_link_repairable(project_root, agents):
                findings.append(
                    Finding(
                        "warn",
                        "DK028",
                        "AGENTS.md is a symlink to CLAUDE.md",
                        "CLAUDE.md holds only dkify's block, so nothing is lost by making AGENTS.md "
                        "a real file with the block and CLAUDE.md the `@AGENTS.md` pointer.",
                        "dkify upgrade",
                    )
                )
            elif "claude" not in agents:
                # Not repairable because claude is not configured — NOT because of notes: dkify
                # manages no CLAUDE.md here, so it will not turn one into a pointer.
                findings.append(
                    Finding(
                        "warn",
                        "DK028",
                        "AGENTS.md is a symlink to CLAUDE.md, and claude is not configured",
                        "dkify will not write through the link, so AGENTS.md — the context file the "
                        "configured agents read — is never refreshed. With claude not configured "
                        "dkify does not manage CLAUDE.md, so it will not rewrite it into a pointer.",
                        "rm AGENTS.md && dkify upgrade   # AGENTS.md becomes a real file with the "
                        "block; CLAUDE.md is left exactly as it is",
                    )
                )
            elif claude_md_wanted(project_root):
                findings.append(
                    Finding(
                        "warn",
                        "DK028",
                        "AGENTS.md is a symlink to CLAUDE.md, which `claude.context_file` keeps full",
                        "`claude.context_file: CLAUDE.md` renders Claude's own copy of the block into "
                        "CLAUDE.md, so through the link AGENTS.md shows Claude's copy rather than "
                        "the one written for every configured agent.",
                        "rm AGENTS.md && dkify upgrade   # AGENTS.md becomes a real file with the "
                        "block; CLAUDE.md keeps its full copy",
                    )
                )
            else:
                findings.append(
                    Finding(
                        "warn",
                        "DK028",
                        "AGENTS.md is a symlink to CLAUDE.md, which holds your notes",
                        "dkify will not write through the link, so the block in CLAUDE.md is no "
                        "longer refreshed. Replacing the link would hide your notes from every agent "
                        "that reads AGENTS.md, so dkify leaves the choice to you.",
                        "move your notes out of CLAUDE.md's dkify block if any are inside it, then: "
                        "rm AGENTS.md && dkify upgrade   # AGENTS.md gets the block, CLAUDE.md keeps "
                        "your notes plus the pointer; copy notes into AGENTS.md if other agents need them",
                    )
                )
            continue
        what = {
            "loop": "is a symlink loop",
            "dangling": "is a dangling symlink",
            "other": "is a symlink",
        }[kind]
        findings.append(
            Finding(
                "warn",
                "DK028",
                f"{rel} {what}",
                f"dkify never writes through a symlinked context file, so {rel}'s dkify block is "
                "not refreshed.",
                f"rm {rel} && dkify upgrade   # a real file; or point it at AGENTS.md",
            )
        )

    return findings


def context_files(ctx: "DoctorCtx") -> list[Finding]:
    """Keep both DK028 context checks under one diagnostic owner, in source order."""
    return [*claude_pointer(ctx), *context_links(ctx)]


def session_brief(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.agents import INTEGRATIONS

    project_root = ctx.project_root
    config = ctx.config
    agents = ctx.agents
    dist_cfg = config.get("distributor") or {}
    mesh_cfg_raw = config.get("mesh") or {}
    findings: list[Finding] = []
    # ---- DK023 who actually receives the session brief ---------------------
    #
    # `mesh.session_start_hook` / `distributor.session_start_hook` are FLAGS, and a flag is not a
    # delivery. Both do one thing: inject a script into `.claude/settings.json`. On a
    # `--ai goose,codex` project the flag was true, the tooling said "configured", and no agent
    # ever received a line of either brief. Name the agents, never the flag — `check` was
    # corrected the same way and the two must not disagree.
    dist_cfg = config.get("distributor") or {}
    mesh_cfg_raw = config.get("mesh") or {}
    if mesh_cfg_raw.get("session_start_hook") or dist_cfg.get("session_start_hook"):
        no_surface: list[str] = []
        for agent in agents:
            if agent not in INTEGRATIONS:
                continue
            if agent == "claude":
                if not (project_root / ".claude" / "settings.json").is_file():
                    findings.append(
                        Finding(
                            "warn",
                            "DK023",
                            "claude: the session brief is enabled but nothing delivers it",
                            "The brief is injected as a SessionStart hook in "
                            ".claude/settings.json, and that file is not here — so the hook is "
                            "configured in .dk/config.yaml and runs nowhere.",
                            "dkify upgrade",
                        )
                    )
            elif agent == "goose":
                recipe = INTEGRATIONS["goose"]().command_path(project_root, "dk-status")
                if not recipe.is_file():
                    findings.append(
                        Finding(
                            "warn",
                            "DK023",
                            "goose: the session brief is enabled but the recipe is missing",
                            f"goose receives the brief as {recipe.relative_to(project_root)} "
                            "(`/dk-status`); without it goose has no way to be handed the "
                            "digest Claude gets automatically.",
                            "dkify upgrade",
                        )
                    )
            else:
                no_surface.append(agent)
        if no_surface:
            reached = [a for a in agents if a in INTEGRATIONS and a not in no_surface]
            findings.append(
                Finding(
                    "info",
                    "DK023",
                    f"the session brief is pushed to {len(reached)} of "
                    f"{len(reached) + len(no_surface)} configured agent(s)",
                    f"{', '.join(no_surface)} {'has' if len(no_surface) == 1 else 'have'} no "
                    "session-hook surface, so nothing hands them the mesh/distributor digest. "
                    "Their generated context block tells them to run `dkify mesh status --brief` "
                    "and `dkify distributor status --brief` themselves — which only works if "
                    "that block is current.",
                    "dkify upgrade   # refreshes the generated context block",
                )
            )

    return findings
