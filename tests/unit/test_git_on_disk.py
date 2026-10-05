"""The plan-gate hook reads the branch and default branch from .git instead of running git (#510:
five git calls put the branch rule over the 80 ms hook budget). Each case holds the disk read to
what git itself answers."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from dkify import paths, tags

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, check=True).stdout


def asked(root: Path) -> tuple[str | None, str | None]:
    """What the git-only paths answer, with the disk reads switched off."""
    os.environ["GIT_DIR"] = str(Path(git(root, "rev-parse", "--absolute-git-dir").strip()))
    try:
        return paths.current_branch(root), tags.default_branch(root)
    finally:
        del os.environ["GIT_DIR"]


def read(root: Path) -> tuple[str | None, str | None]:
    assert paths.git_file(root, "HEAD"), "expected the disk path"
    return paths.current_branch(root), tags.default_branch(root)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.delenv("GIT_DIR", raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "a").write_text("a\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "one")
    return root


def test_a_branch_off_main(repo):
    git(repo, "switch", "-qc", "fix/foo")
    assert read(repo) == asked(repo) == ("fix/foo", "main")


def test_detached_head(repo):
    git(repo, "switch", "-q", "--detach")
    assert read(repo) == asked(repo) == (None, "main")


def test_packed_refs(repo):
    git(repo, "switch", "-qc", "fix/foo")
    git(repo, "pack-refs", "--all")
    assert not (repo / ".git" / "refs" / "heads" / "main").exists()
    assert read(repo) == asked(repo) == ("fix/foo", "main")


def test_master_only_and_origin_head(repo, tmp_path):
    git(repo, "branch", "-m", "master")
    assert read(repo) == asked(repo) == ("master", "master")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(repo), str(clone))
    assert read(clone) == asked(clone) == ("master", "origin/master")


def test_linked_worktree(repo, tmp_path):
    wt = tmp_path / "wt"
    git(repo, "worktree", "add", "-q", "-b", "fix/wt", str(wt))
    assert read(wt) == asked(wt) == ("fix/wt", "main")


def test_unborn_branch(tmp_path, monkeypatch):
    monkeypatch.delenv("GIT_DIR", raising=False)
    git(tmp_path, "init", "-q", "-b", "trunk")
    assert read(tmp_path) == asked(tmp_path) == ("trunk", None)


def test_a_subdirectory_asks_git(repo):
    (repo / "sub").mkdir()
    assert paths.git_file(repo / "sub", "HEAD") is None
    assert paths.current_branch(repo / "sub") == "main"
