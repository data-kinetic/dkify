"""Ephemeral git worktrees for [P]-task isolation (FR-026)."""

from __future__ import annotations

import shutil
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from dkd import project_env


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    # git runs the project's hooks here; they must not inherit the engine's paths (#294).
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, capture_output=True, text=True, check=False, env=project_env()
    )


#: Serializes every command that changes git's worktree admin (`.git/worktrees/`) or lists
#: it, across the threads of a `--parallel` wave. git builds a new worktree's admin dir in
#: steps, and a concurrent `worktree add`/`remove`/`prune` or a `checkout` that lands on a
#: half-built sibling dies with `fatal: failed to read .git/worktrees/<id>/commondir`.
#: Re-entrant, so a holder may call another helper that takes it. (Backport of #315.)
_ADMIN_LOCK = threading.RLock()


@dataclass(frozen=True)
class Worktree:
    path: Path
    branch: str
    parent_branch: str


def create_worktree(
    repo_root: Path, *, run_id: str, parent_branch: str | None = None
) -> Worktree:
    """Create a new worktree at .dk/telemetry/worktrees/<run_id>/ on a fresh branch."""
    base = repo_root / ".dk" / "telemetry" / "worktrees" / run_id
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        raise RuntimeError(f"worktree path already exists: {base}")
    parent = parent_branch or _current_branch(repo_root)
    branch = f"dkd/wt/{run_id}"
    with _ADMIN_LOCK:
        proc = _run(
            ["git", "worktree", "add", "-b", branch, str(base), parent],
            cwd=repo_root,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {proc.stderr.strip()}")
    return Worktree(path=base, branch=branch, parent_branch=parent)


def remove_worktree(repo_root: Path, wt: Worktree, *, force: bool = False) -> None:
    args = ["git", "worktree", "remove", str(wt.path)]
    if force:
        args.insert(3, "--force")
    with _ADMIN_LOCK:
        proc = _run(args, cwd=repo_root)
        if proc.returncode != 0 and force:
            # last-ditch: drop the directory and prune.
            if wt.path.exists():
                shutil.rmtree(wt.path, ignore_errors=True)
            _run(["git", "worktree", "prune"], cwd=repo_root)


def merge_back(
    repo_root: Path, wt: Worktree, *, allow_ff_only: bool = True
) -> str:
    """Fast-forward-merge wt.branch into wt.parent_branch. Returns parent SHA after merge."""
    with _ADMIN_LOCK:  # checkout lists the worktrees (see _ADMIN_LOCK)
        # Switch parent repo to the parent branch first.
        _run(["git", "checkout", wt.parent_branch], cwd=repo_root)
        args = ["git", "merge"]
        if allow_ff_only:
            args.append("--ff-only")
        args.append(wt.branch)
        proc = _run(args, cwd=repo_root)
        if proc.returncode != 0:
            raise RuntimeError(f"merge_back failed: {proc.stderr.strip()}")
        sha_proc = _run(["git", "rev-parse", "HEAD"], cwd=repo_root)
    return sha_proc.stdout.strip()


def preserve_rejected(repo_root: Path, wt: Worktree, run_id: str) -> Path:
    """Move the rejected worktree under .dk/telemetry/runs/<run_id>/rejected/."""
    target = repo_root / ".dk" / "telemetry" / "runs" / run_id / "rejected"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        shutil.rmtree(target)
    with _ADMIN_LOCK:
        shutil.move(str(wt.path), str(target))
        _run(["git", "worktree", "prune"], cwd=repo_root)
    return target


def _current_branch(repo_root: Path) -> str:
    proc = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
    if proc.returncode != 0:
        raise RuntimeError("could not determine current branch")
    return proc.stdout.strip()


@contextmanager
def with_worktree(repo_root: Path, *, run_id: str) -> Iterator[Worktree]:
    """Create a worktree, yield it, and remove on success. On exception, leave it
    in place so the caller can call preserve_rejected() for forensics."""
    wt = create_worktree(repo_root, run_id=run_id)
    yield wt
    remove_worktree(repo_root, wt, force=True)
