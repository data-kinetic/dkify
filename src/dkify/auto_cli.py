"""`dkify auto` — run the pipeline, and be able to say where it got to."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from dkify.ledger import Ledger
from dkify.agents.runtime import UnsupportedInvocation
from dkify.agents.models import UnknownAlias
from dkify.config import execution_mode
from dkify.pipeline import PipelineError, load_pipeline, run_pipeline
from dkify.pipeline.auto import adopt_feature, reconcile_phase
from dkify.pipeline.auto_interactive import AutoInteractiveError

auto_app = typer.Typer(help="Run the autonomous spec pipeline.", no_args_is_help=True)
console = Console()

_MARK = {"done": "[green]✓[/green]", "done_with_findings": "[yellow]✓[/yellow]", "blocked": "[yellow]≡[/yellow]",
         "failed": "[red]✗[/red]", "skipped": "[dim]·[/dim]"}


def _root() -> Path:
    root = Path.cwd()
    if not (root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    return root


def _render(outcomes) -> None:
    table = Table(show_header=True, header_style="dim")
    table.add_column("", width=2)
    table.add_column("phase")
    table.add_column("run", style="dim")
    table.add_column("model", style="dim")
    table.add_column("note", style="dim")
    for o in outcomes:
        table.add_row(_MARK[o.status], o.phase.command, o.run_id or "—", o.model or "—", o.detail)
    console.print(table)
    for o in outcomes:
        if o.status in ("blocked", "failed") and o.detail:
            console.print(f"{o.phase.command}: {o.detail}", markup=False)


def _refuse_headless_in_interactive(verb: str) -> None:
    console.print("[yellow]execution.mode is `interactive`.[/yellow] "
                  f"`auto {verb}` spawns an agent per phase, which is the slow path here "
                  "and, for Cursor, a CLI that does not share the IDE login.")
    console.print("  Interactive loop:  [bold]dkify auto next[/bold] -> do the phase -> "
                  "[bold]dkify auto verify[/bold]")
    console.print("  Force this anyway:  [bold]--headless[/bold]")
    raise typer.Exit(2)


@auto_app.command("run")
def cmd_run(
    brief: str = typer.Argument("", help="A brief file or a description. Passed to /dk-specify."),
    agent: str = typer.Option(..., "--agent", help="Agent adapter to launch (required)."),
    model: str = typer.Option(None, "--model", "-m", help="A dkify alias from .dk/models.yaml."),
    budget: float = typer.Option(None, "--budget", help="USD ceiling for the whole run."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the phases and spend nothing."),
    execution_profile: str = typer.Option(None, "--execution-profile", help="Hosted Carbon profile UUID; local auto does not select hosted runners."),
    force_headless: bool = typer.Option(False, "--headless",
        help="Spawn an agent per phase even when execution.mode is interactive."),
) -> None:
    """specify → clarify → plan → tasks → graph → analyze, each a real invocation."""
    root = _root()
    if not dry_run and execution_mode(root) == "interactive" and not force_headless:
        _refuse_headless_in_interactive("run")
    if execution_profile:
        console.print("[red]--execution-profile is for hosted Carbon dispatch; local auto remains explicit.[/red]")
        raise typer.Exit(1)
    try:
        run_id, outcomes = run_pipeline(
            root, agent=agent, brief=brief, model=model, budget_usd=budget, dry_run=dry_run,
            on_phase=lambda p, s: console.print(f"  [dim]{s:8}[/dim] {p.command}") if s == "start" else None,
        )
    except (PipelineError, UnsupportedInvocation, UnknownAlias) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    console.print()
    _render(outcomes)
    if run_id:
        console.print(f"\n  run [bold]{run_id}[/bold]")
    else:
        console.print("\n  [dim]preview only — no run was allocated[/dim]")

    failed = [o for o in outcomes if o.status == "failed"]
    if failed:
        console.print(
            f"\n[yellow]{len(failed)} phase(s) failed.[/yellow]  "
            f"Fix, then:  dkify auto resume {run_id}\n"
        )
        raise typer.Exit(1)
    if any(o.status == "blocked" for o in outcomes):
        console.print("\n[yellow]Pipeline blocked. Resolve the reported boundary before continuing.[/yellow]")
        raise typer.Exit(1)
    console.print("\n  Next:  /dk-stage init   or   /dk-implement\n")


@auto_app.command("resume")
def cmd_resume(
    run_id: str = typer.Argument(..., help="The run to continue. `dkify auto status` lists them."),
    answer: str = typer.Option("", "--answer", help="Answer the retained blocked clarification; resume verifies recorded resolution."),
    brief: str = typer.Option("", "--brief", help="Recover the original brief for a run made before input retention."),
    agent: str = typer.Option(..., "--agent", help="Agent adapter to launch (required)."),
    model: str = typer.Option(None, "--model", "-m"),
    budget: float = typer.Option(None, "--budget"),
    force_headless: bool = typer.Option(False, "--headless",
        help="Spawn an agent per phase even when execution.mode is interactive."),
) -> None:
    """Continue a pipeline from the first phase that has no successful record.

    This is what a phase boundary being a process boundary buys. The old `dk-auto` held
    its audit trail in memory until the last step, so a session that died at phase four
    had produced four phases of artifacts and no record of having done so.
    """
    root = _root()
    if execution_mode(root) == "interactive" and not force_headless:
        _refuse_headless_in_interactive("resume")
    try:
        _rid, outcomes = run_pipeline(
            root, agent=agent, brief=brief, model=model, answer=answer, budget_usd=budget, resume_run_id=run_id,
            on_phase=lambda p, s: console.print(f"  [dim]{s:8}[/dim] {p.command}") if s == "start" else None,
        )
    except (PipelineError, UnsupportedInvocation, UnknownAlias) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print()
    _render(outcomes)
    if any(o.status in ("failed", "blocked") for o in outcomes):
        raise typer.Exit(1)


@auto_app.command("status")
def cmd_status(
    run_id: str = typer.Argument(None, help="Default: the most recent pipeline run."),
    history: bool = typer.Option(False, "--history", help="Show every attempt instead of one effective row per phase."),
) -> None:
    """What a pipeline run did, phase by phase."""
    root = _root()
    ledger = Ledger(root)
    if run_id is None:
        latest = ledger.latest(command="dk-auto")
        if latest is None:
            console.print("[dim]No pipeline runs recorded.[/dim]")
            return
        run_id = latest["run_id"]

    record = ledger.load(run_id)
    if record is None:
        console.print(f"[red]No run {run_id}.[/red]")
        raise typer.Exit(1)

    console.print(f"\n  [bold]{run_id}[/bold]   {record.get('outcome')}"
                  f"   [dim]{record.get('feature') or 'no feature recorded'}[/dim]\n")
    table = Table(show_header=True, header_style="dim")
    table.add_column("phase")
    table.add_column("outcome")
    table.add_column("reported")
    table.add_column("attempts", justify="right")
    table.add_column("run", style="dim")
    table.add_column("model")
    table.add_column("spend", justify="right")
    table.add_column("boundary")
    from dkify.pipeline.clarification import detail
    rows = ledger.children(run_id)
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row.get("command"))] = counts.get(str(row.get("command")), 0) + 1
    if not history:
        effective = {}
        for row in rows:
            effective[str(row.get("command"))] = row
        rows = list(effective.values())
    for row in rows:
        child = ledger.load(row["run_id"]) or row
        reported = (child.get("result") or {}).get("reported_outcome") or "—"
        spend = child.get("cost_actual_usd")
        table.add_row(row.get("command", "?"), row.get("outcome", "?"), str(reported),
                      str(counts.get(str(row.get("command")), 1)), row.get("run_id", ""),
                      child.get("model_id") or child.get("model_alias") or "—",
                      f"${spend:.4f}" if isinstance(spend, (int, float)) else "—", detail(child))
    console.print(table)
    console.print("phases: " + ", ".join(str(row.get("command")) for row in rows), markup=False)

    for boundary in record.get("blockers") or []:
        console.print(boundary, markup=False)

    pipeline = load_pipeline(root)
    from dkify.pipeline.auto import _completed
    done = _completed(ledger, run_id)
    remaining = [p.command for p in pipeline.phases if p.command not in done]
    if remaining:
        console.print(f"\n  remaining: {', '.join(remaining)}")
        console.print(f"  dkify auto resume {run_id}\n")
        console.print("  For a blocked clarification: append --answer 'your answer'.")


@auto_app.command("reconcile")
def cmd_reconcile(
    run_id: str = typer.Argument(...),
    phase: str = typer.Option(..., "--phase"),
    outcome: str = typer.Option(..., "--outcome"),
    reason: str = typer.Option(..., "--reason"),
) -> None:
    """Audit and override one phase verdict after verifying its required artifact."""
    import getpass
    try:
        attempt = reconcile_phase(_root(), run_id, phase, outcome, reason, actor=getpass.getuser())
    except PipelineError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]reconciled[/green] {attempt} → {outcome}")


@auto_app.command("adopt")
def cmd_adopt(
    run_id: str = typer.Argument(..., help="The pipeline run. `dkify auto status` lists them."),
    feature: str = typer.Option(..., "--feature", help="An existing feature directory, e.g. .dk/specs/001-name."),
    reason: str = typer.Option(..., "--reason", help="Why. Recorded with your user name, and required."),
) -> None:
    """Adopt the feature an interrupted specify left behind, so resume continues from it."""
    import getpass
    try:
        result = adopt_feature(_root(), run_id, feature, reason=reason, actor=getpass.getuser())
    except PipelineError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    if not result and not result.stopped_at:
        console.print("[dim]Nothing new to adopt; the run already records these phases.[/dim]")
        return
    if result:
        console.print(f"[green]adopted[/green] {', '.join(result)}")
    if result.stopped_at:
        # Never "nothing new" here: adoption stopped short of the end of the pipeline
        # for a reason the operator needs to see, not because everything is recorded
        # (#244 finding 2 and finding 5).
        console.print(
            f"stopped at {result.stopped_at}: {result.reason}; use dkify auto reconcile for that phase",
            markup=False,
        )
    if result:
        console.print(f"  Next:  dkify auto resume {run_id} --agent <agent>", markup=False)


@auto_app.command("next")
def cmd_next(
    brief: str = typer.Argument("", help="A brief file or a description. Required to start a new pipeline."),
    agent: str = typer.Option(None, "--agent", help="The agent doing the work. Defaults to the project's only configured agent."),
    parent: str = typer.Option(None, "--run", help="Continue this pipeline run. Default: the open one."),
    model: str = typer.Option(None, "--model", "-m"),
) -> None:
    """Open the next pipeline phase for INTERACTIVE execution.

    `auto run` strings phases together headlessly. Interactive cannot do that in one
    process — the caller IS the agent. The loop is: next, do the named /dk-* command
    from its canonical body, verify, repeat.
    """
    from dkify.implement_cli import _interactive_agent
    from dkify.pipeline.auto_interactive import begin_phase, open_phase_runs

    root = _root()
    agent = _interactive_agent(root, agent)
    already = open_phase_runs(root)
    if already:
        rec = already[0]
        console.print(f"[yellow]{rec.get('command')} is already open[/yellow] "
                      f"(run [cyan]{rec.get('run_id')}[/cyan]).")
        console.print("  Finish it: [bold]dkify auto verify[/bold]")
        raise typer.Exit(1)
    try:
        opened = begin_phase(root, agent=agent, brief=brief, parent_run_id=parent, model=model)
    except AutoInteractiveError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]opened[/green] {opened.command}  run [cyan]{opened.run_id}[/cyan]")
    console.print(f"  pipeline [cyan]{opened.parent_run_id}[/cyan]")
    if opened.arguments:
        console.print(f"  arguments: {opened.arguments}", markup=False)
    console.print(
        f"\n  In this session, execute {opened.slash} from `.dk/commands/{opened.command}.md`.\n"
        f"  Then: [bold]dkify auto verify[/bold]"
    )


@auto_app.command("verify")
def cmd_verify(
    run: str = typer.Option(None, "--run", help="Phase run id. Omit to resolve the one open phase."),
    feature: str = typer.Option(None, "--feature", "-f"),
    note: str = typer.Option(None, "--note", help="One line: what this phase established. Required for analyze if analysis.md is absent."),
) -> None:
    """Record the phase the caller just ran, from its artifact. Does not spawn an agent."""
    from dkify.pipeline.auto_interactive import verify_phase

    root = _root()
    try:
        result = verify_phase(root, run, feature=feature, note=note)
    except AutoInteractiveError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]{result['outcome']}[/green] {result['command']}  run [cyan]{result['run_id']}[/cyan]")
    if result.get("feature"):
        console.print(f"  feature {result['feature']}")
    if result.get("artifact"):
        console.print(f"  artifact {result['artifact']}")
    if result["outcome"] == "blocked":
        raise typer.Exit(1)
    if result.get("next_command"):
        console.print(f"\n  Next: [bold]dkify auto next[/bold]  ({result['next_command']})")
    else:
        console.print("\n  Next:  /dk-stage init   or   /dk-implement")


@auto_app.command("abandon")
def cmd_abandon(
    run: str = typer.Option(None, "--run", help="Phase run id. Omit to abandon the one open phase."),
    reason: str = typer.Option(None, "--reason"),
) -> None:
    """Close an open interactive phase without verifying it. Leaves the working tree alone."""
    from dkify.pipeline.auto_interactive import abandon_phase, open_phase_runs

    root = _root()
    if not run:
        candidates = open_phase_runs(root)
        if not candidates:
            console.print("[dim]No open interactive phase.[/dim]")
            return
        if len(candidates) > 1:
            console.print("[red]more than one open phase; name it with --run:[/red]")
            for rec in candidates:
                console.print(f"  {rec.get('command')}  {rec.get('run_id')}")
            raise typer.Exit(1)
        run = candidates[0]["run_id"]
    try:
        state = abandon_phase(root, run, reason=reason)
    except AutoInteractiveError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"[yellow]abandoned[/yellow] {state.get('command')}  ({run})")
    console.print("  The working tree was not touched — inspect or discard it yourself.")


@auto_app.command("show")
def cmd_show() -> None:
    """The declared pipeline. Edit `.dk/pipelines/auto.yaml` to change it."""
    root = _root()
    try:
        pipeline = load_pipeline(root)
    except (PipelineError, UnsupportedInvocation, UnknownAlias) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    table = Table(show_header=True, header_style="dim")
    table.add_column("#", justify="right")
    table.add_column("command")
    table.add_column("on fail")
    table.add_column("notes", style="dim")
    for i, p in enumerate(pipeline.phases, 1):
        notes = []
        if p.guard:
            notes.append(f"guard: {p.guard}")
        if not p.idempotent:
            notes.append("not idempotent")
        if p.loop_until:
            notes.append(f"loop until {p.loop_until} (max {p.max_loops})")
        if p.max_retries:
            notes.append(f"{p.max_retries} retry")
        table.add_row(str(i), p.command, p.on_fail, "; ".join(notes))
    console.print(table)
