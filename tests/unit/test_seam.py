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


def test_attempt_line_is_one_append(tmp_path, monkeypatch):
    """A line bigger than the text layer's buffer must still reach tasks.jsonl in one write(2),
    or two parallel swarm workers can interleave inside it."""
    from dkify import runlog

    real, calls = os.write, []

    def counting(fd, data):
        calls.append(len(data))
        return real(fd, data)

    monkeypatch.setattr(os, "write", counting)
    big = [{"name": f"g{i}", "exit": 0, "passed": True, "log": "x" * 200} for i in range(300)]  # ~70 KB
    runlog.record_attempt(tmp_path, feature="001-x", task="T001", outcome="done", gates=big)
    text = (tmp_path / ".dk" / "runs" / "tasks.jsonl").read_text()
    assert len(calls) == 1 and calls[0] == len(text.encode()) > 65536, calls
    assert json.loads(text)["gates"] == big


def test_mirror_copies_a_torn_line_once_and_whole(tmp_path):
    """A lane log whose last line is still being written must not be counted: once it is
    complete, the next mirror copies it whole, exactly once."""
    from dkify import swarm

    lead, wt = tmp_path / "lead", tmp_path / "wt"
    (lead / ".dk" / "runs").mkdir(parents=True)
    lane = wt / ".dk" / "runs" / "tasks.jsonl"
    lane.parent.mkdir(parents=True)
    m = {"run": "r1"}
    whole = json.dumps({"task": "T001", "outcome": "done"})
    lane.write_text(json.dumps({"task": "T000"}) + "\n" + whole[:10])  # torn tail
    swarm.mirror(lead, m, "T001", wt)
    lane.write_text(json.dumps({"task": "T000"}) + "\n" + whole + "\n")  # the writer finished it
    swarm.mirror(lead, m, "T001", wt)
    swarm.mirror(lead, m, "T001", wt)  # idempotent
    rows = (lead / ".dk" / "runs" / "tasks.jsonl").read_text().splitlines()
    assert rows == [json.dumps({"task": "T000"}), whole], rows


def test_event_line_is_one_append(tmp_path, monkeypatch):
    """events.jsonl goes through the same one-write appender as tasks.jsonl (review of #508)."""
    from dkify import emit

    (tmp_path / ".dk").mkdir()
    real, calls = os.write, []
    monkeypatch.setattr(os, "write", lambda fd, data: calls.append(len(data)) or real(fd, data))
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    emit.configure(json_mode=False, project=tmp_path)
    try:
        emit._append_event({"event": "big", "blob": "x" * 70000})
    finally:
        emit.configure(json_mode=False, project=None)
    text = (tmp_path / ".dk" / "runs" / "events.jsonl").read_text()
    assert len(calls) == 1 and calls[0] == len(text.encode()) > 65536


def test_a_short_write_is_loud_never_a_silent_torn_line(tmp_path, monkeypatch):
    """Review of #508: os.write may write fewer bytes than asked (a full disk); that must raise."""
    from dkify import emit, runlog

    real = os.write
    monkeypatch.setattr(os, "write", lambda fd, data: real(fd, data[:10]))
    with pytest.raises(OSError, match="short write"):
        runlog.record_attempt(tmp_path, feature="001-x", task="T001", outcome="done")
    (tmp_path / ".dk").mkdir(exist_ok=True)
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    monkeypatch.setattr(emit, "_warned", False)
    emit.configure(json_mode=False, project=tmp_path)
    try:
        emit._append_event({"event": "x"})  # the event path turns it into its one warning, never a crash
    finally:
        emit.configure(json_mode=False, project=None)
