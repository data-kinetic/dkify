"""`dkify agents` — what each agent can do here, and whether it actually works.

`dkify check` answers "was this scaffolded correctly?" and `dkify doctor` answers "will
it run on this machine?". Neither answers "can I drive this agent headlessly, and with
what?", which is the question `dk-swarm` and `dk-auto` need settled before they bet a
budget on an agent.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import typer
from rich.table import Table

from dkify.agents import INTEGRATIONS
from dkify.agents.runtime import Tier, UnsupportedInvocation

agents_app = typer.Typer(help="Inspect and verify the agent runtimes.", no_args_is_help=True)
from dkify.output import console
from dkify import output

_TIER_NOTE = {
    Tier.A: "certified — conformance passes and it is covered in CI",
    Tier.B: "best effort — works, conformance advisory",
    Tier.C: "emit only — files are written, headless execution is not claimed",
}


@agents_app.command("list")
def cmd_list() -> None:
    """Every registered agent, what its CLI can do, and whether it is installed."""
    table = Table(show_header=True, header_style="dim")
    table.add_column("agent")
    table.add_column("tier", justify="center")
    table.add_column("on PATH", justify="center")
    table.add_column("headless", justify="center")
    table.add_column("json", justify="center")
    table.add_column("worktree", justify="center")
    table.add_column("budget", justify="center")
    table.add_column("resume", justify="center")

    def mark(v: bool) -> str:
        return "[green]•[/green]" if v else "[dim]·[/dim]"

    for key in sorted(INTEGRATIONS):
        it = INTEGRATIONS[key]()
        c = it.capabilities
        found = shutil.which(it.cli_binary) is not None
        table.add_row(
            key,
            {"A": "[green]A[/green]", "B": "[yellow]B[/yellow]", "C": "[dim]C[/dim]"}[c.tier.value],
            mark(found),
            mark(c.headless),
            mark(c.structured_stdout),
            mark(c.worktree_native),
            mark(c.budget_flag),
            mark(c.session_resume),
        )
    console.print(table)

    # Named below the table rather than in a cell, so it cannot be the thing an 80-column
    # terminal truncates. This IS the hazard: cursor's CLI is `cursor-agent`, and a PATH
    # probe that assumed the key would report a working install as missing.
    renamed = [
        (k, INTEGRATIONS[k]().cli_binary)
        for k in sorted(INTEGRATIONS)
        if INTEGRATIONS[k]().cli_binary != k
    ]
    if renamed:
        console.print(
            "\n[dim]binary differs from the agent name: "
            + ", ".join(f"{k} -> {b}" for k, b in renamed)
            + "[/dim]"
        )

    console.print(
        "\n[dim]budget: only an agent with its own dollar flag can enforce a ceiling in-process.\n"
        "Everywhere else dkify enforces it around the run, and a timeout is the hard stop.[/dim]\n"
    )


@agents_app.command("plan")
def cmd_plan(
    agent: str = typer.Argument(..., help="Which agent."),
    command: str = typer.Argument(..., help="Which dk command, e.g. dk-plan."),
    arguments: str = typer.Option("", "--arguments", "-a"),
    model: str = typer.Option(None, "--model", "-m", help="A dkify alias from .dk/models.yaml."),
    budget: float = typer.Option(None, "--budget", help="USD ceiling for this run."),
) -> None:
    """Print the exact command line dkify would run. Spends nothing.

    The argv is built and returned rather than executed precisely so this is possible:
    a dry run that shows the real thing, not a description of it.
    """
    from dkify.runtime.invoke import build

    try:
        _spec, argv, run = build(
            agent,
            command,
            project_root=Path.cwd(),
            arguments=arguments,
            model=model,
            budget_usd=budget,
            run_id="preview",
        )
    except UnsupportedInvocation as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)

    console.print("\n  [dim]Preview only; no run is allocated.[/dim]")
    if argv.metadata:
        console.print(f"  provider={argv.metadata.get('provider')} model={argv.metadata.get('model')} source={argv.metadata.get('source')}")
    if argv.prewrite:
        for path in argv.prewrite:
            console.print(f"  [dim]writes first[/dim] {path}")
    console.print("\n" + " ".join(_quote(a) for a in argv.argv) + "\n")
    if argv.stdin is not None:
        console.print(f"  [dim](the body — {len(argv.stdin)} chars — goes on stdin)[/dim]\n")


def _quote(arg: str) -> str:
    if len(arg) > 120:
        return f"'<{len(arg)} chars>'"
    return f"'{arg}'" if (" " in arg or "\n" in arg) else arg


#: Any well-formed id. Conformance only checks where the token lands; nothing is resumed.
_PROBE_SESSION = "00000000-0000-4000-8000-000000000000"


def _resume_problem(key: str, declared: bool, project_root: Path) -> str | None:
    """A declared resume must put the token on the argv; an undeclared one must be refused.
    Failing either is a resume request that silently runs a fresh session, which is what
    codex did while it declared a resume it never passed (DKOSPLAT-95)."""
    from dkify.runtime.invoke import build

    try:
        _spec, argv, _run = build(key, "dk-plan", project_root=project_root, model="mid",
                                  resume_token=_PROBE_SESSION)
    except UnsupportedInvocation as exc:
        return f"declares session_resume but refuses a resume: {exc}" if declared else None
    except Exception as exc:  # noqa: BLE001 — a conformance report, not a crash
        return f"a resume build raised {type(exc).__name__}: {exc}"
    if not declared:
        return "does not declare session_resume but accepted a resume token"
    if _PROBE_SESSION not in argv.argv:
        return "declares session_resume but the session token never reaches its argv"
    return None


@agents_app.command("conformance")
def cmd_conformance(
    tier: str = typer.Option(None, "--tier", help="Only agents at this tier (A, B, C)."),
    agent: str = typer.Option(None, "--agent", help="Only this agent."),
) -> None:
    """Check that each agent's declared capabilities hold up.

    Static checks only — this spends nothing and needs no API key. It verifies that an
    adapter which CLAIMS to be headless builds an argv that starts with its binary, and
    that a declared session resume puts the token on that argv while an undeclared one is
    refused. A live conformance run belongs behind an explicit flag, because it costs money.
    """
    from dkify.runtime.invoke import build

    project_root = Path.cwd()
    if not (project_root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)

    keys = [agent] if agent else sorted(INTEGRATIONS)
    if agent and agent not in INTEGRATIONS:
        console.print(f"[red]Unknown agent: {agent}[/red]")
        raise typer.Exit(1)
    if tier:
        keys = [k for k in keys if INTEGRATIONS[k]().capabilities.tier.value == tier.upper()]

    failures = 0
    for key in keys:
        it = INTEGRATIONS[key]()
        caps = it.capabilities
        problems: list[str] = []

        # Whether the binary is installed HERE is deliberately not a conformance problem.
        # Conformance is about the adapter honouring its own declaration; installation is
        # a property of the machine, and `doctor` DK024 reports it. CI installs no agent
        # CLIs, so folding the two together made every certified adapter fail there.
        on_path = shutil.which(it.cli_binary) is not None

        if caps.headless:
            try:
                _spec, argv, _run = build(key, "dk-plan", project_root=project_root, model="mid")
                if not argv.argv:
                    problems.append("headless_invoke produced an empty argv")
                elif argv.argv[0] != it.cli_binary:
                    problems.append(f"argv starts with {argv.argv[0]!r}, not {it.cli_binary!r}")
            except UnsupportedInvocation as exc:
                problems.append(f"claims headless but refuses: {exc}")
            except Exception as exc:  # noqa: BLE001 — a conformance report, not a crash
                problems.append(f"headless_invoke raised {type(exc).__name__}: {exc}")
            if not problems:
                problem = _resume_problem(key, caps.session_resume, project_root)
                if problem:
                    problems.append(problem)
        else:
            try:
                build(key, "dk-plan", project_root=project_root)
                problems.append("is not headless but headless_invoke did not refuse")
            except UnsupportedInvocation:
                pass
            except Exception:
                pass

        if problems:
            failures += 1
            console.print(f"  [red]✗[/red] {key} [dim]({_TIER_NOTE[caps.tier]})[/dim]")
            for p in problems:
                console.print(f"      {p}")
        else:
            note = "" if on_path else "  [dim](binary not installed here)[/dim]"
            console.print(f"  [green]✓[/green] {key}{note}")

    if failures:
        console.print(f"\n[red]{failures} agent(s) did not conform.[/red]")
        raise typer.Exit(1)
    console.print(f"\n[green]{len(keys)} agent(s) conform.[/green]")
