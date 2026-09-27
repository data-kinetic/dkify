"""`dkify graph` — build the dependency model, and ask it the questions the planners need.

The queries are the product. A graph nobody reads is a file; these are what turn it into
the thing `dk-swarm`, `dk-stage`, `dk-implement` and `dk-analyze` were each approximating
with a regex.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.markup import escape
from rich.table import Table

from dkify.graph import build_graph, load_graph, save_graph, staleness
from dkify.graph.fingerprint import HELD, HELD_GLYPHS
from dkify.graph.render import to_dot, to_mermaid, waves_table
from dkify.output import emit_json

graph_app = typer.Typer(help="The project's dependency graph.", no_args_is_help=True)
from dkify.output import console
from dkify import output


def _short(node_id: str) -> str:
    return node_id.split("/")[-1].split(":")[-1]


def _require(project_root: Path, *, strict: bool = False):
    """Load the graph, and be honest about whether it still describes the project.

    Answering from a stale graph without saying so is the exact failure of the heuristics
    this replaces — `dk-swarm` reading a prose section that no longer matched the tasks.
    """
    graph = load_graph(project_root)
    if graph is None:
        console.print("[yellow]No graph yet.[/yellow]  Run `dkify graph build`.")
        raise typer.Exit(1)
    stale = staleness(project_root, graph)
    if stale:
        msg = f"the graph is stale — {', '.join(stale[:3])}" + (" …" if len(stale) > 3 else "")
        if strict:
            console.print(f"[red]{msg}[/red]\n  dkify graph build")
            raise typer.Exit(1)
        console.print(f"[yellow]warning:[/yellow] {msg}  [dim](dkify graph build)[/dim]\n")
    return graph


def _report_diagnostics(graph) -> int:
    errors = [d for d in graph.diagnostics if d.level == "error"]
    for d in graph.diagnostics:
        colour = {"error": "red", "warn": "yellow", "info": "dim"}[d.level]
        console.print(f"  [{colour}]{d.level}[/{colour}] {d.code}  {d.message}")
    return len(errors)


@graph_app.command("build")
def cmd_build(
    feature: str = typer.Option(None, "--feature", "-f", help="Only this feature dir."),
    check: bool = typer.Option(False, "--check", help="Fail if the committed graph is out of date. Writes nothing."),
) -> None:
    """Rebuild `.dk/graph/graph.json` from `.dk/specs/*/tasks.md`."""
    root = Path.cwd()
    if not (root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)

    graph = build_graph(root, feature=feature)

    if check:
        existing = load_graph(root)
        if existing is None:
            console.print("[red]No graph committed.[/red]  dkify graph build")
            raise typer.Exit(1)
        if existing.to_dict() != graph.to_dict():
            console.print("[red]The committed graph is out of date.[/red]  dkify graph build")
            raise typer.Exit(1)
        console.print("[green]Graph is up to date.[/green]")
        return

    path = save_graph(root, graph)
    tasks = len(graph.of_type("task"))
    declared = sum(1 for e in graph.edges if e.type == "depends-on")
    inferred = sum(1 for e in graph.edges if e.type == "conflicts-with")
    console.print(
        f"  {path.relative_to(root)}  —  {tasks} task(s), "
        f"{declared} declared dependency(ies), {inferred} inferred conflict(s)"
    )
    if graph.diagnostics:
        console.print()
        _report_diagnostics(graph)


def _held_note(graph, waves: list[list[str]], feature: str | None) -> tuple[int, str] | None:
    """`(n, "N task(s) wait on held rows: T005 ⏸")` for unscheduled tasks behind a held row.

    Read over every depends-on edge, as `Graph.waves` is: a task the table leaves out
    because a held row sits somewhere under it should be counted, not silently missing.
    """
    scheduled = {t for wave in waves for t in wave}
    waiting = 0
    roots: set[str] = set()
    for node in graph.of_type("task"):
        if (node.attrs.get("done") or node.attrs.get("status") in HELD or node.id in scheduled
                or (feature is not None and node.attrs.get("feature") != feature)):
            continue
        found: set[str] = set()
        seen = {node.id}
        frontier = [node.id]
        while frontier:
            current = frontier.pop()
            for dep in graph.dependencies(current):
                target = graph.node(dep)
                if dep in seen or target is None or target.attrs.get("done"):
                    continue
                seen.add(dep)
                if target.attrs.get("status") in HELD:
                    found.add(dep)
                else:
                    frontier.append(dep)
        if found:
            waiting += 1
            roots |= found
    if not waiting:
        return None
    names = ", ".join(
        f"{_short(r)} {HELD_GLYPHS.get(graph.node(r).attrs.get('status'), '')}".rstrip()
        for r in sorted(roots)
    )
    return waiting, f"{waiting} task(s) wait on held rows: {names}"


@graph_app.command("waves")
def cmd_waves(
    feature: str = typer.Option(None, "--feature", "-f"),
    max_size: int = typer.Option(None, "--max", help="Cap tasks per wave."),
    as_json: bool = typer.Option(False, "--json"),
    strict: bool = typer.Option(False, "--strict", help="Refuse to answer from a stale graph."),
) -> None:
    """Safe parallel waves — the plan `dk-swarm` should execute.

    A wave is a set of tasks whose dependencies are already satisfied AND which do not
    write the same files as each other. That second half is what `[P]` alone cannot
    promise, and what the grep planner had no way to check.
    """
    graph = _require(Path.cwd(), strict=strict)
    waves = graph.waves(feature=feature, max_size=max_size)

    if not waves:
        if graph.cycles():
            console.print("[red]No wave plan: the dependency graph has a cycle.[/red]\n")
            _report_diagnostics(graph)
            raise typer.Exit(1)
        remaining = [n for n in graph.of_type("task")
                     if not n.attrs.get("done")
                     and (feature is None or n.attrs.get("feature") == feature)]
        unheld = [n for n in remaining if n.attrs.get("status") not in HELD]
        note = _held_note(graph, [], feature)
        if unheld and (note is None or note[0] < len(unheld)):
            console.print("[yellow]Pending tasks have unresolved prerequisites; no executable wave.[/yellow]")
            if note:
                console.print(f"[dim]{escape(note[1])}[/dim]")
            raise typer.Exit(1)
        if unheld:
            # Every pending task waits on a held row: nothing is broken, somebody parked it.
            console.print(f"[dim]Nothing to schedule — {escape(note[1])}.[/dim]")
            return
        if remaining:
            console.print("[dim]Nothing to schedule — the remaining task(s) are held "
                          f"(deferred/blocked): {', '.join(_short(n.id) for n in remaining)}.[/dim]")
            return
        console.print("[dim]Nothing to schedule — every task is done.[/dim]")
        return

    if as_json:
        emit_json(data=[[_short(t) for t in w] for w in waves], indent=None)
        return

    table = Table(show_header=True, header_style="dim")
    table.add_column("wave", justify="right")
    table.add_column("tasks")
    table.add_column("held back by", style="dim")
    for row in waves_table(graph, waves):
        table.add_row(*row)
    console.print(table)
    console.print(f"\n  [dim]{sum(len(w) for w in waves)} task(s) in {len(waves)} wave(s)[/dim]")
    note = _held_note(graph, waves, feature)
    if note:
        console.print(f"  [dim]{escape(note[1])}[/dim]")
    console.print()


@graph_app.command("cycles")
def cmd_cycles() -> None:
    """Dependency cycles. A real check, where `dk-analyze` had prose review."""
    graph = _require(Path.cwd())
    cycles = graph.cycles()
    if not cycles:
        console.print("[green]No cycles.[/green]")
        return
    for cycle in cycles:
        console.print("  [red]cycle[/red]  " + " -> ".join(_short(c) for c in cycle))
    raise typer.Exit(1)


@graph_app.command("blast-radius")
def cmd_blast(path: str = typer.Argument(..., help="A file path as written in tasks.md.")) -> None:
    """Every task that touches this file, and everything downstream of them.

    The question to ask before starting work, and the one nothing in the harness could
    answer.
    """
    graph = _require(Path.cwd())
    hits = graph.blast_radius(path)
    if not hits:
        console.print(f"[dim]No task declares {path}.[/dim]")
        return
    console.print(f"\n  {len(hits)} task(s) affected by [bold]{path}[/bold]:\n")
    for node_id in hits:
        node = graph.node(node_id)
        console.print(f"    {_short(node_id):8} {node.label if node else ''}")
    console.print()


@graph_app.command("critical-path")
def cmd_critical() -> None:
    """The longest dependency chain — what actually sets the schedule."""
    graph = _require(Path.cwd())
    path = graph.critical_path()
    if not path:
        console.print("[dim]No dependencies declared, so no critical path.[/dim]")
        return
    console.print(f"\n  {len(path)} deep:  " + " <- ".join(_short(p) for p in path) + "\n")


@graph_app.command("orphans")
def cmd_orphans() -> None:
    """Tasks that declare neither a file nor a dependency.

    Not errors — "read the docs" is a real task. But a list where most rows are orphans is
    one the graph knows nothing about, and its wave plan is a guess.
    """
    graph = _require(Path.cwd())
    orphans = graph.orphans()
    total = len(graph.of_type("task"))
    if not orphans:
        console.print(f"[green]All {total} task(s) declare a file or a dependency.[/green]")
        return
    console.print(f"\n  {len(orphans)} of {total} task(s) unconstrained:\n")
    for node_id in orphans:
        node = graph.node(node_id)
        console.print(f"    {_short(node_id):8} {node.label if node else ''}")
    console.print()


@graph_app.command("declarations")
def cmd_declarations(
    feature: str = typer.Option(None, "--feature", "-f", help="Only this feature dir."),
    tasks: Path = typer.Option(None, "--tasks", help="Check this tasks.md instead of .dk/specs/*/tasks.md."),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Rows that leave files undeclared: code with no test, a new package with no manifest.

    Warnings only — the exit code is 0 whatever it finds. Reads tasks.md directly, so it
    needs no `graph build` first. A directory that already exists is not "new".
    """
    from dkify.graph.declarations import check_declarations, check_project

    root = Path.cwd()
    if tasks is not None:
        try:
            text = tasks.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            output.error(f"Cannot read {tasks}: {exc}", console=console)
            raise typer.Exit(1)
        findings = check_declarations(text, feature=feature or tasks.parent.name, root=root)
    else:
        findings = check_project(root, feature=feature)

    if as_json:
        emit_json(data=[f.to_dict() for f in findings])
        return
    if not findings:
        console.print("[green]Every row that declares code declares its tests, and every "
                      "new package its manifest.[/green]")
        return
    console.print(f"\n  {len(findings)} warning(s):\n")
    for f in findings:
        console.print(f"  [yellow]warn[/yellow] {f.code}  {escape(f.message)}")
    console.print()


