"""`dkify store` and `dkify models` — local sqlite store and model scorecard."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from dkify.config import default_store_block, read_config
from dkify.store.db import current_version, db_path, init_store, open_store
from dkify.store.runs import error_rows, remaining_rows, scorecard_rows
from dkify.store.work import ingest_work

console = Console()

store_app = typer.Typer(help="Local sqlite store (runs, mesh, remaining work, scorecard).")
models_app = typer.Typer(help="OpenRouter model catalog review and scorecard.")


def _root() -> Path:
    return Path.cwd()


@store_app.command("init")
def cmd_init() -> None:
    """Create `.dk/dkify.sqlite` and apply schema."""
    root = _root()
    path = init_store(root, read_config(root))
    console.print(f"[green]store[/green] {path}")


@store_app.command("migrate")
def cmd_migrate() -> None:
    """Apply schema migrations to the existing DB."""
    root = _root()
    with open_store(root) as con:
        version = current_version(con)
    console.print(f"[green]schema[/green] version {version}")


@store_app.command("recover")
def cmd_recover(apply: bool = typer.Option(False, "--apply", help="Import only missing archive rows."),
                as_json: bool = typer.Option(False, "--json")) -> None:
    """Report archive/SQLite differences; --apply never overwrites conflicting SQLite rows."""
    import json
    from dkify.ledger import Ledger
    from dkify.ledger.store import LedgerError
    try:
        report = Ledger(_root()).recover_archive(apply=apply)
    except LedgerError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    if as_json:
        print(json.dumps(report))
    else:
        for key, rows in report.items():
            console.print(f"{key}: {len(rows)}")
            for run_id in rows:
                console.print(f"  {run_id}")
        if not apply and report["missing"]:
            console.print("Run `dkify store recover --apply` to import missing rows; conflicts remain untouched.")
    if report["conflicting"] or report["invalid"]:
        raise typer.Exit(1)


@store_app.command("repair")
def cmd_repair(apply: bool = typer.Option(False, "--apply", help="Regenerate projections from SQLite."),
               as_json: bool = typer.Option(False, "--json")) -> None:
    """Check run.json/index.jsonl projections and explicitly repair divergence."""
    import json
    from dkify.ledger import Ledger
    report = Ledger(_root()).repair_projections(apply=apply)
    if as_json:
        print(json.dumps(report))
    else:
        for key, rows in report.items():
            console.print(f"{key}: {len(rows)}")
            for run_id in rows:
                console.print(f"  {run_id}")
    if not apply and (report["missing"] or report["divergent"]):
        raise typer.Exit(1)


@store_app.command("status")
def cmd_status() -> None:
    """DB path, schema version, run and remaining counts."""
    root = _root()
    path = db_path(root, read_config(root))
    table = Table(title="dkify store")
    table.add_column("Property", style="bold")
    table.add_column("Value")
    if not path.exists():
        table.add_row("DB", f"[red]missing[/red] {path}")
        console.print(table)
        console.print("[dim]run `dkify store init`[/dim]")
        raise typer.Exit(1)
    ingest_work(root)
    with open_store(root) as con:
        n_runs = con.execute("SELECT COUNT(*) AS n FROM runs").fetchone()["n"]
        n_work = con.execute("SELECT COUNT(*) AS n FROM work_items WHERE tick = 0").fetchone()["n"]
        n_err = con.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
        version = current_version(con)
    table.add_row("DB", str(path))
    table.add_row("Schema", str(version))
    table.add_row("Runs", str(n_runs))
    table.add_row("Remaining", str(n_work))
    table.add_row("Events", str(n_err))
    console.print(table)


@store_app.command("query")
def cmd_query(sql: str = typer.Argument(..., help="Read-only SQL (SELECT/WITH only).")) -> None:
    """Run a read-only query against the store."""
    stripped = sql.strip().lstrip("(").upper()
    if not (stripped.startswith("SELECT") or stripped.startswith("WITH")):
        console.print("[red]only SELECT/WITH queries are allowed[/red]")
        raise typer.Exit(2)
    root = _root()
    with open_store(root) as con:
        rows = con.execute(sql).fetchall()
    if not rows:
        console.print("[dim](no rows)[/dim]")
        return
    table = Table()
    for key in rows[0].keys():
        table.add_column(key)
    for row in rows:
        table.add_row(*[str(row[k]) if row[k] is not None else "" for k in row.keys()])
    console.print(table)


@store_app.command("remaining")
def cmd_remaining() -> None:
    """Work still open, from work_items (refreshed from tasks.md + ledger)."""
    root = _root()
    ingest_work(root)
    rows = remaining_rows(root)
    if not rows:
        console.print("[green]no remaining work[/green]")
        return
    table = Table(title="Remaining work")
    table.add_column("feature")
    table.add_column("task")
    table.add_column("stage")
    table.add_column("last_outcome")
    table.add_column("error")
    for r in rows:
        table.add_row(
            str(r.get("feature") or ""),
            str(r.get("task_id") or ""),
            str(r.get("stage") or ""),
            str(r.get("last_outcome") or ""),
            str(r.get("last_error") or ""),
        )
    console.print(table)


@store_app.command("errors")
def cmd_errors(limit: int = typer.Option(50, "--limit")) -> None:
    """Recent errors from telemetry events."""
    root = _root()
    rows = error_rows(root, limit=limit)
    if not rows:
        console.print("[green]no errors recorded[/green]")
        return
    table = Table(title="Errors")
    table.add_column("when")
    table.add_column("kind")
    table.add_column("task")
    table.add_column("detail")
    for r in rows:
        table.add_row(
            str(r.get("created_at") or ""),
            str(r.get("kind") or ""),
            str(r.get("task_id") or ""),
            str(r.get("detail") or ""),
        )
    console.print(table)


@store_app.command("serve")
def cmd_serve(
    port: int | None = typer.Option(None, "--port"),
    tailscale: bool = typer.Option(False, "--tailscale"),
) -> None:
    """Serve the store as JSON on 127.0.0.1. Optional Tailscale MagicDNS."""
    root = _root()
    cfg = read_config(root)
    block = {**default_store_block(), **(cfg.get("store") or {})}
    serve = block.get("serve") if isinstance(block.get("serve"), dict) else {}
    bind_port = int(port or serve.get("port") or 7420)
    from dkify.store.http import serve_forever

    server = serve_forever(root, port=bind_port)
    console.print(f"[green]store[/green] http://127.0.0.1:{bind_port}/v1/status")
    if tailscale:
        from dkify.store.tailscale import TailscaleError, serve_background

        try:
            serve_background(bind_port)
            console.print("[green]tailscale serve[/green] background on this port")
        except TailscaleError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        console.print("\n[dim]stopped[/dim]")


@models_app.command("review")
def cmd_review(
    dry_run: bool = typer.Option(True, "--dry-run/--live"),
    budget_usd: float | None = typer.Option(None, "--budget-usd"),
    max_new: int | None = typer.Option(None, "--max-new"),
) -> None:
    """Discover catalog ids; --live saves discovery. No quality benchmark is implied."""
    from dkify.store.models_review import review_models

    root = _root()
    cfg = read_config(root)
    review_cfg = ((cfg.get("store") or {}).get("models") or {}).get("review") or {}
    result = review_models(
        root,
        dry_run=dry_run,
        budget_usd=float(budget_usd if budget_usd is not None else review_cfg.get("budget_usd") or 2.0),
        max_new_models=int(max_new if max_new is not None else review_cfg.get("max_new_models") or 3),
    )
    console.print(
        f"catalog={result['catalog_size']} new={len(result['new_ids'])} "
        f"skipped={len(result['skipped'])} dry_run={result['dry_run']}"
    )
    for mid in result["new_ids"]:
        console.print(f"  + {mid}")
    console.print("[dim]No benchmark run. Use dkd bench with a configured suite and budget for measured quality.[/dim]")


@models_app.command("schedule")
def cmd_schedule(weekly: bool = typer.Option(True, "--weekly/--no-weekly")) -> None:
    """Install a weekly launchd plist (macOS) for `dkify models review --dry-run`."""
    if not weekly:
        console.print("[dim]nothing to install[/dim]")
        return
    from dkify.store.models_review import install_launchd

    dest = install_launchd(_root())
    console.print(f"[green]scheduled[/green] {dest}")
    console.print("[dim]Linux: a systemd user timer with `dkify models review --dry-run`[/dim]")


@models_app.command("scorecard")
def cmd_scorecard() -> None:
    """Print the model scorecard from sqlite."""
    rows = scorecard_rows(_root())
    if not rows:
        console.print("[dim]no scores yet — `dkify models review`[/dim]")
        return
    table = Table(title="Model scorecard")
    table.add_column("alias")
    table.add_column("n")
    table.add_column("passes")
    table.add_column("latency")
    table.add_column("cost")
    for r in rows:
        table.add_row(
            str(r.get("alias") or ""),
            str(r.get("n") or 0),
            str(r.get("passes") or 0),
            f"{r['mean_latency_s']:.2f}" if r.get("mean_latency_s") is not None else "",
            f"{r['mean_cost_usd']:.4f}" if r.get("mean_cost_usd") is not None else "",
        )
    console.print(table)
