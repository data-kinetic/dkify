"""`dkify migrate --from dk-cli` — bringing a 0.6.x project onto v1.0.

WHY A COMMAND AND NOT JUST `upgrade`. Most of the work already belongs to `upgrade`: the
manifest engine reads a dk-cli manifest without complaint (same schema, same keys), so it
can already tell an untouched 0.6.x file from an edited one and refresh only the first.
Rehearsed against a real 0.6.0 project, a plain `upgrade` lands 33 additions and 20
refreshes with zero conflicts.

Three things it cannot do, and each is a silent wrong answer rather than a missing step:

1. THE PROFILE IS NEVER PINNED. `resolve_profile` answers `full` for a config with no
   `profile` key, deliberately — the project was installed with every command and an
   upgrade that deleted five of them because the default moved to `dev` would be exactly
   the destruction the manifest engine exists to prevent. But nothing ever WRITES the key,
   so the fallback stays load-bearing forever and the project has no recorded answer to
   "which commands is this project supposed to have".

2. THE TAG TABLE IS SILENTLY DEACTIVATED. `.dk/tags.yaml` is `seeded`, so `upgrade` writes
   the shipped catalogue — every tag `active: false`. A 0.6.x project's constraints live in
   the `.dk/memory/tags.md` table, which `upgrade` leaves exactly as it found it because it
   is seeded too. The project ends up with a markdown table listing four active tags, a
   YAML file in which all four are off, and no message about the disagreement. `tags.md` is
   supposed to be GENERATED from `tags.yaml`, so the human view is now the stale one.

3. NOBODY IS TOLD WHAT HAPPENED. A migration is the one moment where "here is what changed
   and what you still owe" is worth a paragraph.

So: `migrate` pins the profile, reconciles the tags, delegates every file to `run_upgrade`,
re-renders the human view, and reports the debt.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import typer

from dkify.output import console
from dkify import output

#: Below this, the project was scaffolded by `dk-cli` and needs this command. A project
#: with no `version` at all predates even that and is treated the same way.
FIRST_DKIFY_MAJOR = 1

SOURCES = ("tumeke-tools", "dk-cli")


def _major(version: str) -> int:
    """The leading integer of a version string, or -1 when there isn't one.

    `1.0.0.dev0` has to read as 1 and `0.6.0` as 0; anything unparseable is treated as
    older than v1.0, which is the conservative answer — it offers a migration rather than
    refusing to look at the project.
    """
    head = str(version or "").split(".", 1)[0].strip()
    try:
        return int(head)
    except ValueError:
        return -1


def looks_like_dk_cli(config: dict) -> bool:
    return _major(config.get("version", "")) < FIRST_DKIFY_MAJOR


def _migrate_tool_ownership() -> None:
    """Retire the old uv receipt before restoring the supported launcher."""
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("--tool requires uv on PATH")
    for args in (("tool", "uninstall", "dk-cli"), ("tool", "install", "--force", "dkify")):
        result = subprocess.run([uv, *args], capture_output=True, text=True, check=False)
        if result.returncode and not (args[1] == "uninstall" and "not installed" in result.stderr.lower()):
            raise RuntimeError("uv tool ownership migration failed; launcher state was not assumed")


def _profile_delta(templates_dir: Path, config: dict, target: str,
                   project_root: Path | None = None) -> tuple[list[str], list[str]]:
    """`(gained, dropped)` command names if the project's profile became `target`."""
    from dkify import commands as _cmds
    from dkify.config import resolve_profile

    catalog = _cmds.load_catalog(templates_dir)
    current_profile, overrides = resolve_profile(config)
    now = {s.name for s in _cmds.resolve(catalog, current_profile, overrides, project_root=project_root)}
    then = {s.name for s in _cmds.resolve(catalog, target, overrides, project_root=project_root)}
    return sorted(then - now), sorted(now - then)


