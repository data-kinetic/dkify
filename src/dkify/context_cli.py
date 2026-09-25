"""`dkify context` — regenerate the agent context files.

WHAT THIS REPLACES

`templates/scripts/update-agent-context.sh`, which four command templates told the agent
to run after editing project memory. It did this:

    generate_context "$agent" > "$context_file"

A truncate-and-rewrite of `CLAUDE.md`, with no awareness of the `dk:generated` markers.
`dkify.scaffold.context` splices between those markers precisely so a hand-written note
above or below the block survives regeneration — and the splice refuses outright when it
finds only one marker, because a write that cannot locate its end would eat the file. The
shell script had none of that, so running `/dk-plan`, `/dk-constitution` or `/dk-tag` on a
project destroyed the managed block and any prose around it.

Three smaller defects went with it:

  * its `case` covered claude, codex, gemini and qwen, and fell through to
    "Unknown agent, skipping" for goose and opencode — so on a `claude,goose` project
    `.goosehints` had never been updated since init;
  * it pasted the active-tag table through `head -20` and the decision log through
    `head -50`, silently dropping later tags and cutting decisions mid-sentence;
  * its command list was a hardcoded 14 entries that had drifted from the 21 that exist.

WHAT MOVED, AND WHAT DELIBERATELY DID NOT

The active-tag table moves into the generated block, complete and for every agent: tags
are constraints the model applies while writing each line, so they belong inline.

The constitution, the stack table and the decision log stay POINTERS. They are long, a
copy of them goes stale the moment the original changes, and the block already says where
they live. Inlining a whole constitution into five context files on every regeneration
buys nothing an agent could not get with one read.

The current feature and its `memory/context.md` are also deliberately absent. They change
on every branch switch, and the block is committed — putting them in it would churn
`CLAUDE.md` against every branch and, worse, invalidate the prompt-cache prefix that the
stable part of the file earns. The pipeline commands discover the feature at run time
through `check-prerequisites.sh`, which is where a per-branch fact belongs.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

context_app = typer.Typer(
    help="Regenerate the agent context files (AGENTS.md, GEMINI.md, .goosehints, …).",
    no_args_is_help=True,
)
console = Console()


@context_app.command("refresh")
def cmd_refresh(
    agent: str = typer.Option(
        None,
        "--agent",
        "-a",
        help="Only this agent's context file. Default: every agent in .dk/config.yaml.",
    ),
) -> None:
    """Re-splice the generated block into each agent's context file.

    Non-destructive by construction: everything outside the `dk:generated` markers is kept,
    and a file carrying only one of the two markers is reported and left untouched rather
    than truncated.
    """
    from dkify.agents import INTEGRATIONS
    from dkify.config import read_config
    from dkify.scaffold.context import ContextBlockError, refresh_context

    project_root = Path.cwd()
    cfg = read_config(project_root)
    if not cfg:
        console.print("[red]No .dk/config.yaml here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)

    agents = [a for a in (cfg.get("ai") or []) if a in INTEGRATIONS]
    # Every block is rendered for the WHOLE configured set, even under `--agent`: AGENTS.md is
    # several agents' file, and rendering it for one would drop the others' lines.
    configured = list(agents)
    if agent:
        if agent not in INTEGRATIONS:
            console.print(f"[red]Unknown agent: {agent}[/red]  (known: {', '.join(INTEGRATIONS)})")
            raise typer.Exit(1)
        if agent not in agents:
            console.print(f"[yellow]{agent} is not configured for this project.[/yellow]")
            raise typer.Exit(1)
        agents = [agent]

    if not agents:
        console.print("[yellow]No known agents in .dk/config.yaml:ai[/yellow]")
        raise typer.Exit(1)

    packs = cfg.get("packs") or []
    project_name = cfg.get("name") or project_root.name

    written, unchanged, blocked = [], [], []

    from dkify.scaffold.context import repair_agents_link

    # A layout repair is ALL OR NOTHING, whatever `--agent` says. Replacing the 2.x
    # `AGENTS.md -> CLAUDE.md` link is only half the change: AGENTS.md then needs its block
    # and CLAUDE.md its pointer, or `--agent gemini` leaves CLAUDE.md holding the full block
    # (which Claude reads instead of AGENTS.md) beside an AGENTS.md nobody re-rendered. Both
    # halves touch only dkify's bytes — the repair runs only when CLAUDE.md holds nothing but
    # dkify's block — so finishing it is safe, and it makes the result independent of which
    # agent was named. (Leaving the link to DK028 on a partial refresh would also be
    # consistent, but it would make `--agent claude` and a plain refresh disagree.)
    layout_repaired = repair_agents_link(project_root, configured)
    if layout_repaired:
        written.append("AGENTS.md")
    for name in agents:
        integration = INTEGRATIONS[name]()
        target = integration.context_file_path(project_root)
        try:
            changed = refresh_context(
                project_root,
                integration,
                project_name=project_name,
                agents=configured,
                packs=packs,
                config=cfg,
            )
        except ContextBlockError as exc:
            blocked.append(f"{target.name}: {exc}")
            continue
        (written if changed else unchanged).append(target.name)

    # #299: CLAUDE.md is the `@AGENTS.md` pointer (never through a symlink).
    if not agent or agent == "claude" or layout_repaired:
        from dkify.scaffold.context import reconcile_claude_md

        if reconcile_claude_md(project_root, configured):
            written.append("CLAUDE.md")

    # The canonical copy — every agent's lines, whoever else writes it. Also on a partial
    # refresh that just repaired the layout (above): the new real AGENTS.md needs its block.
    if not agent or layout_repaired:
        from dkify.scaffold.context import (
            CANONICAL_CONTEXT_REL,
            refresh_canonical_context,
        )

        try:
            if refresh_canonical_context(
                project_root,
                project_name=project_name,
                agents=configured,
                packs=packs,
                config=cfg,
            ):
                written.append(CANONICAL_CONTEXT_REL)
        except ContextBlockError as exc:
            # Already reported when an agent that writes AGENTS.md hit the same file.
            msg = f"{CANONICAL_CONTEXT_REL}: {exc}"
            if msg not in blocked:
                blocked.append(msg)

    # Two agents can share one file — codex and opencode both write AGENTS.md — so report
    # files rather than agents, or the same path is claimed twice.
    for f in sorted(set(written)):
        console.print(f"  [green]updated[/green] {f}")
    for f in sorted(set(unchanged) - set(written)):
        console.print(f"  [dim]unchanged[/dim] {f}")
    for msg in blocked:
        console.print(f"  [yellow]skipped[/yellow] {msg}")

    if blocked:
        console.print(
            "\n[yellow]A context file has one `dk:generated` marker and not the other.[/yellow]\n"
            "Nothing was written to it — splicing from a lone opening marker would truncate\n"
            "everything below it. Repair or remove the stray marker and run this again."
        )
        raise typer.Exit(1)
