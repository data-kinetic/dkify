"""dkify upgrade — non-destructive retrofit for existing .dk/ projects.

Unlike `dkify init --force` (which overwrites), `dkify upgrade` only adds
missing files and merges missing config keys. User-accumulated content in
`.dk/memory/lessons.md`, `.dk/memory/decisions.md`, `CLAUDE.md`, etc. is
always preserved.

What it does:

1. Installs any missing command files for the project's profile, for each configured agent.
2. Installs any missing files from SCAFFOLD_TO_MEMORY / SCAFFOLD_TO_TEMPLATES.
3. Installs any missing helper scripts in `.dk/scripts/bash/`.
4. Merges default `mesh:` and `telemetry:` blocks into `.dk/config.yaml` if absent (only missing keys are written — an existing block's values are the project's).
5. Re-runs `scaffold_extras()` in a merge-friendly way (settings.json entries
   are deep-merged rather than overwritten; `plan-before-edit.sh` and the
   lessons-learned skill are only written if missing).
6. Bumps `.dk/config.yaml:version` to the current `__version__`.
"""

from pathlib import Path

import typer

from dkify.scaffold.upgrade_steps import (
    _merge_settings_json, _record_extra, _preview_extras,
    _ensure_mesh_block, _ensure_distributor_block, _ensure_telemetry_block,
    _ensure_execution_block, _ensure_store_block, _ensure_plane_block,
    _migrate_legacy_goose_max_turns, _gates_nag_applies, _old_dkd_stays,
    _seed_update_pointer, _adopt_summary, DEFAULT_MESH_BLOCK,
)


def run_upgrade(
    *,
    verbose: bool = False,
    distributor: str = "",
    plane: str = "",
    plane_agent: str | None = None,
    plane_model: str | None = None,
    check_only: bool = False,
    force: bool = False,
    adopt: bool = False,
    show_diff: bool = False,
    refresh_packs: bool = False,
    no_rehome: bool = False,
    fix_hint: str = "dkify upgrade",
):
    """Upgrade the current .dk/ project to the latest scaffold, without losing local work.

    SPLIT FROM ITS TYPER WRAPPER so `dkify migrate` can reuse it. A Typer command's
    defaults are `OptionInfo` objects, not values — calling one as a function hands the
    body a `typer.models.OptionInfo` where it expects a bool, so the only way to reuse it
    was to shell out to the CLI or to reimplement four hundred lines of plan-and-apply.
    """
    from dkify.scaffold.upgrade_steps import UPGRADE_STEPS, UpgradeCtx

    ctx = UpgradeCtx.from_flags(
        Path.cwd(), verbose=verbose, distributor=distributor, plane=plane,
        plane_agent=plane_agent, plane_model=plane_model, check_only=check_only,
        force=force, adopt=adopt, show_diff=show_diff, refresh_packs=refresh_packs,
        no_rehome=no_rehome, fix_hint=fix_hint,
    )
    for step in UPGRADE_STEPS:
        step.run(ctx)
        if ctx.stopped:
            return


def upgrade_command(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show every file added/skipped"),
    distributor: str = typer.Option(
        "",
        "--distributor",
        help="Install the distributor runtime + configs (off | on). Default: leave existing distributor block as-is.",
    ),
    plane: str = typer.Option(
        "",
        "--plane",
        help="Install the Plane orchestrator: vendor the dkplane client into .dk/plane/ and flip plane.enabled (off | on). Default: leave existing plane block as-is.",
    ),
    plane_agent: str = typer.Option(
        None, "--plane-agent", help="Explicit Plane delivery agent (required when enabling Plane)."
    ),
    plane_model: str = typer.Option(
        None, "--plane-model", help="Optional model alias for the Plane delivery agent."
    ),
    check_only: bool = typer.Option(
        False,
        "--check",
        "--dry-run",
        help="Report what would change and write nothing. Exits non-zero if anything is pending.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Overwrite conflicting files. The previous contents are copied to .dk/.upgrade-backup/ first.",
    ),
    adopt: bool = typer.Option(
        False,
        "--adopt",
        help="Seed .dk/manifest.json for a project that predates it. Writes the manifest and nothing else: files already on disk are recorded, and pending adds and updates are listed and left for the next `dkify upgrade`. Run this once, commit .dk/manifest.json, then upgrade normally.",
    ),
    show_diff: bool = typer.Option(
        False, "--diff", help="Show a unified diff for each conflicting file."
    ),
    refresh_packs: bool = typer.Option(
        False, "--packs", help="Also refresh installed packs\' processes, templates and runtime."
    ),
    no_rehome: bool = typer.Option(
        False,
        "--no-rehome",
        help="Skip repairing absolute paths that point at a different checkout.",
    ),
):
    """Upgrade the current .dk/ project to the latest scaffold, without losing local work."""
    run_upgrade(
        verbose=verbose,
        distributor=distributor,
        plane=plane,
        plane_agent=plane_agent,
        plane_model=plane_model,
        check_only=check_only,
        force=force,
        adopt=adopt,
        show_diff=show_diff,
        refresh_packs=refresh_packs,
        no_rehome=no_rehome,
    )
