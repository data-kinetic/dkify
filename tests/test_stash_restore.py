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


def test_an_apply_that_wrote_conflicts_says_not_to_apply_again(repo):
    """#356 review. A content conflict is applied with markers in the tree; telling the
    user to `git stash apply` the same sha again would stack a second apply on it."""
    (repo / "a.txt").write_text("mine\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R3")
    (repo / "a.txt").write_text("committed mid-swarm\n")
    _git(repo, "commit", "-qam", "mid-swarm")  # clean tree, conflicting history

    with pytest.raises(gitops.GitError) as exc:
        gitops.restore_stash(repo, ours)

    message = str(exc.value)
    assert "WITH CONFLICTS" in message and "a.txt" in message
    assert "do NOT run `git stash apply` again" in message
    assert "pre-flight R3" in _git(repo, "stash", "list")


def test_an_untracked_collision_is_refused_before_anything_is_written(repo):
    """#356 review. git applies tracked changes before untracked ones, so a stashed
    untracked file that now exists made the apply fail half-way: tracked edits written,
    untracked ones not restored. It is refused up front, with nothing applied."""
    (repo / "a.txt").write_text("mine\n")
    (repo / "new.txt").write_text("my new file\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R4")
    (repo / "new.txt").write_text("someone else's new file\n")  # collides, untracked

    with pytest.raises(gitops.GitError) as exc:
        gitops.restore_stash(repo, ours)

    assert "new.txt" in str(exc.value) and "nothing was applied" in str(exc.value)
    assert (repo / "a.txt").read_text() == "base\n"            # tracked edit NOT written
    assert (repo / "new.txt").read_text() == "someone else's new file\n"
    assert "pre-flight R4" in _git(repo, "stash", "list")


def test_a_conflicted_restore_says_to_verify_before_dropping(repo):
    (repo / "a.txt").write_text("mine\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R5")
    (repo / "a.txt").write_text("committed mid-swarm\n")
    _git(repo, "commit", "-qam", "mid-swarm")
    with pytest.raises(gitops.GitError) as exc:
        gitops.restore_stash(repo, ours)
    assert "git stash show --include-untracked --name-only" in str(exc.value)


def test_an_untracked_collision_with_a_non_ascii_name_is_refused(repo):
    """#356 review: without -z, git C-quotes the name and the collision went unseen."""
    (repo / "a.txt").write_text("mine\n")
    (repo / "résumé.txt").write_text("my new file\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R6")
    (repo / "résumé.txt").write_text("someone else's\n")
    with pytest.raises(gitops.GitError) as exc:
        gitops.restore_stash(repo, ours)
    assert "résumé.txt" in str(exc.value)
    assert (repo / "a.txt").read_text() == "base\n"


def test_a_configured_log_date_never_makes_the_drop_hit_another_entry(repo):
    """#356 review: `%gd` honours `log.date`, turning `stash@{0}` into a timestamp
    selector such as `stash@{2 minutes ago}`; the drop must target our entry by position."""
    _git(repo, "config", "log.date", "relative")
    (repo / "a.txt").write_text("mine\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R7")
    (repo / "b.txt").write_text("someone else's\n")
    _git(repo, "stash", "push", "-u", "-m", "another session")

    gitops.restore_stash(repo, ours)

    listing = _git(repo, "stash", "list")
    assert "another session" in listing and "pre-flight R7" not in listing
    assert (repo / "a.txt").read_text() == "mine\n"


def test_signature_or_date_log_config_never_misdirects_the_drop(repo):
    """#356 review: pretty-printer settings reshape `git stash list`; the stack is read
    with rev-parse instead, so the drop always names our own entry."""
    _git(repo, "config", "log.showSignature", "true")
    _git(repo, "config", "log.date", "iso")
    (repo / "a.txt").write_text("mine\n")
    ours = gitops.stash_working_tree(repo, "dkify swarm pre-flight R8")
    for i in range(2):
        (repo / f"o{i}.txt").write_text("other\n")
        _git(repo, "stash", "push", "-u", "-m", f"other session {i}")

    gitops.restore_stash(repo, ours)

    listing = _git(repo, "stash", "list")
    assert "other session 0" in listing and "other session 1" in listing
    assert "pre-flight R8" not in listing
