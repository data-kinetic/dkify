"""`dkify tag` — run the checks the tags declare, and say which ones nobody has written."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.table import Table

from dkify.tags import TAGS_REL, load_tags
from dkify.tags.check import failures, run_tags
from dkify.tags.migrate import migrate, render_markdown

tag_app = typer.Typer(help="Principle tags and efficiency budgets.", no_args_is_help=True)
from dkify.output import console

_MARK = {"pass": "[green]✓[/green]", "fail": "[red]✗[/red]", "skip": "[dim]·[/dim]"}


def _root() -> Path:
    root = Path.cwd()
    if not (root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    return root


def _changed_paths(root: Path) -> list[str]:
    """What git says changed — staged, unstaged, and untracked.

    Scoping to this is what makes a per-edit hook viable at all: running every
    project-wide grep on each `Write` would make the hook slower than the edit.
    """
    from dkify.pipeline import gitops

    files = set(gitops.changed_files(root))
    proc = gitops._git(root, "diff", "--cached", "--name-only", check=False)
    files |= {line.strip() for line in proc.stdout.splitlines() if line.strip()}
    proc = gitops._git(root, "ls-files", "--others", "--exclude-standard", check=False)
    files |= {line.strip() for line in proc.stdout.splitlines() if line.strip()}
    return sorted(files)


@tag_app.command("check")
def cmd_check(
    tag: list[str] = typer.Option(None, "--tag", "-t", help="Only these tags. Repeatable."),
    changed: bool = typer.Option(False, "--changed", help="Only files git reports as changed."),
    severity: str = typer.Option("error", "--severity", help="Fail on this level or worse."),
    as_json: bool = typer.Option(False, "--json"),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Print only failures."),
    lint: bool = typer.Option(False, "--lint", help="Report how many checks are still `manual`."),
) -> None:
    """Run every active tag's checks. Exits non-zero on a failure at or above `--severity`."""
    root = _root()
    tagfile = load_tags(root)
    if not tagfile.tags:
        if as_json:
            print(json.dumps({"verdict": "skipped", "reason": "no tags declared", "checks": []}))
        else:
            console.print(f"[yellow]SKIPPED[/yellow] No tags declared ({TAGS_REL} is absent or empty).")
        raise typer.Exit(2)

    paths = _changed_paths(root) if changed else None
    if changed and not paths:
        if not quiet:
            console.print("[dim]Nothing changed.[/dim]")
        return

    results = run_tags(tagfile, root, only=list(tag) if tag else None, changed=paths)
    if not results:
        if as_json:
            print(json.dumps({"verdict": "skipped", "reason": "zero checks ran", "checks": []}))
        else:
            console.print("[yellow]SKIPPED[/yellow] zero tag checks ran.")
        raise typer.Exit(2)

    if as_json:
        print(json.dumps([
            {"tag": r.tag_id, "check": r.index, "kind": r.kind, "status": r.status,
             "severity": r.severity, "message": r.message, "files": r.files}
            for r in results
        ], indent=2))
    else:
        shown = [r for r in results if not quiet or r.status == "fail"]
        if shown:
            table = Table(show_header=True, header_style="dim")
            table.add_column("", width=2)
            table.add_column("tag")
            table.add_column("check", style="dim")
            table.add_column("detail", style="dim")
            for r in shown:
                detail = r.message
                if r.files:
                    detail += "  " + ", ".join(r.files[:3]) + ("  …" if len(r.files) > 3 else "")
                table.add_row(_MARK[r.status], f"[{r.tag_id}]", r.kind, detail)
            console.print(table)

    if lint:
        manual = [r for r in results if r.kind == "manual"]
        if manual:
            console.print(
                f"\n[yellow]{len(manual)} check(s) are still `manual`[/yellow] — a "
                f"placeholder carrying prose that was never a check.\n"
                f"  Replace each with a grep, a command, or a pytest selector in {TAGS_REL}.\n"
            )
        else:
            console.print("\n[green]Every check is runnable.[/green]\n")

    bad = failures(results, severity)
    if bad:
        if not as_json:
            console.print(f"\n[red]{len(bad)} tag check(s) failed.[/red]")
            for r in bad:
                tag_obj = tagfile.tag(r.tag_id)
                if tag_obj and tag_obj.guidance:
                    console.print(f"  [dim][{r.tag_id}] {tag_obj.guidance.strip().splitlines()[0]}[/dim]")
            console.print()
        raise typer.Exit(1)


@tag_app.command("list")
def cmd_list() -> None:
    """The catalogue — what is active, what is available, and what is only a placeholder."""
    root = _root()
    tagfile = load_tags(root)
    if not tagfile.tags and not tagfile.budgets:
        console.print(f"[dim]No tags declared ({TAGS_REL}).[/dim]")
        return

    table = Table(show_header=True, header_style="dim")
    table.add_column("", width=2)
    table.add_column("tag")
    table.add_column("principle")
    table.add_column("enforcement", style="dim")
    for t in tagfile.tags:
        kinds = ", ".join(sorted({c.kind for c in t.enforce})) or "none"
        if all(c.kind == "manual" for c in t.enforce):
            kinds = "[yellow]manual only[/yellow]"
        table.add_row(
            "[green]•[/green]" if t.active else "[dim]·[/dim]",
            f"[{t.id}]", t.title, kinds,
        )
    console.print(table)

    if tagfile.budgets:
        console.print("\n  [dim]efficiency budgets[/dim]")
        b_table = Table(show_header=True, header_style="dim")
        b_table.add_column("budget")
        b_table.add_column("enforcement")
        b_table.add_column("constraint", style="dim")
        for b in tagfile.budgets:
            detail = ", ".join(f"{k}: {v}" for k, v in (b.limits or {}).items()) or \
                     ", ".join(f"{k} {v}" for k, v in (b.routing or {}).items())
            colour = "green" if b.enforcement == "hard" else "yellow"
            b_table.add_row(f"[{b.id}]", f"[{colour}]{b.enforcement}[/{colour}]", detail)
        console.print(b_table)
        console.print(
            "\n  [dim]hard: refused at the point of spending.  "
            "scored: measured afterwards from the agent's own record of its tool calls "
            "(dkify tag score <run-id>).[/dim]\n"
        )


