"""`dkify clean`: Docker resources dkify's tasks left behind, machine-wide (DKOSPLAT-103). [NOLOG]

Every task already removes what is labelled with its own run (`task_cleanup`). What is
left is from tasks that never got that far (dkify killed, the daemon down, a removal that
failed) and from labels a project used before it labelled with `dk.*`. See
`dkify.pipeline.task_cleanup` for the rules.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.markup import escape

from dkify.output import console


def _project_root() -> Path | None:
    """The dkify project this directory is in (the nearest `.dk/config.yaml` above it)."""
    from dkify.pin import project_config

    path = project_config(Path.cwd())
    return path.parent.parent if path is not None else None


def clean_command(
    dry_run: bool = typer.Option(False, "--dry-run", help="List what would be removed; remove nothing."),
):
    """Remove what finished dkify tasks left: unrecorded task worktrees and branches, dk.run-labelled Docker resources, then the project's clean.command."""
    # The rules are `task_cleanup._decide`: a `shared` label or a live run keeps a resource;
    # without dk.run only a `clean.worktree_labels` rule can remove one; an unlabelled
    # resource is never touched. `clean.command` is the project's own reaper.
    from dkify.pipeline import task_cleanup as tc

    root = _project_root()
    rules = tc.clean_settings(root)
    failed = _git_pass(tc, root, dry_run) if root is not None else False
    failed = _docker_pass(tc, rules.worktree_labels, dry_run) or failed
    if root is not None and (rules.command or rules.dry_run_command):
        failed = _project_pass(tc, root, rules, dry_run) or failed
    if failed:
        raise typer.Exit(1)


def _git_pass(tc, root: Path, dry_run: bool) -> bool:
    """This project's task worktrees and task branches that no run accounts for
    (`task_cleanup.task_orphans`). True if a removal failed."""
    orphans = tc.task_orphans(root)
    for orphan in orphans:
        what = orphan.what.replace(str(root) + "/", "")
        saved = (f"; its {len(orphan.dirty)} uncommitted file(s) "
                 f"{'would be' if dry_run else 'are'} saved at {orphan.saved_ref}"
                 if orphan.remove and orphan.dirty else "")
        verb = ("would remove" if dry_run else "removing") if orphan.remove else "keeping"
        console.print(f"  {verb} {what}: {orphan.reason}{saved}", markup=False, highlight=False,
                      soft_wrap=True)
    if dry_run or not orphans:
        return False
    errors = tc.remove_orphans(root, orphans)
    for orphan, why in errors:
        console.print(f"[red]ERROR[/red] {escape(orphan.what)}: {escape(why)}", soft_wrap=True)
    return bool(errors)


def _project_pass(tc, root: Path, rules, dry_run: bool) -> bool:
    """The project's own reaper (`clean.command`), for what Docker labels cannot carry:
    dk-os's worktree databases live inside one shared container. True if it failed."""
    import os

    command = rules.dry_run_command if dry_run else rules.command
    if command is None:
        if dry_run and rules.command:
            console.print(f"  would run `{rules.command}` (clean.command); set "
                          "clean.dry_run_command to preview it", markup=False, soft_wrap=True)
        return False
    console.print(f"  running `{command}` (clean.{'dry_run_command' if dry_run else 'command'})",
                  markup=False, soft_wrap=True)
    event = tc.run_teardown(tc.Teardown(command, tc.CLEAN_COMMAND_TIMEOUT_S), root, os.environ)
    if event["output"].strip():
        console.print(event["output"].rstrip(), markup=False, highlight=False, soft_wrap=True)
    if event.get("exit_code") == 0:
        return False
    why = f"timed out {event['timed_out']}" if event.get("timed_out") else f"exited {event.get('exit_code')}"
    console.print(f"[red]ERROR[/red] {escape(command)} {why}", soft_wrap=True)
    return True


def _docker_pass(tc, labels: tuple[str, ...], dry_run: bool) -> bool:
    """Containers and volumes carrying dkify's labels (or the project's). True if it failed."""
    docker = tc.Docker.find()
    if docker is None:
        console.print("No `docker` on PATH: no Docker resources to clean.")
        return False
    try:
        leftovers = tc.survey(docker, labels)
    except tc.DockerUnavailable as exc:
        console.print(f"The Docker daemon is not reachable ({exc}): no Docker resources to clean.",
                      markup=False, soft_wrap=True)
        return False
    except tc.DockerError as exc:
        console.print(f"[red]ERROR[/red] could not list Docker resources: {escape(str(exc))}", soft_wrap=True)
        return True

    verb = "would remove" if dry_run else "removing"
    for item in leftovers:
        what = f"{item.kind} {item.name or item.id[:12]}"
        console.print(f"  {verb if item.remove else 'keeping'} {what}: {item.reason}",
                      markup=False, highlight=False, soft_wrap=True)
    doomed = [item for item in leftovers if item.remove]
    counts = {kind: sum(1 for item in doomed if item.kind == kind) for kind in ("container", "volume")}
    summary = f"{counts['container']} container(s), {counts['volume']} volume(s)"
    if not leftovers:
        console.print("No Docker resource carries a dkify label.")
        return False
    if dry_run:
        console.print(f"Would remove {summary}; run `dkify clean` to remove them.")
        return False
    errors = tc.clean(docker, doomed)
    for error in errors:
        console.print(f"[red]ERROR[/red] {escape(error)}", soft_wrap=True)
    if not errors:
        console.print(f"Removed {summary}.")
    return bool(errors)
