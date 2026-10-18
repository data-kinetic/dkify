"""dkify#523: `feature new` numbered from this clone's .dk/specs/ only, so two clones both took 006
(dk-web-v3). It now also counts the numbers on branches, the remote's live branches and its specs."""

from __future__ import annotations

import pytest
from _entries import env, git, project  # noqa: F401
from dkify import features, paths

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


# --- #704: the specs on every branch the clone holds, not only branch names and origin's default branch ---


def with_origin(project, tmp_path):
    """`project` pushed to a bare origin as main, plus a second clone `other` of it. Returns (remote, other)."""
    remote, other = tmp_path / "remote.git", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(project, "add", "-A")
    git(project, *ID, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(remote))
    git(project, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), str(other))
    return remote, other


def push_spec(other, branch, spec, *, base="main"):
    """On `other`: branch `branch` off `base` holding `.dk/specs/<spec>/spec.md`, pushed to origin."""
    git(other, *(("switch", "-q", branch) if branch == base else ("switch", "-qc", branch, base)))
    (other / ".dk" / "specs" / spec).mkdir(parents=True, exist_ok=True)
    (other / ".dk" / "specs" / spec / "spec.md").write_text("x\n")
    git(other, "add", "-A")
    git(other, *ID, "commit", "-qm", spec)
    git(other, "push", "-q", "origin", branch)


def next_number(project) -> str:
    return features.create(project, "mine", branch=False)["feature"]


@pytest.mark.xfail(strict=True, reason="#704: red until T006")
def test_a_spec_on_a_remote_tracking_branch_without_a_number_is_counted(project, tmp_path):
    _, other = with_origin(project, tmp_path)
    push_spec(other, "topic/x", "007-x")
    git(project, "fetch", "-q", "origin")
    assert next_number(project) == "008-mine"


@pytest.mark.xfail(strict=True, reason="#704: red until T006")
def test_a_spec_on_a_local_branch_is_counted(project, tmp_path):
    with_origin(project, tmp_path)
    git(project, "switch", "-qc", "local/z")
    (project / ".dk" / "specs" / "011-z").mkdir(parents=True)
    (project / ".dk" / "specs" / "011-z" / "spec.md").write_text("x\n")
    git(project, "add", "-A")
    git(project, *ID, "commit", "-qm", "z")
    git(project, "switch", "-q", "main")
    assert not (project / ".dk" / "specs" / "011-z").exists()
    assert next_number(project) == "012-mine"


def test_a_tip_without_specs_changes_nothing(project, tmp_path, capsys):
    _, other = with_origin(project, tmp_path)
    git(other, "switch", "-qc", "topic/q")
    git(other, *ID, "commit", "-q", "--allow-empty", "-m", "q")
    git(other, "push", "-q", "origin", "topic/q")
    git(project, "fetch", "-q", "origin")
    assert next_number(project) == "001-mine"
    out = capsys.readouterr()
    assert "warning" not in (out.out + out.err).lower()


@pytest.mark.xfail(strict=True, reason="#704: red until T006")
def test_a_spec_number_of_four_digits_counts(project, tmp_path):
    _, other = with_origin(project, tmp_path)
    push_spec(other, "main", "1000-x", base="main")
    git(project, "fetch", "-q", "origin")
    git(project, "remote", "set-head", "origin", "main")
    assert next_number(project) == "1001-mine"


@pytest.mark.xfail(strict=True, reason="#704: red until T006")
def test_a_held_live_tip_outside_every_branch_is_read(project, tmp_path, capsys):
    _, other = with_origin(project, tmp_path)
    push_spec(other, "topic/y", "009-y")
    git(project, "fetch", "-q", "origin", "refs/heads/topic/y:refs/dk-test/y")
    git(project, "update-ref", "-d", "refs/remotes/origin/topic/y")
    assert next_number(project) == "010-mine"
    out = capsys.readouterr()
    assert "has not fetched" not in out.out + out.err


@pytest.mark.xfail(strict=True, reason="#704: red until T006")
def test_thirty_branches_cost_a_fixed_number_of_git_calls(project, tmp_path, monkeypatch):
    _, other = with_origin(project, tmp_path)
    for i in range(30):
        push_spec(other, f"topic/t{i}", f"{31 + i:03d}-t{i}")
    git(project, "fetch", "-q", "origin")
    calls, real = [], paths.git

    def counted(*args, **kw):
        calls.append(args[1:])
        return real(*args, **kw)

    monkeypatch.setattr(paths, "git", counted)
    numbers = features.taken_numbers(project)
    assert max(numbers, default=0) == 60
    assert len(calls) <= 7, calls


@pytest.mark.xfail(strict=True, reason="#704: red until T006")
def test_unreadable_objects_are_warned(project, tmp_path, monkeypatch, capsys):
    _, other = with_origin(project, tmp_path)
    git(other, "switch", "-qc", "012-named")
    git(other, *ID, "commit", "-q", "--allow-empty", "-m", "n")
    git(other, "push", "-q", "origin", "012-named")
    git(project, "fetch", "-q", "origin")
    real = paths.git
    monkeypatch.setattr(paths, "git", lambda root, *a, **kw: None if a[:1] == ("cat-file",) else real(root, *a, **kw))
    assert next_number(project) == "013-mine"
    out = capsys.readouterr()
    assert "checked against branch names only" in out.out + out.err
