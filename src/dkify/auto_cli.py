"""`dkify auto` — run the pipeline, and be able to say where it got to."""

from __future__ import annotations

import sys
from pathlib import Path

import typer
from rich.table import Table

from dkify.ledger import Ledger
from dkify.agents.runtime import UnsupportedInvocation
from dkify.agents.models import UnknownAlias
from dkify.pipeline import PipelineError, load_pipeline, run_pipeline
from dkify.pipeline.auto import adopt_feature, reconcile_phase, verdict_label

auto_app = typer.Typer(help="Run the autonomous spec pipeline.", no_args_is_help=True)
from dkify.output import console
from dkify import output

#: Off a terminal (CI, `| tee`, a background agent) Rich falls back to 80 columns, which
#: truncated run ids to `2026-09…` — the ids `reconcile` and `adopt` need (#347). A log
#: has no width to fit, so it gets a wide one unless COLUMNS says otherwise; run-id
#: columns print ids whole at any width.
_PIPED_WIDTH = 240


@auto_app.callback()
def _console_width() -> None:
    """Off a terminal, an explicit COLUMNS wins; the wide default applies only when unset."""
    import os
    if console.is_terminal:
        console.width = None
        return
    columns = os.environ.get("COLUMNS", "").strip()
    console.width = int(columns) if columns.isdigit() and int(columns) > 0 else _PIPED_WIDTH

_MARK = {"done": "[green]✓[/green]", "done_with_findings": "[yellow]✓[/yellow]", "blocked": "[yellow]≡[/yellow]",
         "failed": "[red]✗[/red]", "skipped": "[dim]·[/dim]"}


