"""`dkify profile` — which command set this project installs.

A profile FILTERS the core catalog. It does not own files, it is not additive, and there
is exactly one of them per project. That is what makes it a different mechanism from a
pack, which is many, additive, and owns everything it brings. Modelling an exclusive
selector as a member of an additive set invites "I installed the dev pack and the full
pack", and would make `dkify pack remove dev` a legal command that deletes half the
pipeline.

Changing a profile does not get its own idempotency machinery: it re-plans and hands the
result to the same manifest/refresh decision table every other write goes through. So a
command that drops out of the profile is removed only if it still matches what dkify
wrote; a command you edited is reported and left alone.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from dkify import commands
from dkify.config import read_config, resolve_profile, write_config

profile_app = typer.Typer(help="Show or change which command set this project installs.", no_args_is_help=True)
from dkify.output import console


def _load(project_root: Path):
    from dkify.scaffold.init import _find_templates_dir

    cfg = read_config(project_root)
    if not cfg:
        console.print("[red]No .dk/config.yaml here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    return cfg, commands.load_catalog(_find_templates_dir())


def _apply(project_root: Path, cfg: dict) -> None:
    """Persist, then re-plan through the normal upgrade path."""
    write_config(project_root, cfg)
    console.print("[dim]Applying — `dkify upgrade` reconciles the command files.[/dim]")
    console.print("  dkify upgrade")


@profile_app.command("show")
def cmd_show() -> None:
    """The active profile, and the whole catalog with what is in and what is out."""
    root = Path.cwd()
    cfg, catalog = _load(root)
    profile, overrides = resolve_profile(cfg)
    active = {s.name for s in commands.resolve(catalog, profile, overrides, project_root=root)}

    add = set(overrides.get("add") or ())
    remove = set(overrides.get("remove") or ())

    console.print(f"\n  profile: [bold]{profile}[/bold]   ({len(active)} of {len(catalog)} commands)\n")

    table = Table(show_header=True, header_style="dim")
    table.add_column("", width=3)
    table.add_column("command")
    table.add_column("profiles", style="dim")
    table.add_column("why", style="dim")
    for spec in catalog:
        on = spec.name in active
        why = ""
        if spec.name in add:
            why = "added by override"
        elif spec.name in remove:
            why = "removed by override"
        table.add_row(
            "[green]✓[/green]" if on else "[dim]·[/dim]",
            spec.name if on else f"[dim]{spec.name}[/dim]",
            ", ".join(spec.profiles),
            why,
        )
    console.print(table)
    console.print("\n  dkify profile set <minimal|dev|full>   ·   dkify profile add|remove <command>\n")


@profile_app.command("set")
def cmd_set(name: str = typer.Argument(..., help="minimal | dev | full")) -> None:
    """Switch profile. Overrides are kept — they are yours, not the profile's."""
    root = Path.cwd()
    cfg, catalog = _load(root)
    if name not in commands.PROFILES:
        console.print(f"[red]Unknown profile: {name}[/red]  (valid: {', '.join(commands.PROFILES)})")
        raise typer.Exit(1)

    before = {s.name for s in commands.resolve(catalog, *resolve_profile(cfg), project_root=root)}
    cfg["profile"] = name
    after = {s.name for s in commands.resolve(catalog, name, cfg.get("profile_overrides") or {},
                                              project_root=root)}

    for n in sorted(after - before):
        console.print(f"  [green]+[/green] {n}")
    for n in sorted(before - after):
        console.print(f"  [yellow]-[/yellow] {n}")
    if before == after:
        console.print("  [dim]no change to the command set[/dim]")
    _apply(root, cfg)


@profile_app.command("add")
def cmd_add(name: str = typer.Argument(..., help="A command to install regardless of profile.")) -> None:
    """Install one command the profile leaves out."""
    _override(name, "add")


@profile_app.command("remove")
def cmd_remove(name: str = typer.Argument(..., help="A command to leave out regardless of profile.")) -> None:
    """Leave out one command the profile includes."""
    _override(name, "remove")


def _override(name: str, side: str) -> None:
    root = Path.cwd()
    cfg, catalog = _load(root)
    if name not in {s.name for s in catalog}:
        console.print(f"[red]{name} is not a command.[/red]  Run `dkify profile show` for the catalog.")
        raise typer.Exit(1)

    ov = cfg.setdefault("profile_overrides", {"add": [], "remove": []})
    other = "remove" if side == "add" else "add"
    # A name on both sides is contradictory rather than clever — moving it is the only
    # reading that does what the user just asked for.
    ov.setdefault(other, [])
    if name in ov[other]:
        ov[other].remove(name)
    ov.setdefault(side, [])
    if name in ov[side]:
        console.print(f"  [dim]{name} is already in profile_overrides.{side}[/dim]")
    else:
        ov[side].append(name)
        ov[side].sort()
        console.print(f"  [green]{name}[/green] -> profile_overrides.{side}")
    _apply(root, cfg)
