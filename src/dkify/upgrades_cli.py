"""dkify upgrades — evaluate available fixes across repo deployments.

`dkify upgrades --scan [paths...]` runs the same offline manifest-vs-template
classification as `dkify check --updates`, but for MULTIPLE checkouts at once —
typically the sibling repos where dkify is deployed (carbon-monorepo, dk-alchemy).
One command answers "which of my repos have the conductor / gates / budget fix,
which don't, and what's the diff".

No network, no writes: it reads each checkout's `.dk/manifest.json` and compares
against the CURRENT dkify's templates. `--apply <repo>` delegates to that repo's
own `dkify upgrade` (after a `--check`), so the upgrade stays the checkout's own
decision.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from dkify.scaffold.init import _find_templates_dir

app = typer.Typer(help="Evaluate available dkify fixes across repo deployments.", no_args_is_help=True)
console = Console()


def _scan_one(repo: Path) -> dict:
    """Offline per-repo drift summary. Returns counts + the behind list."""
    from dkify import __version__
    from dkify.config import resolve_profile
    from dkify.scaffold.artifacts import build_core_plan
    from dkify.scaffold.manifest import load as load_manifest
    from dkify.scaffold.refresh import Mode, Status, apply

    dk = repo / ".dk"
    if not (dk / "manifest.json").is_file():
        return {"error": "no .dk/manifest.json (not a dkify-managed checkout?)"}
    if not (dk / "config.yaml").is_file():
        return {"error": "no .dk/config.yaml"}

    m = load_manifest(repo)
    if m.state in ("future", "corrupt"):
        return {"error": f"manifest {m.state} — cannot compare"}

    import yaml

    config = yaml.safe_load((dk / "config.yaml").read_text())
    ai = config.get("ai", [])
    if isinstance(ai, str):
        ai = [ai]
    plan = build_core_plan(repo, config, _find_templates_dir(), agents=ai)
    report = apply(plan, m, repo, mode=Mode.CHECK, dkify_version=__version__)

    return {
        "behind": [o.artifact.rel for o in report.of(Status.UPDATE)],
        "missing": [o.artifact.rel for o in report.of(Status.ADD)],
        "conflicts": [o.artifact.rel for o in report.of(Status.CONFLICT)],
    }


@app.command("scan")
def cmd_scan(
    paths: list[str] = typer.Argument(None, help="Repo paths to scan. Default: the current checkout."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="List every behind file per repo."),
) -> None:
    """Evaluate available fixes across the given (default: this) repo deployments."""
    if not paths:
        paths = ["."]

    rows = []
    for raw in paths:
        repo = Path(raw).resolve()
        if not repo.is_dir():
            console.print(f"[red]not a directory: {repo}[/red]")
            raise typer.Exit(2)
        rows.append((repo, _scan_one(repo)))

    table = Table(title="dkify fixes available across deployments", show_header=True)
    table.add_column("repo", style="cyan")
    table.add_column("behind", justify="right", style="yellow")
    table.add_column("missing", justify="right", style="yellow")
    table.add_column("conflict", justify="right", style="red")
    table.add_column("state", style="green")

    any_pending = False
    for repo, res in rows:
        if "error" in res:
            table.add_row(repo.name, "—", "—", "—", f"[red]{res['error']}[/red]")
            continue
        behind, missing, conflicts = res["behind"], res["missing"], res["conflicts"]
        pending = len(behind) + len(missing) + len(conflicts)
        any_pending = any_pending or pending > 0
        state = "up to date" if not pending else f"{pending} fix(es) available"
        table.add_row(
            repo.name, str(len(behind)), str(len(missing)), str(len(conflicts)), state
        )
        if verbose and pending:
            for rel in behind + missing + conflicts:
                console.print(f"    {repo.name}: {rel}")
    console.print(table)

    console.print("\n  [dim]run `dkify upgrades scan --verbose` for details, or "
                  "`dkify upgrade --check` inside a repo to preview what would change.[/dim]")
    raise typer.Exit(1 if any_pending else 0)