@graph_app.command("why")
def cmd_why(task: str = typer.Argument(..., help="A task id, e.g. T012.")) -> None:
    """What this task waits on, what waits on it, and which of that dkify inferred."""
    graph = _require(Path.cwd())
    qualified = task if task.startswith("task:") else f"task:{task}"
    matches = [n for n in graph.of_type("task") if _short(n.id) == task or n.id == qualified]
    if not matches:
        console.print(f"[red]No task {task}.[/red]")
        raise typer.Exit(1)
    if len(matches) > 1 and "/" not in task:
        choices = ", ".join(node.id.removeprefix("task:") for node in matches)
        console.print(f"[red]Task id {task} is ambiguous; use feature/task: {choices}.[/red]")
        raise typer.Exit(1)
    node = matches[0]

    console.print(f"\n  [bold]{_short(node.id)}[/bold]  {node.label}")
    console.print(f"  [dim]{node.attrs.get('feature', '')} · phase: {node.attrs.get('phase') or '—'}"
                  f" · {'done' if node.attrs.get('done') else 'pending'}[/dim]\n")

    for title, edges in (
        ("waits on", graph.out(node.id, "depends-on")),
        ("blocks", graph.into(node.id, "depends-on")),
    ):
        if edges:
            console.print(f"  {title}:")
            for e in edges:
                other = e.to if title == "waits on" else e.frm
                console.print(f"    {_short(other):8} [dim]({e.source})[/dim]")

    conflicts = graph.conflicts(node.id)
    if conflicts:
        console.print("  cannot share a wave with:")
        for other in sorted(conflicts):
            why = next(
                (e.why for e in graph.edges
                 if e.type == "conflicts-with" and {e.frm, e.to} == {node.id, other}),
                "",
            )
            console.print(f"    {_short(other):8} [dim]{why}[/dim]")

    files = graph.out(node.id, "touches-file")
    if files:
        console.print("  touches:")
        for e in files:
            console.print(f"    [dim]{e.to.removeprefix('file:')}[/dim]")
    console.print()


