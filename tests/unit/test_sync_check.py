"""`dkify sync --check` fails closed on a kept (hand-edited) dkify-owned file (#731), and doctor does not advise a sync that refuses it."""

from __future__ import annotations

import argparse

import pytest

from _entries import env, project  # noqa: F401
from dkify import doctor, harness, scaffold

SKILL = ".agents/skills/dataset-onboard/SKILL.md"


@pytest.fixture
def edited(project):
    harness.cmd_new(argparse.Namespace(name="dataset", verb=["onboard"], cli=None), project)
    assert scaffold.sync(project) == 0
    assert scaffold.sync(project, check=True) == 0
    path = project / SKILL
    path.write_text(path.read_text() + "\nmy own line\n")
    return project


def test_check_exits_1_naming_the_hand_edited_skill(edited, capsys):
    """Old code: the file was kept, nothing 'would change', exit 0."""
    assert scaffold.sync(edited, check=True) == 1
    assert SKILL in capsys.readouterr().out
    assert "my own line" in (edited / SKILL).read_text()  # still kept, nothing written


def test_check_is_green_again_once_forced(edited):
    assert scaffold.sync(edited, force=True) == 0
    assert scaffold.sync(edited, check=True) == 0


def test_doctor_names_the_kept_file_instead_of_advising_sync(edited, capsys):
    doctor.run(edited)
    out = capsys.readouterr().out
    assert SKILL in out and "dkify sync --force" in out and "agent surfaces are out of date" not in out