def migrate_command(
    source: str = typer.Option(
        "dk-cli",
        "--from",
        help=f"Python scaffold source (dk-cli is the historical tumeke-tools alias). One of: {', '.join(SOURCES)}.",
    ),
    profile: str = typer.Option(
        "",
        "--profile",
        help=(
            "Profile to pin (minimal | dev | full). Defaults to `full`, which is what a "
            "pre-profiles project already has installed."
        ),
    ),
    check_only: bool = typer.Option(
        False,
        "--check",
        "--dry-run",
        help="Report what would change and write nothing. Exits non-zero if anything is pending.",
    ),
    adopt: bool = typer.Option(
        False,
        "--adopt",
        help=(
            "For a project with no manifest: keep every existing file and record a baseline. "
            "Nothing is refreshed; the NEXT template change is reported."
        ),
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help=(
            "For a project with no manifest: take dkify's version of each generated file. "
            "Previous contents are copied to .dk/.upgrade-backup/ first."
        ),
    ),
    refresh_packs: bool = typer.Option(
        False, "--packs", help="Also refresh installed packs' processes, templates and runtime."
    ),
    tool: bool = typer.Option(
        False, "--tool", help="Retire the dk-cli uv receipt first, then force-restore the dkify launcher."
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show every file added or skipped."),
) -> None:
    """Migrate a project scaffolded by dk-cli 0.6.x onto the dkify v1.0 layout."""
    from dkify import __version__
    from dkify.commands import PROFILES
    from dkify.scaffold.init import _find_templates_dir
    from dkify.scaffold.upgrade import run_upgrade

    if adopt and force:
        console.print(
            "[red]--adopt and --force contradict each other: one keeps every file, "
            "the other replaces them.[/red]"
        )
        raise typer.Exit(1)

    if source not in SOURCES:
        console.print(f"[red]Unknown --from: {source}. One of: {', '.join(SOURCES)}.[/red]")
        raise typer.Exit(1)

    project_root = Path.cwd()
    config_path = project_root / ".dk" / "config.yaml"
    if not config_path.exists():
        console.print(
            "[red]No .dk/config.yaml here.[/red]  "
            "[dim]Migration operates on an existing project; `dkify init <name>` creates one.[/dim]"
        )
        raise typer.Exit(1)

    from dkify.config import read_config, write_config

    config = read_config(project_root)  # T027
    version = str(config.get("version", "")) or "(unset)"

    if not looks_like_dk_cli(config) and "profile" in config:
        console.print(
            f"[green]Already on v1.0.[/green]  version {version}, "
            f"profile {config['profile']}.\n"
            "[dim]`dkify upgrade` is the command for ongoing updates.[/dim]"
        )
        return

    if profile and profile not in PROFILES:
        console.print(
            f"[red]Unknown --profile: {profile}. One of: {', '.join(PROFILES)}.[/red]"
        )
        raise typer.Exit(1)

    # `full`, not the `dev` default. The project already HAS every command installed, and
    # narrowing the profile as a side effect of a migration would drop commands the project
    # has been using — silently, since a dropped-and-unmodified file is removed without a
    # prompt. Choosing `dev` here has to be a thing the operator typed.
    target_profile = profile or "full"

    # ---- 0. can this project tell dkify's output from its own? --------------
    #
    # THE ONE QUESTION THIS COMMAND CANNOT ANSWER FOR YOU. dk-cli 0.6.x wrote a manifest in
    # the same schema, so a 0.6 project already has a record of what the tool put there and
    # every file classifies correctly — refresh the untouched, report the edited. A 0.5.x
    # project has no manifest at all, and then an unmodified generated file and a carefully
    # hand-edited one are the same bytes-with-no-history.
    #
    # Both available answers are destructive in opposite directions: `--adopt` records a
    # baseline and refreshes nothing, so a "migration" leaves every command body at 0.5
    # forever; `--force` takes dkify's version, and takes it over any edit nobody
    # upstreamed. Guessing either would be a decision made on the operator's behalf about
    # their own work, so it is refused and named instead.
    from dkify.scaffold import manifest as mf

    manifest_state = mf.load(project_root).state
    if manifest_state == "future":
        console.print(
            f"\n[red].dk/manifest.json was written by a newer dkify than this one "
            f"({__version__}).[/red]\n"
            "[dim]Refusing to interpret it — downgrading the file would discard whatever "
            "that version recorded. Upgrade dkify instead.[/dim]"
        )
        raise typer.Exit(1)
    if manifest_state == "invalid":
        console.print(mf.refusal(mf.load(project_root)), style="red", markup=False, soft_wrap=True)
        raise typer.Exit(1)

    needs_choice = manifest_state in ("absent", "corrupt") and not (adopt or force)

    templates_dir = _find_templates_dir()
    agents = config.get("ai") or ["claude"]
    if isinstance(agents, str):
        agents = [agents]
    packs = config.get("packs") or []

    console.print(
        f"\n[bold]Migrating[/bold] {config.get('name', project_root.name)} "
        f"[dim]— {source} {version} → dkify {__version__}[/dim]"
    )
    console.print(f"  agents:  {', '.join(agents)}")
    if packs:
        console.print(f"  packs:   {', '.join(packs)}")
    if manifest_state != "ok":
        console.print(
            f"  manifest: [yellow]{manifest_state}[/yellow] "
            "[dim]— nothing here records what dkify wrote[/dim]"
        )

    # ---- 1. the profile -----------------------------------------------------
    gained, dropped = _profile_delta(templates_dir, config, target_profile, project_root)
    console.print(f"\n[bold]Profile[/bold] → [cyan]{target_profile}[/cyan]")
    if gained:
        console.print(f"  [green]+[/green] {', '.join(gained)}")
    if dropped:
        # Named individually because this is the one irreversible-feeling part of the run,
        # and because `refresh.reconcile_dropped` only removes a dropped command if it is
        # UNMODIFIED — an edited one is reported as an orphan and left where it is.
        console.print(f"  [yellow]−[/yellow] {', '.join(dropped)}")
        console.print(
            "    [dim]removed only if unmodified; an edited command is left in place "
            "and reported[/dim]"
        )
    if not gained and not dropped:
        console.print("  [dim]same command set — the key is written so it stops being implied[/dim]")

    # ---- 2. the tags --------------------------------------------------------
    #
    # ORDER IS LOAD-BEARING, TWICE OVER.
    #
    # The shipped catalogue lands FIRST, before the markdown table is read. It carries real
    # runnable greps for the tags dkify ships, and reading the table first would produce a
    # `tags.yaml` made entirely of `manual` placeholders — throwing away every runnable
    # check, in exchange for activation flags a second pass recovers anyway.
    #
    # And the whole tag step happens BEFORE the file plan runs, which is not obvious,
    # because the generated context block renders the ACTIVE TAG TABLE. Reconciling
    # afterwards leaves every agent's `CLAUDE.md` naming the wrong constraints until
    # somebody happens to run `dkify upgrade` again — and it is a merge-class file, so the
    # discrepancy does not even register as drift. The agent reading a stale list of the
    # rules it is meant to be following is the worst possible thing to leave behind.
    tags_md = project_root / ".dk" / "memory" / "tags.md"
    tags_yaml = project_root / ".dk" / "tags.yaml"
    will_reconcile_tags = tags_md.exists()

    if will_reconcile_tags:
        from dkify.tags.migrate import migrate as migrate_tags

        preview, manual, notes = migrate_tags(project_root, dry_run=True, adopt_active=True)
        console.print(f"\n[bold]Tags[/bold] → {tags_yaml.relative_to(project_root)}")
        active = [t.id for t in preview.tags if t.active]
        console.print(
            f"  {len(preview.tags)} tag(s) from the markdown table"
            + (f", active: {', '.join(active)}" if active else ", none active")
        )
        if manual:
            # An UPPER BOUND under `--check`, and worth saying so. The count is taken
            # against `tags.yaml` as it stands, and on a dk-cli project that file does not
            # exist yet — so every row looks like a placeholder. After the run, any tag
            # dkify also ships keeps the runnable check from the shipped catalogue, and only
            # the project's own tags stay `manual`.
            bound = "up to " if check_only else ""
            console.print(
                f"  [yellow]{bound}{manual}[/yellow] with no runnable check — those land as "
                "`manual`, which reports SKIP rather than PASS"
            )
            if check_only:
                console.print(
                    "    [dim]tags dkify also ships keep their shipped check; only this "
                    "project's own tags stay manual[/dim]"
                )
        if verbose:
            for note in notes:
                console.print(f"    [dim]{note}[/dim]")
    else:
        console.print("\n[bold]Tags[/bold]  [dim]no .dk/memory/tags.md — nothing to reconcile[/dim]")

    if check_only:
        console.print("\n[bold]Files[/bold]")
        # `run_upgrade(check_only=True)` exits non-zero when there is drift, which is
        # correct for a CI gate and wrong as the last statement of a report. Caught, so the
        # sections below still print, and re-raised at the end with the same code.
        drift = False
        try:
            run_upgrade(
                check_only=True,
                verbose=verbose,
                refresh_packs=refresh_packs,
                fix_hint="dkify migrate --from dk-cli",
            )
        except typer.Exit as exc:
            drift = exc.exit_code != 0

        console.print(
            "\n[dim]--check: nothing written. The file plan above was computed against the "
            f"CURRENT profile ({'full' if 'profile' not in config else config['profile']}); "
            f"the profile and tag changes above are what `--check` cannot show you a diff "
            "for.[/dim]"
        )
        if drift:
            console.print("\n[yellow]Migration pending.[/yellow] Run `dkify migrate --from dk-cli`.")
            raise typer.Exit(1)
        console.print("\n[green]Nothing to migrate.[/green]")
        return

    if needs_choice:
        console.print(
            "\n[yellow]This project has no usable .dk/manifest.json.[/yellow]\n"
            "Without one, dkify cannot tell a generated file it wrote from one you edited, "
            "and both ways of resolving that lose something. Pick the one you mean:\n"
        )
        console.print(
            "  [cyan]dkify migrate --from dk-cli --adopt[/cyan]\n"
            "      Keep every file exactly as it is and record a baseline. Nothing is\n"
            "      refreshed — the command bodies stay at their current version — but the\n"
            "      next template change is reported instead of silently ignored.\n"
        )
        console.print(
            "  [cyan]dkify migrate --from dk-cli --force[/cyan]\n"
            "      Take dkify's v1.0 version of each generated file. Anything it replaces is\n"
            "      copied to .dk/.upgrade-backup/ first, and `git diff` shows the rest.\n"
        )
        console.print(
            "[dim]Nothing has been written. `--adopt` is the reversible one; `--force` is\n"
            "the one that actually migrates the file contents.[/dim]"
        )
        raise typer.Exit(2)

    if tool:
        try:
            _migrate_tool_ownership()
        except RuntimeError as exc:
            output.error(exc, console=console)
            raise typer.Exit(1)

    # Written BEFORE the plan is built, because the plan is a function of the profile.
    config["profile"] = target_profile
    config.setdefault("profile_overrides", {})
    # The comment-preserving writer (#255), not `yaml.dump`, which dropped every comment.
    write_config(project_root, config)

    manual = 0
    if will_reconcile_tags:
        from dkify.scaffold.context import ContextBlockError, splice
        from dkify.tags.migrate import migrate as migrate_tags
        from dkify.tags.migrate import render_markdown

        # Seeded here rather than left to the plan, so the reconciliation below has the
        # shipped checks to keep. `tags.yaml` is a seeded artifact: the plan will find it
        # present, leave it exactly as it is, and record it — which is the same outcome,
        # one pass earlier.
        seed = templates_dir / "scaffold" / "tags.yaml"
        if not tags_yaml.exists() and seed.is_file():
            tags_yaml.parent.mkdir(parents=True, exist_ok=True)
            tags_yaml.write_text(seed.read_text())

        tagfile, manual, notes = migrate_tags(project_root, adopt_active=True)
        for note in notes:
            console.print(f"  [dim]{note}[/dim]")

        # The human view, regenerated from what will actually run. A 0.6.x `tags.md` has no
        # markers, so `splice` APPENDS rather than replacing — every existing byte is kept,
        # which is the right rule and does leave the old prose table above the new one.
        # Said out loud rather than quietly cleaned up.
        try:
            existing = tags_md.read_text()
            had_markers = "dk:generated:begin" in existing
            tags_md.write_text(splice(existing, render_markdown(tagfile)))
            if not had_markers:
                console.print(
                    "  [yellow]note[/yellow] .dk/memory/tags.md keeps its original prose "
                    "table above the generated block — nothing was deleted. Remove it once "
                    "you are happy with what was generated."
                )
        except ContextBlockError as exc:
            console.print(f"  [yellow]tags.md not rewritten:[/yellow] {exc}")

    # ---- 3. the files -------------------------------------------------------
    console.print("\n[bold]Files[/bold]")
    run_upgrade(verbose=verbose, refresh_packs=refresh_packs, adopt=adopt, force=force)

    # ---- 4. what you still owe ---------------------------------------------
    todo: list[str] = []
    if adopt:
        # `--adopt` writes the manifest and nothing else (#287), so the migration is NOT done:
        # "Migrated." here used to sit above pending adds, the credential rules `.gitignore`
        # still lacks, and the config blocks never merged.
        console.print("\n[bold yellow]Adopted — the migration is pending.[/bold yellow]")
        todo.append(
            "adopted: file contents were NOT changed, only recorded in .dk/manifest.json"
        )
        todo.append(
            "pending, until you run `dkify upgrade`: missing scaffold files, the `.gitignore` "
            "credential rules, `.gitattributes`, and the `.dk/config.yaml` block merges — "
            "`dkify upgrade --check` lists them"
        )
    else:
        console.print("\n[bold green]Migrated.[/bold green]")
    if force:
        todo.append(
            "forced: previous contents of anything replaced are in .dk/.upgrade-backup/"
        )
    if manual:
        todo.append(
            f"{manual} tag(s) have no runnable check — `dkify tag check --lint` counts the debt"
        )
    todo.append("`dkify doctor` for anything this could not decide for you")
    todo.append("commit `.dk/manifest.json` — it is how the next upgrade tells its work from yours")
    for item in todo:
        console.print(f"  [dim]·[/dim] {item}")