@graph_app.command("render")
def cmd_render(
    fmt: str = typer.Option("mermaid", "--format", help="mermaid | dot"),
    feature: str = typer.Option(None, "--feature", "-f"),
    show_files: bool = typer.Option(False, "--files", help="Include file nodes (verbose)."),
    out: Path = typer.Option(None, "--out", "-o", help="Write here instead of stdout."),
) -> None:
    """Draw it. Rendered from the same model the planners read, so the picture cannot
    disagree with the plan — which is what the hand-written prose section always could."""
    graph = _require(Path.cwd())
    if fmt == "dot":
        text = to_dot(graph, feature=feature)
    elif fmt == "mermaid":
        text = to_mermaid(graph, feature=feature, show_files=show_files)
    else:
        console.print(f"[red]Unknown format: {fmt}[/red]  (mermaid | dot)")
        raise typer.Exit(1)

    if out:
        out.write_text(text + "\n")
        console.print(f"  wrote {out}")
    else:
        print(text)


@graph_app.command("adopt")
def cmd_adopt(feature: str = typer.Option(None, "--feature", "-f"),
              clarify_evidence: str = typer.Option(None, "--clarify-evidence")) -> None:
    """Explicitly adopt reviewed legacy spec, clarification, plan and tasks artifacts."""
    from dkify.pipeline.refinement import certify_refinement, RefinementRequired
    from dkify.implement_cli import _feature
    root = Path.cwd()
    feature = _feature(root, feature)
    try:
        rid = certify_refinement(root, feature, clarify_evidence=clarify_evidence, adopted=True)
    except RefinementRequired as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(f"Adopted {feature}: {rid}. Artifact changes require fresh refinement evidence.")


