"""#452: a machine-local file committed before its `.gitignore` rule existed.

`.goose/slash-commands.yaml` holds absolute recipe paths, so every machine writes its own.
`init` ignores it, but a project scaffolded before that rule has it committed, and an
ignore rule has no effect on a tracked file: rehome rewrites it per machine, the tree goes
dirty, and committing it hands the next checkout DK001. `upgrade` untracks it (index only)
and `doctor` names it as DK049.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.doctor import collect

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")

runner = CliRunner()
REL = ".goose/slash-commands.yaml"


def _git(root, *args):
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=root, capture_output=True, text=True, check=False,
    )


def _project(tmp_path, monkeypatch, *, pre_rule: bool):
    """A goose project with everything committed. `pre_rule` rebuilds the shape of one
    scaffolded before the ignore rule: the rule absent and the file in the index."""
    monkeypatch.chdir(tmp_path)
    _git(tmp_path, "init", "-q")
    result = runner.invoke(app, ["init", "demo", "--ai", "goose", "--no-git",
                                 "--no-interactive", "--distributor", "off"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / REL).is_file()
    if pre_rule:
        gi = tmp_path / ".gitignore"
        gi.write_text("".join(line for line in gi.read_text().splitlines(keepends=True)
                              if line.strip() != REL))
    _git(tmp_path, "add", "-A")
    assert _git(tmp_path, "commit", "-q", "-m", "scaffold").returncode == 0
    assert _git(tmp_path, "status", "--porcelain").stdout == ""
    return tmp_path


def _tracked(root) -> bool:
    return _git(root, "ls-files", "--error-unmatch", REL).returncode == 0


def _dk049(root):
    return [f for f in collect(root) if f.code == "DK049"]


def test_upgrade_untracks_a_committed_slash_commands_file_and_keeps_it_on_disk(
        tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, pre_rule=True)
    assert _tracked(root)
    before = (root / REL).read_bytes()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert f"untracked {REL}" in result.output

    assert not _tracked(root)
    assert (root / REL).read_bytes() == before, "the working-tree copy must never be touched"
    assert _git(root, "check-ignore", "-q", REL).returncode == 0, "and it is now ignored"

    # Converged: once the upgrade is committed, another machine rewriting the file (what
    # rehome does) no longer dirties the tree.
    _git(root, "add", "-A")
    assert _git(root, "commit", "-q", "-m", "upgrade").returncode == 0
    assert _git(root, "status", "--porcelain").stdout == ""
    (root / REL).write_text("- command: dk-plan\n  recipe_path: /elsewhere/x.yaml\n")
    assert _git(root, "status", "--porcelain").stdout == ""


def test_upgrade_check_reports_would_untrack_and_changes_nothing(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, pre_rule=True)

    result = runner.invoke(app, ["upgrade", "--check"])
    assert f"would untrack {REL}" in result.output
    assert result.exit_code == 1, "a pending untrack is drift"
    assert _tracked(root)
    assert _git(root, "status", "--porcelain").stdout == ""


def test_doctor_reports_the_tracked_file_before_upgrade_and_not_after(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, pre_rule=True)

    found = _dk049(root)
    assert len(found) == 1
    assert REL in found[0].title
    assert f"git rm --cached {REL}" in found[0].remedy

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert _dk049(root) == []


def test_a_project_that_never_tracked_it_is_left_alone(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, pre_rule=False)
    assert not _tracked(root)
    assert _dk049(root) == []

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0 and "untrack" not in check.output, check.output

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "untrack" not in result.output
    assert not _tracked(root)
    assert (root / REL).is_file()
    # Nothing staged on its behalf: no deletion, no addition.
    assert REL not in _git(root, "status", "--porcelain").stdout
