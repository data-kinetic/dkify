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


def test_every_feature_in_this_repository_resolves_by_its_number():
    """Two branches each took 002 (002-plane-plugin-home, then 002-context-mode-36, now 004): `--feature 002`
    matched both and resolved neither. Each number in dkify's own .dk/specs/ names exactly one feature."""
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    names = features.all_features(repo)
    numbers = [name.split("-", 1)[0] for name in names]
    assert len(numbers) == len(set(numbers)), sorted(numbers)
    for name, number in zip(names, numbers, strict=True):
        assert features.resolve(repo, number).name == name
    assert features.resolve(repo, "002").name == "002-plane-plugin-home"
    assert features.resolve(repo, "004").name == "004-context-mode-36"
