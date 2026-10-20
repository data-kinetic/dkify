"""dk.task-attempt.v1 is frozen by tests/fixtures/task-attempt.v1.json: add fields, never rename."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import report, runlog

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "task-attempt.v1.json").read_text())
FROZEN = {"schema", "ts", "feature", "task", "attempt", "run_id", "agent", "lane", "model", "escalated_from", "outcome",
          "agent_session_id", "gates", "jev", "files", "commit", "attempt_ref", "blockers", "duration_ms", "wave", "swarm_run", "nudges",
          "renamed_from"}


def test_fixture_pins_the_field_names() -> None:
    assert FROZEN <= set(FIXTURE) and FIXTURE["schema"] == runlog.SCHEMA
    assert set(FIXTURE["gates"][0]) >= {"name", "exit", "passed", "ms", "log", "command"}
    assert set(FIXTURE["jev"]) >= {"mode", "verdict", "implements", "completeness", "flags"}


def test_fixture_round_trips_through_the_writer_and_the_readers(tmp_path: Path) -> None:
    fields = {k: v for k, v in FIXTURE.items() if k not in ("schema", "ts", "renamed_from")}
    line = runlog.record_attempt(tmp_path, **{**fields, "feature": FIXTURE["renamed_from"]})
    # `feature rename` carries the task's latest attempt to the new name as a copy that names where it came from
    carried = runlog.record_attempt(tmp_path, **{**line, "feature": FIXTURE["feature"], "renamed_from": line["feature"]})
    assert runlog.attempts(tmp_path) == [line, carried] and line["schema"] == runlog.SCHEMA
    assert {**carried, "feature": line["feature"]} == {**line, "renamed_from": line["feature"]}  # ts and attempt kept
    assert line["agent_session_id"] == FIXTURE["agent_session_id"]
    assert line["gates"][0]["command"] == FIXTURE["gates"][0]["command"]
    data = report.review(tmp_path)  # the carried copy is the task's state, not one more attempt
    assert data["attempts"] == 1 and data["gate_failures"] == {"pytest": 1}
    assert data["jev"]["matrix"]["uncertain"]["red"] == 1 and data["escalations"][0]["from"] == "fast"


def test_read_jsonl_tail_drops_the_cut_first_line_of_a_long_file(tmp_path: Path) -> None:
    path = tmp_path / "x.jsonl"
    path.write_text("".join(json.dumps({"n": i, "pad": "p" * 40}) + "\n" for i in range(100)))
    rows = runlog.read_jsonl_tail(path, 500)
    assert 0 < len(rows) < 12 and rows[-1]["n"] == 99
    assert [r["n"] for r in rows] == list(range(100 - len(rows), 100))


def test_read_jsonl_tail_keeps_every_row_of_a_small_file(tmp_path: Path) -> None:
    path = tmp_path / "x.jsonl"
    path.write_text('{"n": 1}\nnot json\n{"n": 2}\n[3]\n')
    assert runlog.read_jsonl_tail(path) == [{"n": 1}, {"n": 2}] == runlog.read_jsonl(path)


def test_read_jsonl_tail_of_a_missing_file_is_empty(tmp_path: Path) -> None:
    assert runlog.read_jsonl_tail(tmp_path / "nope.jsonl") == []
