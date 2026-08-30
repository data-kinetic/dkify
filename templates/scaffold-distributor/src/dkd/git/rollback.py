"""Working-tree checkpoint + restore for failed runs."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603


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
    """Capture HEAD; on exception, hard-reset and clean untracked. Otherwise no-op.

    Yields the captured HEAD sha.
    """
    sha = head_sha(repo_root)
    try:
        yield sha
    except Exception:
        # Restore HEAD and discard untracked changes from the run.
        _run(["git", "reset", "--hard", sha], cwd=repo_root)
        _run(["git", "clean", "-fd"], cwd=repo_root)
        raise


def rollback_to(sha: str, repo_root: Path) -> None:
    """Hard-reset working tree + index to `sha` and discard untracked files."""
    _run(["git", "reset", "--hard", sha], cwd=repo_root)
    _run(["git", "clean", "-fd"], cwd=repo_root)
