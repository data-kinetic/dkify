"""Planning safety across ambiguous dependencies, changes during a claim and partial work."""

from __future__ import annotations

from pathlib import Path

import pytest
from dkify import factory, intent, intent_sweep
from test_factory import project, spec
from test_intent_sweep import git, intents


def require_dependency(root: Path, dependency: Path) -> None:
    brief = intents(root)["021"]
    brief.write_text(brief.read_text().replace("features: []", f'depends_on: ["{dependency.stem}"]\nfeatures: []'))
    assert intent.first_violation(intent.Document(brief)) is None
    git(root, "add", str(brief))
    git(root, "commit", "-qm", "declare dependency")


def test_duplicate_parent_cannot_unlock_a_blocked_intent(tmp_path: Path) -> None:
    root = project(tmp_path)
    files = intents(root)
    require_dependency(root, files["005"])
    duplicate = files["005"].with_name("005-zzz.md")
    duplicate.write_text(files["002"].read_text().replace('id: "002"', 'id: "005"'))
    assert intent.first_violation(intent.Document(duplicate)) is None
    git(root, "add", str(duplicate))
    git(root, "commit", "-qm", "second intent with the same ID")
    report = intent_sweep.sweep(root)
    assert [s.derived for s in report.states if s.id == "005"] == ["in-progress", "complete"]
    with pytest.raises(factory.Refused):
        factory.claim(root, "021")
    assert factory.status(root)["state"] == "idle"


def test_reopened_parent_prevents_completion_without_releasing_claim(tmp_path: Path) -> None:
    root = project(tmp_path)
    parent = intents(root)["002"]
    require_dependency(root, parent)
    held = factory.claim(root, "021")
    spec(root, staged=True)
    original = parent.read_text()
    parent.write_text(original.replace('status: "complete"', 'status: "ready"'))
    with pytest.raises(factory.Refused):
        factory.finish(root, held["claim"])
    assert factory.status(root)["state"] == "held"
    parent.write_text(original)
    assert factory.finish(root, held["claim"])["state"] == "done"


def test_abandoned_partial_plan_is_reserved_and_resumable(tmp_path: Path) -> None:
    root = project(tmp_path)
    sibling = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "--detach", str(sibling))
    (sibling / ".dk/config.toml").touch()
    held = factory.claim(root, "021")
    spec(root, staged=True)
    factory.finish(root, held["claim"], reason="waiting for review")
    with pytest.raises(factory.Refused):
        factory.claim(sibling, "021")
    other = factory.claim(sibling, "020")
    factory.finish(sibling, other["claim"], reason="pause before spec")
    visible = factory.status(sibling)["pending"]["021"]
    assert visible["worktree"] == str(root) and set(visible) == {"host", "worktree"}
    resumed = factory.claim(root, resume="021")
    assert resumed["command"] == "/dk-auto --resume 099-different-number"
    with pytest.raises(factory.Refused):
        factory.finish(root, held["claim"])
    assert factory.finish(root, resumed["claim"])["state"] == "done"

    assert not factory.status(root)["pending"]
