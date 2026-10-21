"""`dkify sync --check` fails closed on a kept (hand-edited) dkify-owned file (#731), and doctor does not advise a sync that refuses it."""

from __future__ import annotations

import argparse
import json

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


@pytest.mark.parametrize("record", [None, [], {"files": None}, {"files": []},
                                    {"files": {SKILL: None}}, {"blocks": None}, {"blocks": []}])
@pytest.mark.parametrize("check", [False, True])
def test_malformed_ownership_record_fails_clearly_without_changing_files(edited, capsys, record, check):
    """#799: a JSON null record/section is a precondition error, never a crash or an ownership reset."""
    state = edited / scaffold.SYNC_RECORD
    state.write_text(json.dumps(record))
    before = {p.relative_to(edited): p.read_bytes() for p in edited.rglob("*")
              if p.is_file() and ".git" not in p.relative_to(edited).parts}
    assert scaffold.sync(edited, check=check) == 2
    output = capsys.readouterr().out
    assert scaffold.SYNC_RECORD in output and "ownership record" in output
    assert "AttributeError" not in output
    assert all((edited / rel).read_bytes() == body for rel, body in before.items())


def test_explicit_preview_collects_record_and_refusals_without_hydration(edited, monkeypatch):
    from dkify import gitsrc, upgrade
    monkeypatch.setattr(gitsrc, 'hydrate', lambda *a: pytest.fail('pure check fetched a cache'))
    tx, report = upgrade._Capture(edited), {}
    assert scaffold.sync(edited, check=True, tx=tx, quiet=True, listed=False, hydrate=False, preview=report) == 1
    assert SKILL in report['refused']
    assert 'sha256' in report['record']['files'][SKILL]
    assert SKILL not in {action['path'] for action in tx.actions()}


def test_preview_requires_explicit_pure_capture_transaction(edited):
    from dkify import config
    with pytest.raises(config.ConfigError, match="validating capture transaction"):
        scaffold.sync(edited, check=True, preview={})
