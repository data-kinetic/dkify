"""`DK_TEMPLATES_DIR` must win over the repo tree.

This looks like a triviality and is not. The override used to be checked SECOND, behind the
development path — and the development path only exists inside this checkout, which is the
only place tests run. So the knob was dead exactly where it would be used, and no test could
ask the question `dkify upgrade` exists to answer: *when a template changes, does the change
reach an existing project?*

Every "the template moved" test in this suite depends on the ordering asserted here.
"""

import shutil
import subprocess
import pytest
from pathlib import Path

from typer.testing import CliRunner

import dkify as dk_cli_init
from dkify.cli import app
from dkify.scaffold.init import _find_templates_dir

runner = CliRunner()

REPO_TEMPLATES = Path(__file__).parent.parent / "templates"


def _mutable_templates(tmp_path: Path) -> Path:
    """A writable copy of templates/, so a test can change one and prove it propagates."""
    dst = tmp_path / "templates-copy"
    shutil.copytree(REPO_TEMPLATES, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return dst


def test_the_override_wins_over_the_repo_tree(tmp_path, monkeypatch):
    copy = _mutable_templates(tmp_path)
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(copy))
    assert _find_templates_dir() == copy


#: True when dkify is imported from this checkout (an editable install or a bare `src` on the
#: path) rather than from a built wheel. The two assertions below are about the DEVELOPMENT
#: resolution step, which only exists in that case: from a wheel, `Path(__file__)` sits in
#: site-packages and step 2 finds no `templates/` beside it, so resolution correctly falls
#: through to the packaged copy. Asserting the repo tree unconditionally made both tests fail on
#: a non-editable install — which is what `install.sh` actually does, so CI now runs both modes.
_EDITABLE = (Path(dk_cli_init.__file__).parent.parent.parent / "templates").is_dir()

_needs_checkout = pytest.mark.skipif(
    not _EDITABLE,
    reason="installed from a wheel, so there is no repo tree for the dev-path step to find",
)


@_needs_checkout
def test_without_the_override_the_repo_tree_is_used(monkeypatch):
    monkeypatch.delenv("DK_TEMPLATES_DIR", raising=False)
    assert _find_templates_dir() == REPO_TEMPLATES


def test_an_override_pointing_nowhere_is_ignored(tmp_path, monkeypatch):
    """A typo'd path must not take the tool out — fall through to the next resolution step.

    The property is that resolution CONTINUES, not which step catches it: from a checkout that
    is the repo tree, from a wheel the packaged copy. Both are valid; asserting one made this
    fail on the install mode `install.sh` produces.
    """
    monkeypatch.delenv("DK_TEMPLATES_DIR", raising=False)
    without_override = _find_templates_dir()

    monkeypatch.setenv("DK_TEMPLATES_DIR", str(tmp_path / "does-not-exist"))
    assert _find_templates_dir() == without_override
    assert _find_templates_dir().is_dir(), "resolution must still yield a real templates dir"


def test_a_changed_command_template_reaches_a_new_project(tmp_path, monkeypatch):
    """The capability the ordering unlocks, end to end.

    This is the shape every refresh test will take: mutate a template, run the CLI against the
    mutated tree, assert the bytes arrived.
    """
    copy = _mutable_templates(tmp_path)
    marker = "MARKER-a-template-that-moved"
    plan = copy / "commands" / "dk.plan.md"
    plan.write_text(plan.read_text() + f"\n\n{marker}\n")

    project = tmp_path / "proj"
    project.mkdir()
    subprocess.run(["git", "init", str(project)], capture_output=True)
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(copy))
    monkeypatch.chdir(project)

    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git"])
    assert result.exit_code == 0, result.output

    skill = project / ".claude" / "skills" / "dk.plan" / "SKILL.md"
    assert marker in skill.read_text()
