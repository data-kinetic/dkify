#!/usr/bin/env python3
"""Remove the Docker resources dkify tasks leave behind (DKOSPLAT-103). A STOPGAP outside core.

Core keeps the small half: `[gates] teardown`, the DK_RUN_ID / DK_TASK_ID / DK_WORKTREE exports, and the
live-run lock (`<dk home>/tasks/<run_id>.lock`). This script is the rest, kept out of `src/dkify` to respect
the 12,000-line core budget (owner ruling, 2026-10-06) until it has a proper home (a connector). It is
stdlib only and imports nothing from dkify, so it runs from a dkify checkout under any Python 3.11+:

    python3 <dkify checkout>/scripts/dk_clean.py reap-run [RUN_ID]   # in a project's [gates] teardown
    python3 <dkify checkout>/scripts/dk_clean.py clean [--dry-run]   # machine-wide, from inside a project

reap-run    containers labelled dk.run=<RUN_ID> (default $DK_RUN_ID) are removed with their anonymous
            volumes (`docker rm -fv`), then volumes with the label. One that also carries a label valued
            `shared` is kept. Without a docker binary or a daemon it does nothing; a failed removal is an
            ERROR on stderr naming `clean`, and exit 1. Wire it in after the project's own teardown:
                [gates]
                teardown = "bash scripts/test-db.sh --teardown; python3 ~/Code/dkify/scripts/dk_clean.py reap-run"

clean       every container and volume on the machine labelled dk.run, dk.task or dk.worktree, or with a
            key the project declares in `[clean] worktree_labels`. Rules, in order (`decide`):
              1. any label valued `shared` keeps it, always (dk-os's one shared test database);
              2. a live dk.run keeps it: its lock is held, by dkify 3.6 or 3.0 (the same file);
              3. with dk.run: a worktree label naming an ABSOLUTE path that is gone, or else a finished run,
                 removes it;
              4. without dk.run only a `[clean] worktree_labels` key whose absolute path is gone removes it.
            Anything else is kept and says why; a resource with none of these labels is never listed. Then
            the project's own reaper runs: `[clean] command`, or `[clean] dry_run_command` with --dry-run.
            Exit 1 if a removal or the reaper failed.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tomllib
from pathlib import Path

LABELS = ("dk.run", "dk.task", "dk.worktree")
NO_DAEMON = re.compile(r"(?i)cannot connect to the docker daemon|is the docker daemon running|error during connect")


class DockerError(Exception):
    pass


def dk_home() -> Path:
    return Path(os.environ.get("DKIFY_HOME") or Path.home() / ".dk")


def is_live(run_id: str) -> bool:
    """Whether a dkify process holds the run's lock now. The kernel decides; a dead holder never counts."""
    try:
        with (dk_home() / "tasks" / f"{run_id}.lock").open() as fh:
            fcntl.flock(fh, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except BlockingIOError:
        return True
    return False


def docker(*args: str) -> str | None:
    """`docker <args>` stdout; None without a docker binary or a daemon; DockerError on any other failure."""
    binary = shutil.which("docker")
    if binary is None:
        return None
    try:
        out = subprocess.run([binary, *args], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DockerError(f"docker {args[0]}: {exc}") from None
    if out.returncode:
        message = (out.stderr or out.stdout).strip()
        if NO_DAEMON.search(message):
            return None
        raise DockerError(f"docker {' '.join(args[:2])} exited {out.returncode}: {message}")
    return out.stdout


def resources(labels: tuple[str, ...]) -> list[dict] | None:
    """Containers and volumes carrying any of `labels`, as {kind, id, name, labels}; None without a daemon."""
    found = []
    for kind, ls, inspect in (("container", ("ps", "-aq", "--no-trunc"), ("inspect",)),
                              ("volume", ("volume", "ls", "-q"), ("volume", "inspect"))):
        ids: list[str] = []
        for label in labels:
            if (out := docker(*ls, "--filter", f"label={label}")) is None:
                return None
            ids += [i for i in out.split() if i not in ids]
        for row in json.loads(docker(*inspect, *ids) or "[]") if ids else []:
            found.append({"kind": kind, "id": row.get("Id") or row.get("Name"),
                          "name": (row.get("Name") or "").lstrip("/"),
                          "labels": (row.get("Config") or row).get("Labels") or {}})
    return found


def remove(items: list[dict]) -> None:
    for kind, argv in (("container", ("rm", "-fv")), ("volume", ("volume", "rm", "-f"))):  # containers first
        if ids := [item["id"] for item in items if item["kind"] == kind]:
            docker(*argv, *ids)


def shared(labels: dict) -> str | None:
    return next((f"{key}=shared" for key, value in sorted(labels.items()) if value == "shared"), None)


def decide(labels: dict, keys: list[str]) -> tuple[bool, str]:
    """(remove?, why), by the rules in the module docstring."""
    if mark := shared(labels):
        return False, f"{mark}: a shared resource is never removed"
    run = labels.get("dk.run")
    if run and is_live(run):
        return False, f"run {run} is live"
    named = [(key, labels[key]) for key in (["dk.worktree", *keys] if run else keys) if labels.get(key)]
    for key, value in named:
        if os.path.isabs(value) and not Path(value).exists():
            return True, f"worktree gone ({key}={value})"
    if run:
        return True, f"run {run} finished"
    if named:
        key, value = named[0]
        return False, (f"worktree exists ({key}={value})" if os.path.isabs(value)
                       else f"{key}={value} is not a worktree path")
    return False, "no dk.run label, and no project rule ([clean] worktree_labels) removes it"


def find_project(start: Path) -> Path | None:
    for candidate in (start.resolve(), *start.resolve().parents):
        if (candidate / ".dk" / "config.toml").is_file():
            return candidate
    return None


def clean_config(project: Path | None) -> dict:
    """`[clean]` from ~/.dk/config.toml < .dk/config.toml < .dk/config.local.toml (dkify's layers)."""
    merged: dict = {}
    files = [dk_home() / "config.toml"]
    if project is not None:
        files += [project / ".dk" / "config.toml", project / ".dk" / "config.local.toml"]
    for path in files:
        try:
            with path.open("rb") as fh:
                merged.update(tomllib.load(fh).get("clean") or {})
        except (FileNotFoundError, tomllib.TOMLDecodeError):
            continue
    return merged


def reap_run(run_id: str) -> int:
    try:
        mine = resources((f"dk.run={run_id}",))
        if mine is None:
            return 0  # no docker, or no daemon: nothing of this run can be running in Docker
        kept = [f"{item['name'] or item['id'][:12]} ({shared(item['labels'])})" for item in mine if shared(item["labels"])]
        doomed = [item for item in mine if not shared(item["labels"])]
        remove(doomed)
    except (DockerError, ValueError) as exc:
        print(f"ERROR: could not remove the Docker resources labelled dk.run={run_id}: {exc}. "
              f"Run `{Path(sys.argv[0]).name} clean` to remove them", file=sys.stderr)
        return 1
    print(f"removed {len(doomed)} Docker resource(s) labelled dk.run={run_id}"
          + (f"; kept {', '.join(kept)}" if kept else ""))
    return 0


def run_command(command: str, project: Path) -> int:
    proc = subprocess.Popen(command, shell=True, cwd=project, start_new_session=True)
    try:
        return proc.wait(timeout=600)
    except BaseException as exc:  # a timeout or a Ctrl-C: the reaper's whole group goes
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        if isinstance(exc, subprocess.TimeoutExpired):
            return 124
        raise


def clean(dry_run: bool) -> int:
    project = find_project(Path.cwd())
    section = clean_config(project)
    keys = [key for key in section.get("worktree_labels") or [] if isinstance(key, str)]
    failed = False
    try:
        found = resources((*LABELS, *keys))
        for item in found or []:
            item["remove"], reason = decide(item["labels"], keys)
            verb = ("would remove" if dry_run else "removing") if item["remove"] else "keeping"
            print(f"  {verb} {item['kind']} {item['name'] or item['id'][:12]}: {reason}")
        if found is None:
            print("no docker daemon answers: no Docker resources to clean")
        elif not dry_run:
            remove([item for item in found if item["remove"]])
        n = sum(1 for item in found or [] if item["remove"])
        print(f"{'would remove' if dry_run else 'removed'} {n} Docker resource(s)")
    except (DockerError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        failed = True
    command = section.get("dry_run_command") if dry_run else section.get("command")
    if project is not None and command:
        print(f"  running `{command}` ([clean] {'dry_run_command' if dry_run else 'command'})", flush=True)
        if code := run_command(command, project):
            print(f"ERROR: `{command}` exited {code}", file=sys.stderr)
            failed = True
    elif project is not None and dry_run and section.get("command"):
        print(f"  would run `{section['command']}` ([clean] command); set dry_run_command to preview it")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dk_clean.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("reap-run", help="remove what is labelled dk.run=RUN_ID (default $DK_RUN_ID)")
    p.add_argument("run_id", nargs="?", default=os.environ.get("DK_RUN_ID"))
    p = sub.add_parser("clean", help="remove what finished dkify tasks left, machine-wide")
    p.add_argument("--dry-run", action="store_true", help="list what would be removed; remove nothing")
    args = parser.parse_args(argv)
    if args.action == "reap-run":
        if not args.run_id:
            parser.error("reap-run needs a RUN_ID, or DK_RUN_ID in the environment (a teardown has it)")
        return reap_run(args.run_id)
    return clean(args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
