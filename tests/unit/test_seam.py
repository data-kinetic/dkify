"""DKOSPLAT-75 (3.5 port): the run seam (.dk/runs/*.jsonl) never drops or tears a line
silently. dkify-ops syncs only what core wrote, so a lost line here is a lost run there."""

from __future__ import annotations

import json
import os

import pytest

from dkify import emit


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / ".dk" / "runs").mkdir(parents=True)
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    monkeypatch.setattr(emit, "_warned", False, raising=False)
    emit.configure(json_mode=False, project=tmp_path)
    yield tmp_path
    emit.configure(json_mode=False, project=None)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_unwritable_event_log_warns_once_and_the_command_goes_on(project, capsys):
    log = project / ".dk" / "runs" / "events.jsonl"
    log.write_text("")
    log.chmod(0o444)
    try:
        emit.event("x.one", "first")
        emit.event("x.two", "second")
    finally:
        log.chmod(0o644)
    out, err = capsys.readouterr()
    assert out == "first\nsecond\n"  # the command's own output is unchanged
    assert err.count("could not append to") == 1 and "events.jsonl" in err, err
    assert log.read_text() == ""


def test_writable_event_log_is_silent(project, capsys):
    emit.event("x.ok", "fine")
    assert capsys.readouterr().err == ""
    assert json.loads((project / ".dk" / "runs" / "events.jsonl").read_text())["event"] == "x.ok"
