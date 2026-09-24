"""Working-tree checkpoint + restore for failed runs."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from dkd import project_env


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    # git runs the project's hooks here; they must not inherit the engine's paths (#294).
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, capture_output=True, text=True, check=False, env=project_env()
    )


def head_sha(repo_root: Path) -> str:
    proc = _run(["git", "rev-parse", "HEAD"], cwd=repo_root)
    if proc.returncode != 0:
        raise RuntimeError("not a git repo or HEAD missing")
    return proc.stdout.strip()


def working_tree_clean(repo_root: Path) -> bool:
    proc = _run(["git", "status", "--porcelain"], cwd=repo_root)
    return proc.returncode == 0 and not proc.stdout.strip()


@contextmanager
def checkpoint(repo_root: Path, *, label: str) -> Iterator[str]:
    """Compatibility checkpoint using the shared ownership-aware recovery. [NOLOG]"""
    from dkify.pipeline import gitops
    from dkify.pipeline.implement import PIPELINE_PATHS
    sha = head_sha(repo_root)
    untracked = gitops.untracked_files(repo_root)
    tracked = gitops.dirty_tracked_snapshot(repo_root)
    try:
        yield sha
    except Exception:
        gitops.rollback_scoped(repo_root, sha, keep=PIPELINE_PATHS,
            preexisting_untracked=untracked, preexisting_tracked=set(tracked))
        raise


def rollback_to(sha: str, repo_root: Path) -> None:
    """Refuse recovery without pre-dispatch ownership; use checkpoint/lifecycle."""
    raise RuntimeError("Unscoped rollback is unsupported; use the verified task lifecycle")
