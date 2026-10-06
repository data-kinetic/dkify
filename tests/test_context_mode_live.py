"""Live Claude Code tier for 017 (FR-041, Verification 4). [LOUD] [ZVAL] [PRIVY] [NOLOG] [SPEND]

These spend real model calls through the installed `claude` CLI, so they are skipped unless
`DK_CLAUDE_LIVE=1` and `claude`/`node` resolve on PATH (`requires_claude_live`). Run with:

    DK_CLAUDE_LIVE=1 .dk/.venv/bin/pytest -q -m live tests/test_context_mode_live.py

Each run is Haiku with a `--max-budget-usd` cap; the whole module costs a few cents.

WHY TWO RUNS FOR ONE COMPACTION

`claude -p` takes one prompt, so a run cannot both do work and then `/compact` it. The first
run reads a file and reports; the second resumes that session with `/compact` as its whole
prompt. That second run is the forced compaction under test: its record must carry exactly
one `manual` entry from the session log, while the first run's record says it observed none
(`[]`, not null).

WHY THE REAL HOME

`_hermetic_home` gives every test an empty HOME, where `claude` is not logged in. The live
tier restores the developer's HOME, captured here at import (before any fixture runs), for
the agent child only to find its login. The scratch project is initialised under the
hermetic HOME first and has no enrollment binding, so nothing reaches a control plane.

A-2 (spec, Assumptions) is re-asserted against the CLI actually installed: the recorder's
hook events, and the session log's `compact_boundary` with its trigger and token counts. A
newer CLI that changes either fails here instead of silently degrading capture to `hooks`
or null.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from tests.conftest import requires_claude_live

pytestmark = requires_claude_live

#: The developer's HOME, read before `_hermetic_home` replaces it. `claude` keeps its login
#: and session logs there.
_REAL_HOME = os.environ.get("HOME", "")

#: The `fast` lane (Haiku for claude) keeps the spend to cents; the cap is a ceiling. [SPEND]
MODEL, BUDGET_USD, TIMEOUT_S = "fast", 0.50, 600

READ_BODY = """\
Use the Read tool to read the file `notes.txt` in the current directory. Do not edit,
create or run anything else. Then report done, with the file's first line as the summary.
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A scratch dkify project whose path has a space (FR-009), then the real HOME."""
    from typer.testing import CliRunner

    from dkify.cli import app

    root = tmp_path / "live project"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True, check=True)
    monkeypatch.chdir(root)
    result = CliRunner().invoke(app, ["init", "live", "--ai", "claude", "--no-git"])
    assert result.exit_code == 0, result.output
    (root / "notes.txt").write_text("compaction live probe\nsecond line\n")
    monkeypatch.setenv("HOME", _REAL_HOME)
    return root


def _run(project: Path, body: str, **kwargs):
    from dkify.runtime.invoke import run_headless

    return run_headless("claude", "dk-plan", project_root=project, body=body, model=MODEL,
                        budget_usd=BUDGET_USD, timeout_s=TIMEOUT_S, **kwargs)


def _events(project: Path, run_id: str) -> list[dict]:
    from dkify.ledger import Ledger
    from dkify.runtime.compaction import events_path

    path = events_path(Ledger(project).result_path(run_id).absolute().parent)
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _is_count(value) -> bool:
    return type(value) is int and value >= 0


def test_a_forced_compact_is_recorded_from_the_session_log(project):
    """B16: Context Mode off, one forced `/compact` headless run (Verification 4)."""
    from dkify.ledger import Ledger

    ledger = Ledger(project)

    first = _run(project, READ_BODY)
    assert first.run.outcome == "done", first.run.error
    assert first.run.session_token, "the envelope named no session to resume"
    worked = ledger.load(first.run.run_id)
    # Observed, and none completed: the session log was readable (FR-011).
    assert worked["compactions"] == []
    assert worked["result"]["compaction"] == {"attempts": 0, "completed": 0,
                                              "source": "transcript"}
    assert worked["result"]["usage_source"] == "modelUsage"
    assert _is_count(worked["tokens"]["cache_read"]) and _is_count(worked["tokens"]["cache_write"])
    assert worked["extensions"] == []

    forced = _run(project, "/compact", resume_token=first.run.session_token)
    assert forced.exit_code == 0, forced.stderr
    stored = ledger.load(forced.run.run_id)

    # The record: one completed manual compaction, read from the transcript.
    assert len(stored["compactions"]) == 1, stored["compactions"]
    entry = stored["compactions"][0]
    assert entry["trigger"] == "manual"
    assert _is_count(entry["rereads_after"]), entry
    assert _is_count(entry["tokens_before"]) and _is_count(entry["tokens_after"]), entry
    assert entry["tokens_after"] < entry["tokens_before"], entry
    assert stored["result"]["compaction"] == {"attempts": 1, "completed": 1,
                                              "source": "transcript"}
    # Accounting (FR-001, FR-002, FR-004): `/compact`'s envelope zeroes `usage` and puts the
    # summarisation call in `modelUsage` alone.
    assert stored["result"]["usage_source"] == "modelUsage"
    assert stored["result"]["usage_basis"] == "session-cumulative"
    assert _is_count(stored["tokens"]["cache_read"]) and _is_count(stored["tokens"]["cache_write"])
    assert stored["extensions"] == []

    # A-2 on the installed CLI: in headless mode the pre-compaction hook fires with the
    # trigger, the post-compaction session start fires with `source: compact`, and the
    # recorder keeps only the contract's fields (FR-013).
    events = _events(project, forced.run.run_id)
    names = [e["hook_event_name"] for e in events]
    assert names.count("PreCompact") == 1 and names.count("SessionStart") == 1, names
    assert names.index("PreCompact") < names.index("SessionStart"), names
    pre = events[names.index("PreCompact")]
    start = events[names.index("SessionStart")]
    assert pre["trigger"] == "manual" and start["source"] == "compact"
    assert {e.get("session_id") for e in events} == {first.run.session_token}
    allowed = {"hook_event_name", "trigger", "source", "session_id", "transcript_path", "at"}
    assert all(set(e) <= allowed for e in events), events
    assert not any(k in json.dumps(stored) for k in ("transcript_path", "custom_instructions"))

    transcript = ledger.transcript_path(forced.run.run_id).read_text()
    assert "compaction_capture_unavailable" not in transcript
    assert "compaction_event_dropped" not in transcript
