"""`dkify mcp` — project state as MCP tools, over stdio.

WHAT THIS IS FOR. Every command in the harness tells the model to run a shell script and
parse its output: `check-prerequisites.sh` for the current feature, `read-stage-status.sh`
for the stage plan, `dkify graph waves` for a parallel plan. Each of those is a step that
can be skipped, and an output that can be mis-parsed — and one of them is worse than that.
`check-prerequisites.sh` falls back to `ls -td .dk/specs/*/ | head -1` when it cannot read
a feature from the branch, which silently targets whichever directory was touched most
recently. Off a feature branch, the model plans against the wrong feature and nothing says
so.

Every adapter already has `mcp_config_path` and `scaffold_mcp`, so registering this server
with an agent is a config write, not new machinery.

The bash scripts stay. Not every agent has an MCP surface, and a tool the model declines
to call has to degrade to the thing it declines to call.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

mcp_app = typer.Typer(
    name="mcp",
    help="Serve dkify project state to an agent over MCP (stdio).",
    no_args_is_help=True,
)

#: To stderr, always. stdout is the protocol wire — see `server.serve`.
console = Console(stderr=True)


@mcp_app.command("serve")
def cmd_serve(
    project: Path = typer.Option(
        None, "--project", "-C", help="Project root. Default: the current directory."
    ),
) -> None:
    """Run the stdio MCP server. Speaks JSON-RPC on stdin/stdout until stdin closes.

    Not meant to be run by hand — an agent launches it. `dkify mcp tools` is the version
    for looking at.
    """
    from dkify.mcp.server import serve

    root = (project or Path.cwd()).resolve()
    if not (root / ".dk").is_dir():
        console.print(f"[red]No .dk/ at {root}[/red]  [dim]— `dkify init <name>` first.[/dim]")
        raise typer.Exit(1)
    raise typer.Exit(serve(root))


@mcp_app.command("tools")
def cmd_tools(
    call: str = typer.Option(None, "--call", help="Run one tool and print its result."),
    arg: list[str] = typer.Option(
        None, "--arg", "-a", help="`key=value` for --call. Repeatable."
    ),
) -> None:
    """List the tools, or run one.

    Exists so the server can be exercised without a client. A stdio server that can only
    be tested by attaching an agent to it is a server nobody tests.
    """
    import json

    from dkify.mcp import tools as toolmod

    root = Path.cwd()
    if not call:
        for tool in toolmod.list_tools():
            console.print(f"  [cyan]{tool['name']}[/cyan]")
            console.print(f"    [dim]{tool['description']}[/dim]")
            props = (tool["inputSchema"].get("properties") or {}).keys()
            if props:
                console.print(f"    [dim]args: {', '.join(sorted(props))}[/dim]")
        return

    kwargs: dict = {}
    for pair in arg or []:
        key, _, value = pair.partition("=")
        if not _:
            console.print(f"[red]--arg must be key=value, got {pair!r}[/red]")
            raise typer.Exit(1)
        if value in ("true", "false"):
            kwargs[key] = value == "true"
        else:
            kwargs[key] = value

    try:
        payload = toolmod.call_tool(call, kwargs, project_root=root)
    except KeyError:
        console.print(f"[red]No such tool: {call}[/red]")
        console.print(f"[dim]{', '.join(sorted(toolmod.TOOLS))}[/dim]")
        raise typer.Exit(1)
    # The result goes to STDOUT so `dkify mcp tools --call … | jq` works; every other line
    # this command writes is on stderr.
    print(json.dumps(payload, indent=2, default=str))




#: How the server is registered with an agent. Shaped for `normalize_mcp_spec`, which is
#: the same door a pack's declaration goes through — there is no second path for dkify's
#: own server, deliberately.
#:
#: `dkify` UNQUALIFIED, not an absolute path. `_rel` leaves a command outside the project
#: alone, so this resolves on PATH wherever the agent runs, and a moved or cloned checkout
#: needs no rehoming. The cost is that an agent launched with a PATH that lacks dkify gets
#: a server that will not start — which `dkify doctor` can say, and a baked-in absolute
#: path to one machine's venv could not be repaired at all.
CORE_MCP_SERVERS = {
    "dkify": {
        "transport": "stdio",
        "command": "dkify",
        "args": ["mcp", "serve"],
        "description": "dkify project state: current feature, stages, tasks, graph, tags, mesh.",
    }
}


def register(project_root: Path, agents) -> list[str]:
    """Add dkify's own MCP server to each agent's config. Idempotent, merge-aware.

    Returns the files touched. Every adapter's `scaffold_mcp` merges rather than writing,
    so a project with its own servers keeps them and a second run changes nothing.
    """
    from dkify.agents import INTEGRATIONS

    touched: list[str] = []
    for name in agents:
        integration = INTEGRATIONS.get(name)
        if integration is None:
            continue
        adapter = integration()
        if adapter.mcp_config_path(project_root) is None:
            continue                      # no MCP surface; nothing to register with
        touched.extend(adapter.scaffold_mcp(project_root, CORE_MCP_SERVERS))
    return touched


__all__ = ["CORE_MCP_SERVERS", "mcp_app", "register"]
