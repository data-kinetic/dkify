"""T063 — git worktree lifecycle: create, merge, conflict path preserves rejected."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dkd.git.worktree import (
    create_worktree,
    merge_back,
    preserve_rejected,
    remove_worktree,
)


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def test_create_and_remove_worktree(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-001")
    assert wt.path.is_dir()
    assert wt.parent_branch == "main"
    assert (wt.path / "README.md").exists()
    remove_worktree(repo, wt, force=True)
    assert not wt.path.exists()


def test_merge_back_fast_forward(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-002")
    # Add a commit inside the worktree.
    (wt.path / "new.txt").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)
    new_sha = merge_back(repo, wt)
    assert new_sha
    # The parent branch should now contain new.txt.
    assert (repo / "new.txt").exists()
    remove_worktree(repo, wt, force=True)


def test_preserve_rejected_moves_path(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-003")
    target = preserve_rejected(repo, wt, "rid-003")
    assert target.exists()
    assert target.name == "rejected"
    assert "rid-003" in str(target)


def test_merge_back_conflict_raises(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    # Branch the worktree first, then move main forward independently so the
    # worktree branch can no longer fast-forward into main.
    wt = create_worktree(repo, run_id="rid-004")
    (wt.path / "shared.txt").write_text("worktree\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)

    (repo / "shared.txt").write_text("parent\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "parent commit"], cwd=repo, check=True)

    with pytest.raises(RuntimeError):
        merge_back(repo, wt)  # ff-only fails because branches have diverged

    remove_worktree(repo, wt, force=True)
