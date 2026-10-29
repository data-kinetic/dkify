"""The session start starts the once-a-day check, detached (#916).

`dkify hook brief` is the hook an agent fires first, so it must cost the session nothing and must not wait. The
installed entry point here is a stub that records its argv, so the proof is the argv and the log, never the
network: the harness fails a test whose dkify opens a socket.
"""

from __future__ import annotations

import json
import time
from pathlib import Path


def session_start(repo: Path) -> str:
    return json.dumps({"cwd": str(repo), "session_id": "s", "hook_event_name": "SessionStart"})


def stub_shim(dk, report: Path) -> None:
    """The installed entry point: record the argv, then end. Nothing here reaches the network."""
    shim = dk.home / "bin" / "dkify"
    shim.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" > {str(report)!r}\n')
    shim.chmod(0o755)


def test_a_session_start_starts_the_check_detached(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    report = dk.home / "spawned.txt"
    stub_shim(dk, report)
    (dk.home / "auto-forward.json").unlink()  # this machine has not checked yet today
    res = dk.ok("hook", "brief", cwd=repo, stdin=session_start(repo))
    assert "hookSpecificOutput" in res.stdout and res.stderr == ""
    assert (dk.home / "auto-forward.log").exists()  # what the child says has a home
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not report.exists():
        time.sleep(0.02)
    assert report.read_text().split() == ["upgrade", "--auto"]


def test_a_session_start_with_a_check_today_starts_nothing(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    report = dk.home / "spawned.txt"
    stub_shim(dk, report)
    res = dk.ok("hook", "brief", cwd=repo, stdin=session_start(repo))  # the harness's home is checked today
    assert "hookSpecificOutput" in res.stdout
    time.sleep(0.2)
    assert not report.exists() and not (dk.home / "auto-forward.log").exists()
