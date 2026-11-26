"""scripts/bump_version.py: the version lives only in pyproject.toml, bumps only move forward, and
the changelog lists what landed on main since the last v* tag."""

from __future__ import annotations

import datetime
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "bump_version.py"
spec = importlib.util.spec_from_file_location("bump_version", SCRIPT)
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)

PYPROJECT = '''[project]
name = "dkify"
version = "3.5.0"
dependencies = ["PyYAML>=6.0"]

[tool.other]
version = "9.9.9"
'''


@pytest.mark.parametrize("part, expected", [("patch", "3.5.1"), ("minor", "3.6.0"), ("major", "4.0.0"),
                                            ("3.6.0", "3.6.0"), ("3.10.0", "3.10.0")])
def test_next_version(part, expected):
    assert bump.next_version("3.5.0", part) == expected


@pytest.mark.parametrize("part", ["3.5.0", "3.4.9", "3.6", "v3.6.0", "3.6.0rc1", "bigger"])
def test_a_bump_that_is_not_forward_or_not_x_y_z_is_refused(part):
    with pytest.raises(ValueError):
        bump.next_version("3.5.0", part)


def test_only_the_project_version_is_read_and_rewritten():
    assert bump.read_version(PYPROJECT) == "3.5.0"
    out = bump.write_version(PYPROJECT, "3.6.0")
    assert bump.read_version(out) == "3.6.0"
    assert 'version = "9.9.9"' in out and out.replace("3.6.0", "3.5.0", 1) == PYPROJECT


def test_the_package_reports_the_pyproject_version():
    """`dkify --version` reads __version__; v3.6.0 was tagged with it still saying 3.5.0."""
    import dkify

    version = bump.read_version((SCRIPT.parents[1] / "pyproject.toml").read_text())
    assert bump.VERSION.match(version) and dkify.__version__ == version


def test_the_dunder_is_rewritten_alone():
    init = '"""doc"""\n\n__version__ = "3.5.0"  # comment\nOTHER = "3.5.0"\n'
    assert bump.write_dunder(init, "3.6.0") == init.replace('"3.5.0"  #', '"3.6.0"  #')


def _git(repo: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def test_changelog_lists_first_parent_subjects_since_the_last_tag(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    for subject in ("before the tag", "chore(release): v1.0.0"):
        _git(tmp_path, "commit", "-q", "--allow-empty", "-m", subject)
    _git(tmp_path, "tag", "-a", "v1.0.0", "-m", "1.0.0")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "fix: one (#1)")
    _git(tmp_path, "switch", "-q", "-c", "side")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "a side-branch commit")
    _git(tmp_path, "switch", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "side", "-m", "Merge main into side")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat: two (#2)")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "chore(release): version tooling (#3)")
    assert bump.landed_since_last_tag(tmp_path) == ["chore(release): version tooling (#3)", "feat: two (#2)",
                                                    "fix: one (#1)"]


def test_a_merge_titled_with_its_pr_is_listed_and_unreleased_notes_open_the_release(tmp_path):
    """3.9.0: #743–#746 and #788 landed as merge commits titled `Merge #N: <title>`; every one was skipped as
    boilerplate ("No changes recorded"), and the curated `## Unreleased` notes stayed above the new section."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "chore(release): v1.0.0")
    _git(tmp_path, "tag", "-a", "v1.0.0", "-m", "1.0.0")
    _git(tmp_path, "switch", "-q", "-c", "stage")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "work inside the stage")
    _git(tmp_path, "switch", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "stage", "-m", "Merge #7: stage 1/2 — the purge")
    _git(tmp_path, "merge", "-q", "--no-ff", "stage", "-m", "Merge branch 'x' into main", "--allow-unrelated-histories")
    assert bump.landed_since_last_tag(tmp_path) == ["stage 1/2 — the purge (#7)"]
    old = "# Changelog\n\nOne section per version tag.\n\n## Unreleased\n\n**The big one.**\n\n- notes\n\n## 1.0.0 (2026-10-01)\n\n- a\n"
    out = bump.prepend_changelog(old, bump.changelog_section("1.1.0", ["stage 1/2 — the purge (#7)"], datetime.date(2026, 10, 20)))
    assert "## Unreleased" not in out and out.count("**The big one.**") == 1
    assert out.index("## 1.1.0 (2026-10-20)\n\n**The big one.**\n\n- notes\n\n- stage 1/2") < out.index("## 1.0.0")


def test_changelog_sections_are_newest_first_under_one_header():
    day = datetime.date(2026, 10, 5)
    first = bump.prepend_changelog("", bump.changelog_section("3.6.0", ["a (#1)"], day))
    second = bump.prepend_changelog(first, bump.changelog_section("3.6.1", ["b (#2)"], day))
    assert second.count("# Changelog") == 1 and second.count("One section per version tag") == 1
    assert second.index("## 3.6.1") < second.index("## 3.6.0")
    assert "- b (#2)" in second and "- a (#1)" in second


def test_a_pull_request_merge_is_titled_by_the_commit_it_brought_in(tmp_path):
    """This repo merges as `Merge pull request #N from owner/branch`; the PR's own commit is the entry."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "chore(release): v1.0.0")
    _git(tmp_path, "tag", "-a", "v1.0.0", "-m", "1.0.0")
    _git(tmp_path, "switch", "-q", "-c", "fix/x")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "fix(runner): drain a refused body (#42)")
    _git(tmp_path, "switch", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "fix/x", "-m", "Merge pull request #42 from org/fix/x")
    assert bump.landed_since_last_tag(tmp_path) == ["fix(runner): drain a refused body (#42)"]


def test_no_reachable_tag_means_the_curated_notes_are_the_release(tmp_path):
    """The monorepo has no v* tags; the whole history is never a release section."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "ancient history")
    assert bump.landed_since_last_tag(tmp_path) == []


def test_curated_notes_alone_do_not_gain_a_placeholder():
    day = datetime.date(2026, 11, 25)
    old = ("# Changelog\n\nOne section per version tag.\n\n## Unreleased\n\n**The release.**\n\n- one\n\n"
           "## 3.24.1 (2026-11-16)\n\n- old\n")
    out = bump.prepend_changelog(old, bump.changelog_section("3.25.0", [], day))
    assert "## Unreleased" not in out
    assert "- No changes recorded." not in out
    assert out.index("## 3.25.0 (2026-11-25)") < out.index("**The release.**") < out.index("- one") < out.index("## 3.24.1")
