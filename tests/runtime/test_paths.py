"""[FALSF] The repo root is found by marker, not by counting directory levels.

Six modules resolved it as `parents[3]`. That was right while a pack sat at
`.dk-<slug>/runtime/tests/` and wrong the instant it moved to `.dk/packs/<slug>/runtime/tests/`.
Four tests went red on the first pack moved — the lucky half. The same expression in
`.dk/packs/cf/runtime/cf/fullaudit.py` computes where `.dk/shared` lives, and a wrong answer there is
an ImportError at CLI start, which no test would have reported.
"""
from __future__ import annotations

import pytest
from pathlib import Path

from dk_runtime.paths import RepoRootNotFound, repo_root


@pytest.fixture
def no_ancestor_markers(tmp_path, monkeypatch):
    """Negative discovery cases must not depend on a developer's /tmp/.git."""
    exists = Path.exists
    outside = {parent / marker for parent in tmp_path.parents for marker in (Path('.git'), Path('.dk/config.yaml'))}
    monkeypatch.setattr(Path, 'exists', lambda path: False if path in outside else exists(path))


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("name: proj\n")
    return tmp_path


@pytest.mark.parametrize("depth", [
    "",                                   # the root itself
    ".dk-cf/runtime/tests",               # the legacy sibling layout
    ".dk/packs/cap/runtime/tests",        # the nested layout — one level deeper
    ".dk/packs/cap/runtime/cap",
    ".dk/shared/tests",
    "outputs/books/2026-06",
])
def test_the_root_is_the_same_from_any_depth(project, depth):
    """The property `parents[N]` cannot have. Every one of these is a real directory in this
    repo, and the two pack paths differ by exactly the level that broke the move."""
    start = project / depth if depth else project
    start.mkdir(parents=True, exist_ok=True)

    assert repo_root(start / "some_module.py") == project


def test_a_git_dir_alone_is_enough(tmp_path):
    """A dkify project is normally a git repo; a checkout mid-`dkify init` may have `.git` and
    no config yet, and resolving to nothing there would be unhelpful."""
    (tmp_path / ".git").mkdir()
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)

    assert repo_root(deep) == tmp_path


def test_the_dk_directory_alone_is_not_enough(tmp_path, no_ancestor_markers):
    """`.dk/` without `config.yaml` is not a root — and it matters now that a pack lives UNDER
    `.dk/`, because a bare-directory check would stop one level too deep and hand back
    `.dk/packs/cap` as the repo."""
    (tmp_path / ".dk" / "packs" / "cap").mkdir(parents=True)

    with pytest.raises(RepoRootNotFound):
        repo_root(tmp_path / ".dk" / "packs" / "cap")


def test_nothing_above_raises_rather_than_guessing(tmp_path, no_ancestor_markers):
    """No CWD fallback, no guessed parent. A root that is quietly wrong sends every path
    derived from it somewhere plausible."""
    deep = tmp_path / "not" / "a" / "project"
    deep.mkdir(parents=True)

    with pytest.raises(RepoRootNotFound) as e:
        repo_root(deep)

    assert str(deep) in str(e.value)


def test_it_finds_a_repo_from_a_file_inside_it(tmp_path):
    """Integration, but against a fixture rather than this checkout.

    The version ported from the project asserted `(root / ".dk" / "shared" / ...)` exists —
    true of that repo, and of nothing the generator produces. A test that only passes in one
    working tree is a test that fails the first time someone else runs the suite.
    """
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("name: fixture\n")
    deep = tmp_path / "a" / "b" / "c"
    deep.mkdir(parents=True)

    assert repo_root(deep) == tmp_path
