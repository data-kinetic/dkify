"""dkify#704, through the binary: both of its Done-when bullets."""

from __future__ import annotations

import pytest
from conftest import git

RED_ONE = pytest.mark.xfail(strict=True, reason="#704: red until T006")
RED_TWO = pytest.mark.xfail(strict=True, reason="#704: red until T007")


def _push_spec(clone, branch, spec):
    git(clone, "switch", "-qc", branch, "main")
    (clone / ".dk" / "specs" / spec).mkdir(parents=True)
    (clone / ".dk" / "specs" / spec / "spec.md").write_text("x\n")
    git(clone, "add", "-A")
    git(clone, "commit", "-qm", spec)
    git(clone, "push", "-q", "origin", branch)


def _clones(dk, tmp_path):
    """A bare origin with an initialised main, a clone `a` that has fetched it, and a clone `b` to push from."""
    remote = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(remote), str(seed))
    dk.ok("init", "--agents", "claude", cwd=seed)
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "init")
    git(seed, "branch", "-M", "main")
    git(seed, "push", "-q", "origin", "main")
    a, b = tmp_path / "a", tmp_path / "b"
    git(tmp_path, "clone", "-q", str(remote), str(a))
    git(tmp_path, "clone", "-q", str(remote), str(b))
    return a, b


def _new(dk, clone):
    res = dk("--json", "feature", "new", "--no-branch", "mine", cwd=clone)
    assert res.returncode == 0, res.stdout + res.stderr
    warnings = [e for e in res.events() if e["event"] == "warning"]
    return res.result()["feature"], warnings


@RED_ONE
def test_done_when_one_topic_x_holding_007_picks_008(dk, tmp_path):
    a, b = _clones(dk, tmp_path)
    _push_spec(b, "topic/x", "007-x")
    git(a, "fetch", "-q", "origin")
    assert _new(dk, a)[0] == "008-mine"


@RED_TWO
def test_done_when_two_an_unfetched_head_is_named(dk, tmp_path):
    a, b = _clones(dk, tmp_path)
    _push_spec(b, "topic/y", "009-y")
    feature, warnings = _new(dk, a)
    assert feature.endswith("-mine")
    assert len(warnings) == 1 and warnings[0]["branches"] == ["topic/y"]
    assert "fetch to check it" in warnings[0]["message"]
    git(a, "fetch", "-q", "origin")
    (a / ".dk" / "specs" / feature).rename(a / "gone") if False else None
    assert _new(dk, a)[1] == []