@tag_app.command("score")
def cmd_score(
    run_id: str = typer.Argument(..., help="A run id, as `dkify runs list` shows it."),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Score a finished run against the scored budgets (CTXBG, REREAD).

    Counted from the agent's own record of its tool calls: Claude Code's session log, or
    dkd's transcript. A run with no such record (codex, goose, an interactive run, a
    session log Claude Code has since deleted) is reported `unmeasured` with the reason,
    and exits 2, never as zero reads.
    """
    from dataclasses import asdict

    from dkify.ledger.store import LedgerError
    from dkify.tags.budgets import score_run

    root = _root()
    try:
        score = score_run(root, run_id, load_tags(root))
    except LedgerError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    if as_json:
        print(json.dumps({"run_id": run_id, "measured": score.measured,
                          "lower_bound": score.lower_bound, **asdict(score)}, indent=2))
    elif not score.measured:
        console.print(f"[yellow]unmeasured[/yellow] {run_id}: {score.unmeasured}")
    else:
        through = f" ({score.shell_reads} read(s) through the shell)" if score.shell_reads else ""
        console.print(
            f"  {run_id}  [dim]from the {score.source}[/dim]\n"
            f"  {score.tool_calls} tool call(s), {score.files_read} distinct file(s) read"
            f"{through}, {score.duplicate_reads} re-read(s)"
        )
        if score.lower_bound:
            console.print(
                f"  [dim]lower bounds: {score.shell_unclassified} of {score.shell_calls} shell "
                f"command(s) not understood; a file one of them read is not counted[/dim]")
        for note in score.notes:
            console.print(f"  [yellow]{note}[/yellow]")
    if not score.measured:
        raise typer.Exit(2)


@tag_app.command("migrate")
def cmd_migrate(
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Convert the `.dk/memory/tags.md` table into `.dk/tags.yaml`.

    Every migrated check lands as `manual`, carrying the prose that used to sit in the
    Enforcement column. Manual checks report SKIP rather than PASS, so the debt is
    countable instead of invisible — silently promoting "Grep log statements for key
    patterns" to a passing tag would be the same lie the column already told, with a
    green tick beside it.
    """
    root = _root()
    tagfile, manual, notes = migrate(root, dry_run=dry_run)
    for note in notes:
        console.print(f"  [dim]{note}[/dim]")
    if not tagfile.tags:
        raise typer.Exit(1)
    console.print(
        f"\n  {len(tagfile.tags)} tag(s){' (dry run — nothing written)' if dry_run else ''}"
        f", {manual} new placeholder check(s).\n"
        f"  Replace each `manual` with a real check:  dkify tag check --lint\n"
    )


@tag_app.command("render")
def cmd_render() -> None:
    """Regenerate the human view at `.dk/memory/tags.md` from `.dk/tags.yaml`.

    Marker-spliced like every other co-owned file, so a team's notes around the table
    survive — and the table can never drift from the checks that actually run.
    """
    root = _root()
    tagfile = load_tags(root)
    if not tagfile.tags:
        console.print(f"[dim]Nothing to render ({TAGS_REL} is absent or empty).[/dim]")
        return

    from dkify.scaffold.context import ContextBlockError, splice

    path = root / ".dk" / "memory" / "tags.md"
    existing = path.read_text() if path.exists() else ""
    try:
        updated = splice(existing, render_markdown(tagfile))
    except ContextBlockError as exc:
        from dkify import output
        output.warn(f"{path.name}: {exc}  Nothing written.", console=console)
        raise typer.Exit(1)
    if updated == existing:
        console.print(f"  [dim]unchanged[/dim] {path.relative_to(root)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(updated)
    console.print(f"  [green]updated[/green] {path.relative_to(root)}")

    # And push it onward. The generated context block renders the ACTIVE TAG TABLE out of
    # `tags.md`, so a tag change that stops here has updated the file nobody reads and not
    # the five files every agent reads first. Chained rather than documented as a second
    # step, because a second step is a step somebody forgets.
    from dkify.agents import INTEGRATIONS
    from dkify.config import read_config
    from dkify.scaffold.context import ContextBlockError as _CBE
    from dkify.scaffold.context import refresh_context

    cfg = read_config(root)
    agents = [a for a in (cfg.get("ai") or []) if a in INTEGRATIONS]
    touched: set[str] = set()
    for name in agents:
        integration = INTEGRATIONS[name]()
        try:
            if refresh_context(
                root, integration,
                project_name=cfg.get("name") or root.name,
                agents=agents, packs=cfg.get("packs") or [], config=cfg,
            ):
                touched.add(integration.context_file_path(root).name)
        except _CBE:
            console.print(f"  [yellow]skipped[/yellow] {integration.context_file_path(root).name}"
                          f" — one dk:generated marker without the other")
    for name in sorted(touched):
        console.print(f"  [green]updated[/green] {name}")
