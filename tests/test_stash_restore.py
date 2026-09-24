"""#355: swarm's pre-flight stash must come back exactly, or loudly not at all.

`restore_stash` found the right entry, then ran a bare `git stash pop` (which pops
stash@{0}, whatever that is on a stack shared across worktrees and sessions) with the
exit status ignored, so a conflicting pop was reported as "working tree restored".
"""

import subprocess
from pathlib import Path

import pytest

from dkify.pipeline import gitops


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@e")
    _git(tmp_path, "config", "user.name", "T")
    (tmp_path / "a.txt").write_text("base\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def test_it_restores_its_own_stash_even_when_another_was_pushed_after(repo):
    (repo / "a.txt").write_text("mine\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R1")
    (repo / "b.txt").write_text("someone else's\n")
    _git(repo, "stash", "push", "-u", "-m", "another session")

    gitops.restore_stash(repo, ours)

    assert (repo / "a.txt").read_text() == "mine\n"
    assert not (repo / "b.txt").exists()
    listing = _git(repo, "stash", "list")
    assert "another session" in listing and "pre-flight R1" not in listing


def test_a_conflicting_restore_raises_keeps_the_stash_and_says_how(repo):
    (repo / "a.txt").write_text("mine\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R2")
    (repo / "a.txt").write_text("written mid-swarm\n")  # conflicts with the stash

    with pytest.raises(gitops.GitError) as exc:
        gitops.restore_stash(repo, ours)

    message = str(exc.value)
    assert ours.ref[:12] in message and "git stash" in message
    assert "pre-flight R2" in _git(repo, "stash", "list")
    assert (repo / "a.txt").read_text() == "written mid-swarm\n"
