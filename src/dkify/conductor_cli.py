"""`dkify conductor` — durable implementation supervisor."""
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from dkify.ledger import Ledger
from dkify.pipeline.conductor import ConductorError, cancel_conductor, run_conductor

conductor_app = typer.Typer(help="Supervise durable feature implementation.", no_args_is_help=True)
console = Console()


def _run(feature: str, agent: str, model: str | None, budget: float | None,
         strategy: str, resume: str | None = None) -> None:
    try:
        run_id, outcome = run_conductor(
            Path.cwd(), feature=feature, agent=agent, model=model,
            budget_usd=budget, strategy=strategy, resume_run_id=resume,
            on_notice=lambda message: console.print(f"[yellow]warning:[/yellow] {escape(message)}"),
        )
    except (ConductorError, RuntimeError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"{run_id}  {outcome}")
    if outcome != "done":
        raise typer.Exit(1)


@conductor_app.command("run")
def cmd_run(feature: str = typer.Option(..., "--feature"),
            agent: str = typer.Option(..., "--agent"),
            model: str = typer.Option(None, "--model"),
            budget: float = typer.Option(None, "--budget"),
            strategy: str = typer.Option("auto", "--strategy"),
            execution_profile: str = typer.Option(None, "--execution-profile")) -> None:
    if execution_profile:
        console.print("[red]--execution-profile is for hosted Carbon dispatch; local conductor remains explicit.[/red]")
        raise typer.Exit(1)
    _run(feature, agent, model, budget, strategy)


@conductor_app.command("resume")
def cmd_resume(run_id: str, agent: str = typer.Option(..., "--agent"),
               strategy: str = typer.Option("auto", "--strategy")) -> None:
    record = Ledger(Path.cwd()).load(run_id) or {}
    feature = record.get("feature")
    if not feature:
        console.print("[red]Conductor run has no feature.[/red]")
        raise typer.Exit(1)
    _run(str(feature), agent, record.get("model_alias"), record.get("budget_usd"), strategy, run_id)


@conductor_app.command("status")
def cmd_status(run_id: str) -> None:
    ledger = Ledger(Path.cwd())
    record = ledger.load(run_id)
    if record is None:
        raise typer.Exit(1)
    table = Table("run", "command", "outcome", "spend")
    table.add_row(run_id, str(record.get("command")), str(record.get("outcome")),
                  str(record.get("cost_actual_usd") or "—"))
    for row in ledger.children(run_id):
        child = ledger.load(row["run_id"]) or row
        table.add_row(str(row["run_id"]), str(row.get("command")), str(row.get("outcome")),
                      str(child.get("cost_actual_usd") or "—"))
    console.print(table)


@conductor_app.command("cancel")
def cmd_cancel(run_id: str, reason: str = typer.Option(..., "--reason")) -> None:
    try:
        cancel_conductor(Path.cwd(), run_id, reason=reason)
    except ConductorError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"[yellow]cancelled[/yellow] {run_id}")
