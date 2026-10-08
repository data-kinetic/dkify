"""dkify#523: `feature new` numbered from this clone's .dk/specs/ only, so two clones both took 006
(dk-web-v3). It now also counts the numbers on branches, the remote's live branches and its specs."""

from __future__ import annotations

from _entries import env, git, project  # noqa: F401
from dkify import features

ID = ("-c", "user.name=t", "-c", "user.email=t@t")


def test_a_number_another_clone_pushed_is_skipped(project, tmp_path):
    remote, other = tmp_path / "remote.git", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(project, "add", "-A")
    git(project, *ID, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(remote))
    git(project, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), str(other))
    git(other, "switch", "-qc", "006-other-work")
    git(other, *ID, "commit", "-q", "--allow-empty", "-m", "x")
    git(other, "push", "-q", "origin", "006-other-work")
    assert features.create(project, "mine")["feature"] == "007-mine"  # never fetched; ls-remote saw it


def test_offline_falls_back_to_this_clone_and_says_so(project, capsys):
    git(project, "remote", "add", "origin", "/nonexistent/remote.git")
    assert features.create(project, "first", branch=False)["feature"] == "001-first"
    out = capsys.readouterr()
    assert "checked against this clone only" in out.out + out.err