@graph_app.command("import-triage")
def cmd_import_triage(path: Path) -> None:
    """Validate and import a dk.triage.v1 artifact; repeated imports are idempotent."""
    from dkify.graph.triage import import_triage, TriageError
    try:
        target = import_triage(Path.cwd(), path)
    except (TriageError, OSError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(str(target))


@graph_app.command("triage")
def cmd_triage(as_json: bool = typer.Option(False, "--json")) -> None:
    """Order intent batches for refinement. These are never executable task waves."""
    from dkify.graph.triage import triage_waves, TriageError
    graph = build_graph(Path.cwd())
    try:
        waves = triage_waves(graph)
    except TriageError as exc:
        _report_diagnostics(graph)
        output.error(exc, console=console)
        raise typer.Exit(1)
    if as_json:
        print(json.dumps({'waves': waves, 'intents': [n.id for n in graph.nodes if n.type in ('issue', 'intent')]}))
    else:
        for i, wave in enumerate(waves, 1):
            console.print(f"Refinement batch {i}: {', '.join(wave)}")
        console.print("Use graph refine <intent-id> to enter specify → clarify → plan → tasks.")


@graph_app.command("refine")
def cmd_refine(intent: str, agent: str = typer.Option(..., "--agent"),
               model: str = typer.Option(None, "--model"),
               budget: float = typer.Option(None, "--budget")) -> None:
    """Refine one source intent; resume its existing pipeline without a duplicate feature."""
    from dkify.pipeline.triage import refine_intent
    try:
        rid, outcomes = refine_intent(Path.cwd(), intent, agent=agent,
                                      model=model, budget_usd=budget)
    except RuntimeError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(f"Refinement {rid}")
    for outcome in outcomes:
        console.print(f"{outcome.phase.command}: {outcome.status} {outcome.detail}")
    if any(o.status not in ('done', 'skipped') for o in outcomes):
        raise typer.Exit(1)
