"""dk.task-attempt.v1 is frozen by tests/fixtures/task-attempt.v1.json: add fields, never rename."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import report, runlog

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "task-attempt.v1.json").read_text())
FROZEN = {"schema", "ts", "feature", "task", "attempt", "run_id", "agent", "lane", "model", "escalated_from", "outcome",
          "agent_session_id", "gates", "jev", "files", "commit", "attempt_ref", "blockers", "duration_ms", "wave", "swarm_run", "nudges"}


def test_fixture_pins_the_field_names() -> None:
    assert FROZEN <= set(FIXTURE) and FIXTURE["schema"] == runlog.SCHEMA
    assert set(FIXTURE["gates"][0]) >= {"name", "exit", "passed", "ms", "log", "command"}
    assert set(FIXTURE["jev"]) >= {"mode", "verdict", "implements", "completeness", "flags"}


def test_fixture_round_trips_through_the_writer_and_the_readers(tmp_path: Path) -> None:
    fields = {k: v for k, v in FIXTURE.items() if k not in ("schema", "ts")}
    line = runlog.record_attempt(tmp_path, **fields)
    assert runlog.attempts(tmp_path) == [line] and line["schema"] == runlog.SCHEMA
    assert line["agent_session_id"] == FIXTURE["agent_session_id"]
    assert line["gates"][0]["command"] == FIXTURE["gates"][0]["command"]
    data = report.review(tmp_path)
    assert data["attempts"] == 1 and data["gate_failures"] == {"pytest": 1}
    assert data["jev"]["matrix"]["uncertain"]["red"] == 1 and data["escalations"][0]["from"] == "fast"
