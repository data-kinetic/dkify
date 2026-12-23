"""#705: `dkify feature rename <old> <new>` moves a feature directory and its references."""

from __future__ import annotations

import json

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import features

OLD = "003-old-name"


@pytest.fixture
def feat(project):
    d = project / ".dk" / "specs" / OLD
    d.mkdir(parents=True)
    (d / "spec.md").write_text(f"# S\n\n**Feature**: {OLD}\n\nsee .dk/specs/{OLD}/plan.md\n")
    (d / "stage-status.md").write_text(f"**Feature dir**: `.dk/specs/{OLD}`\n")
    (d / "plan.md").write_text(f"# Plan\n\n**Feature**: `{OLD}`   **Branch**: `{OLD}`\n")  # dkify's own template form
    (d / "tasks.md").write_text(f"# Tasks: {OLD}\n\n- [ ] T001 One\n")
    features.set_active(project, OLD)
    return project


def test_renumber_moves_dir_rewrites_headers_and_pointer(feat):
    info = features.rename(feat, "003", "007-new-name")
    new = feat / ".dk" / "specs" / "007-new-name"
    assert info["feature"] == "007-new-name" and not (feat / ".dk" / "specs" / OLD).exists()
    assert "**Feature**: 007-new-name" in (new / "spec.md").read_text()
    assert ".dk/specs/007-new-name/plan.md" in (new / "spec.md").read_text()
    assert "**Feature dir**: `.dk/specs/007-new-name`" in (new / "stage-status.md").read_text()
    assert (feat / features.ACTIVE).read_text().splitlines()[0] == "007-new-name"
    assert "tasks.jsonl" in info["note"]
    assert "**Feature**: `007-new-name`   **Branch**: `003-old-name`" in (new / "plan.md").read_text()  # the branch is still 003-old-name
    assert (new / "tasks.md").read_text().splitlines()[0] == "# Tasks: 007-new-name"


def test_a_bare_slug_keeps_the_number_and_git_tracks_the_move(feat):
    git(feat, "add", "-A")
    git(feat, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    assert features.rename(feat, OLD, "better")["feature"] == "003-better"
    assert "R" in git(feat, "status", "--porcelain").split()[0] or "A" in git(feat, "status", "--porcelain")


def test_refuses_an_existing_target(feat):
    (feat / ".dk" / "specs" / "004-taken").mkdir()
    with pytest.raises(features.FeatureError, match="already exists"):
        features.rename(feat, OLD, "004-taken")
    assert (feat / ".dk" / "specs" / OLD).is_dir()


def test_refuses_while_a_task_is_open(feat):
    cur = feat / ".dk" / "runs" / "current"
    cur.mkdir(parents=True)
    (cur / "T001.json").write_text(json.dumps({"task": "T001", "feature": OLD}))
    with pytest.raises(features.FeatureError, match="T001 is open"):
        features.rename(feat, OLD, "better")


def test_refuses_while_a_swarm_run_is_prepared(feat):
    run = feat / ".dk" / "runs" / "r1"
    run.mkdir(parents=True)
    (run / "swarm.json").write_text(json.dumps({"run": "r1", "feature": OLD, "status": "prepared"}))
    with pytest.raises(features.FeatureError, match="swarm run r1"):
        features.rename(feat, OLD, "better")