def _root() -> Path:
    root = Path.cwd()
    if not (root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    return root


def _spend(usd) -> str:
    return f"${usd:.4f}" if isinstance(usd, (int, float)) else "—"


def _id_column(table: Table, header: str, ids) -> None:
    """A run-id column that always prints each id whole, whatever the width (#347)."""
    table.add_column(header, style="dim", no_wrap=True, overflow="fold",
                     min_width=max((len(str(i)) for i in ids if i), default=1))


def _print_table(table: Table) -> None:
    """Print at the console width, or wider when the table's data cannot fit in it: a
    narrow COLUMNS may wrap the free text, never squeeze an id or an outcome away."""
    from rich.cells import cell_len
    from rich.measure import Measurement
    for column in table.columns:
        if column.no_wrap:
            # A column that must not wrap is as wide as its widest cell, or Rich elides it.
            texts = [str(column.header), *(str(c) for c in column._cells)]
            column.min_width = max(column.min_width or 0, *(cell_len(t) for t in texts))
    needed = Measurement.get(console, console.options.update(width=10_000), table).minimum
    width = console.width
    console.width = max(width, needed)
    try:
        console.print(table)
    finally:
        console.width = width


def _phase_line(o) -> None:
    """One line per finished phase, as it finishes: what a log needs (#347)."""
    if o.status == "skipped":
        console.print(f"  {o.status:8} {o.phase.command}  {o.detail}", markup=False)
        return
    console.print(f"  {o.status:8} {o.phase.command}  {o.run_id or '—'}  {_spend(o.cost_usd)}  "
                  f"{o.model or '—'}", markup=False, soft_wrap=True)


def _start_line(phase, status) -> None:
    if status == "start":
        console.print(f"  [dim]{status:8}[/dim] {phase.command}")


def _render(outcomes) -> None:
    table = Table(show_header=True, header_style="dim")
    table.add_column("", width=2)
    table.add_column("phase", no_wrap=True)
    _id_column(table, "run", [o.run_id for o in outcomes])
    table.add_column("model", style="dim", no_wrap=True)
    table.add_column("spend", justify="right", no_wrap=True)
    table.add_column("note", style="dim", min_width=12)
    for o in outcomes:
        table.add_row(_MARK[o.status], o.phase.command, o.run_id or "—", o.model or "—",
                      _spend(o.cost_usd), o.detail)
    _print_table(table)
    costs = [o.cost_usd for o in outcomes if isinstance(o.cost_usd, (int, float))]
    if costs:
        console.print(f"  spend: {_spend(sum(costs))} across {len(costs)} phase run(s)", markup=False)
    for o in outcomes:
        if o.status in ("blocked", "failed") and o.detail:
            console.print(f"{o.phase.command}: {o.detail}", markup=False)


def _decisions(ask: bool | None) -> str | None:
    """`--ask/--no-ask` as a `decisions` value; None leaves it to the run and config (#243)."""
    return None if ask is None else ("human" if ask else "auto")


def _reason(outcomes) -> None:
    """One stderr line naming why the pipeline did not finish; the table stays on stdout."""
    stopped = next((o for o in outcomes if o.status in ("failed", "blocked")), None)
    if stopped is None:
        return
    detail = (stopped.detail or "").strip()
    detail = detail.splitlines()[0][:300] if detail else stopped.status
    try:
        sys.stderr.write(f"dkify auto: {stopped.status}: {stopped.phase.command}: {detail}\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def _stopped(exc: BaseException) -> typer.Exit:
    """The line a pipeline that stopped early leaves on stderr, and its exit code (#349).

    Written with a bare `write`, not Rich: this runs on the way out of a signal or an
    unexpected error, and must not depend on anything that could itself fail there.
    """
    from dkify.runtime.agent_process import describe, exit_code, is_interrupt
    what = "stopped" if is_interrupt(exc) else "failed"
    try:
        sys.stderr.write(f"dkify auto: {what}: {describe(exc)}. Any in-flight phase and the pipeline "
                         "run are recorded as ended; `dkify auto status` shows where it stopped.\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    return typer.Exit(exit_code(exc))


@auto_app.command("run")
def cmd_run(
    brief: str = typer.Argument("", help="A brief file or a description. Passed to /dk-specify."),
    agent: str = typer.Option(..., "--agent", help="Agent adapter to launch (required)."),
    model: str = typer.Option(None, "--model", "-m", help="A dkify alias from .dk/models.yaml."),
    budget: float = typer.Option(None, "--budget", help="USD ceiling for the whole run."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the phases and spend nothing."),
    ask: bool = typer.Option(None, "--ask/--no-ask", help="Have a person answer clarify's questions "
                             "(decisions: human), or the agent (auto), for this run. Default: config."),
    execution_profile: str = typer.Option(None, "--execution-profile", help="Hosted Carbon profile UUID; local auto does not select hosted runners."),
) -> None:
    """specify → clarify → plan → tasks → graph → analyze, each a real invocation."""
    root = _root()
    if execution_profile:
        console.print("[red]--execution-profile is for hosted Carbon dispatch; local auto remains explicit.[/red]")
        raise typer.Exit(1)
    try:
        run_id, outcomes = run_pipeline(
            root, agent=agent, brief=brief, model=model, budget_usd=budget, dry_run=dry_run,
            decisions=_decisions(ask),
            on_phase=_start_line, on_outcome=_phase_line,
        )
    except (PipelineError, UnsupportedInvocation, UnknownAlias) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except BaseException as exc:
        raise _stopped(exc) from exc

    console.print()
    _render(outcomes)
    if run_id:
        console.print(f"\n  run [bold]{run_id}[/bold]")
    else:
        # A preview ran nothing, so there is nothing to hand off to (#343).
        console.print("\n  [dim]preview only — no run was allocated[/dim]")
        console.print("  Run without --dry-run to start.\n")
        return

    _reason(outcomes)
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
    ask: bool = typer.Option(None, "--ask/--no-ask", help="Change who answers clarify from here on. "
                             "Default: what the run started with."),
) -> None:
    """Continue a pipeline from the first phase that has no successful record.

    This is what a phase boundary being a process boundary buys. The old `dk-auto` held
    its audit trail in memory until the last step, so a session that died at phase four
    had produced four phases of artifacts and no record of having done so.
    """
    root = _root()
    try:
        _rid, outcomes = run_pipeline(
            root, agent=agent, brief=brief, model=model, answer=answer, budget_usd=budget, resume_run_id=run_id,
            decisions=_decisions(ask),
            on_phase=_start_line, on_outcome=_phase_line,
        )
    except (PipelineError, UnsupportedInvocation, UnknownAlias) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except BaseException as exc:
        raise _stopped(exc) from exc
    console.print()
    _render(outcomes)
    _reason(outcomes)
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

    from dkify.pipeline import liveness
    from dkify.pipeline.auto import _completed, _feature_from
    # #344: a record with no `ended_at` is either still going or dead, and only the
    # run's lock can say which. The feature is read the way resume reads it, from the
    # phases, because the parent only records it when the pipeline closes.
    owner = liveness.owner(ledger.run_dir(run_id))

    def _shown(row: dict, *, running: bool | None = None) -> str:
        if row.get("ended_at") or row.get("outcome") != "no_result":
            return str(row.get("outcome", "?"))
        live = owner is not None if running is None else running
        return "running" if live else "interrupted"

    feature = record.get("feature") or _feature_from(ledger, run_id)
    console.print(f"\n  [bold]{run_id}[/bold]   {_shown(record)}"
                  f"   [dim]{feature or 'no feature recorded'}[/dim]\n")
    from dkify.pipeline.clarification import detail
    rows = ledger.children(run_id)
    table = Table(show_header=True, header_style="dim")
    table.add_column("phase", no_wrap=True)
    table.add_column("outcome", no_wrap=True)
    table.add_column("reported", no_wrap=True)
    table.add_column("attempts", justify="right", no_wrap=True)
    _id_column(table, "run", [row.get("run_id") for row in rows])
    table.add_column("model", no_wrap=True)
    table.add_column("spend", justify="right", no_wrap=True)
    table.add_column("boundary", min_width=12)
    # Only the newest open attempt can be the one a live pipeline is running; an older
    # open one was killed and left behind (Bugbot on #415).
    open_rows = [row["run_id"] for row in rows
                 if not (ledger.load(row["run_id"]) or row).get("ended_at")
                 and row.get("outcome") == "no_result"]
    in_flight = open_rows[-1] if open_rows and owner is not None else None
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
        label = verdict_label(child)
        if label:
            # An operator's verdict stands on this attempt; say which kind (#350).
            reported = label if reported in ("—", "adopted") else f"{label} (reported {reported})"
        spend = child.get("cost_actual_usd")
        table.add_row(row.get("command", "?"), _shown(child, running=row.get("run_id") == in_flight), str(reported),
                      str(counts.get(str(row.get("command")), 1)), row.get("run_id", ""),
                      child.get("model_id") or child.get("model_alias") or "—",
                      _spend(spend), detail(child))
    _print_table(table)
    console.print("phases: " + ", ".join(str(row.get("command")) for row in rows), markup=False)

    for boundary in record.get("blockers") or []:
        console.print(boundary, markup=False)

    pipeline = load_pipeline(root)
    done = _completed(ledger, run_id)
    remaining = [p.command for p in pipeline.phases if p.command not in done]
    if remaining:
        console.print(f"\n  remaining: {', '.join(remaining)}")
        if owner is not None:
            # Resuming a live run starts a second agent on the same phase (#344).
            console.print(f"  run {run_id} is live ({liveness.describe(owner)}); "
                          "wait for it, or stop it before resuming.\n", markup=False)
            return
        console.print(f"  dkify auto resume {run_id}\n")
        console.print("  For a blocked clarification: append --answer 'your answer'.")


@auto_app.command("reconcile")
def cmd_reconcile(
    run_id: str = typer.Argument(...),
    phase: str = typer.Option(..., "--phase"),
    outcome: str = typer.Option(..., "--outcome"),
    reason: str = typer.Option(..., "--reason"),
    attempt: str = typer.Option(None, "--attempt", help="The attempt's run id. Default: the phase's latest attempt."),
) -> None:
    """Audit and override one phase verdict after verifying its required artifact."""
    import getpass
    try:
        attempt = reconcile_phase(_root(), run_id, phase, outcome, reason, actor=getpass.getuser(),
                                  attempt=attempt)
    except PipelineError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(f"[green]reconciled[/green] {attempt} → {outcome}")


@auto_app.command("adopt")
def cmd_adopt(
    run_id: str = typer.Argument(..., help="The pipeline run. `dkify auto status` lists them."),
    feature: str = typer.Option(..., "--feature", help="An existing feature directory, e.g. .dk/specs/001-name."),
    reason: str = typer.Option(..., "--reason", help="Why. Recorded with your user name, and required."),
) -> None:
    """Adopt the feature an interrupted specify left behind, so resume continues from it.

    Records the feature on the run, then marks done every following phase whose
    artifact is already in the feature directory (spec.md, plan.md, tasks.md), in
    pipeline order, stopping at the first one that is missing or blocked. Graph is
    never adopted.
    """
    import getpass
    try:
        result = adopt_feature(_root(), run_id, feature, reason=reason, actor=getpass.getuser())
    except PipelineError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    if not result and not result.stopped_at:
        console.print("[dim]Nothing new to adopt; the run already records these phases.[/dim]")
        return
    if result:
        adopted = ", ".join(f"{c} ({result.artifacts[c]})" if c in result.artifacts else c for c in result)
        console.print(f"[green]adopted[/green] {adopted}")
        if len(result) > 1:
            console.print("  adopt records every phase whose artifact is already present, in pipeline order",
                          markup=False)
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


@auto_app.command("show")
def cmd_show() -> None:
    """The declared pipeline. Edit `.dk/pipelines/auto.yaml` to change it."""
    root = _root()
    try:
        pipeline = load_pipeline(root)
    except (PipelineError, UnsupportedInvocation, UnknownAlias) as exc:
        output.error(exc, console=console)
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
        if p.decisions:
            notes.append(f"decisions: {p.decisions}")
        table.add_row(str(i), p.command, p.on_fail, "; ".join(notes))
    console.print(table)
