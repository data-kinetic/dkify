"""dkify#704 (US3): a spec another worktree of this clone holds uncommitted is a taken number."""

from __future__ import annotations

import shutil

import pytest
from _entries import env, git, project  # noqa: F401
from dkify import features
from test_feature_numbers import with_origin


@pytest.mark.xfail(strict=True, reason="#704: red until T009")
def test_an_uncommitted_spec_in_another_worktree_is_counted(project, tmp_path):
    with_origin(project, tmp_path)
    sibling = tmp_path / "sibling"
    git(project, "worktree", "add", "-q", "-b", "fix/w", str(sibling), "main")
    (sibling / ".dk" / "specs" / "020-w" / "memory").mkdir(parents=True)
    assert features.create(project, "mine", branch=False)["feature"] == "021-mine"


def test_a_worktree_whose_directory_is_gone_is_ignored(project, tmp_path):
    with_origin(project, tmp_path)
    sibling = tmp_path / "sibling"
    git(project, "worktree", "add", "-q", "-b", "fix/w", str(sibling), "main")
    shutil.rmtree(sibling)
    assert features.create(project, "mine", branch=False)["feature"] == "001-mine"
