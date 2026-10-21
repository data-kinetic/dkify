"""The tallies `report review` and the dashboard count: pinned so a change to how they are summed shows."""

from __future__ import annotations

import json
from pathlib import Path

from obs_fixtures import FEATURE, attempt, git, project  # noqa: F401, F811
from test_report import seed

from dkify import report

RUNS = (".dk", "runs")


def _events(root: Path, rows: list[dict]) -> None:
    (root.joinpath(*RUNS) / "events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_review_tallies(project: Path) -> None:
    seed(project)
    attempt(project, task="T007", attempt=1, lane="mid", outcome="gate_failed",
            gates=[{"name": "ruff", "exit": 1, "passed": False}, {"name": "mypy", "exit": 1, "passed": False},
                   {"name": "ruff", "exit": 1, "passed": False}])
    _events(project, [{"event": "nudge.hold", "rail": "no_change"}, {"event": "nudge.hold", "rail": "budget"},
                      {"event": "nudge.hold", "rail": "no_change"}, {"event": "nudge.hold"},
                      {"event": "nudge.handoff", "rail": "budget"}])
    data = report.review(project, FEATURE)
    assert list(data["gate_failures"].items()) == [("pytest", 3), ("ruff", 2), ("mypy", 1)]
    assert [(r["lane"], r["attempts"], r["succeeded"], r["success_rate"], r["median_ms"]) for r in data["lanes"]] == [
        ("fast", 4, 1, 0.25, 7500.0), ("mid", 3, 2, 0.667, 35000.0)]
    assert [(t["task"], t["attempts"], t["first_outcome"], t["last_outcome"], t["lane"], t["ms"], t["commit"])
            for t in data["per_task"]] == [
        ("T001", 1, "done", "done", "fast", 10000, "aaa1111"), ("T002", 2, "gate_failed", "done", "mid", 50000, None),
        ("T003", 1, "awaiting_merge", "awaiting_merge", "mid", 40000, None),
        ("T006", 2, "env_failed", "env_failed", "fast", 10000, None),
        ("T007", 1, "gate_failed", "gate_failed", "mid", 0, None)]
    assert data["median_task_ms"] == 25000


def test_held_rails_are_counted_by_rail(project: Path) -> None:
    seed(project)
    _events(project, [{"event": "nudge.hold", "rail": "no_change"}, {"event": "nudge.hold", "rail": "budget"},
                      {"event": "nudge.hold", "rail": "no_change"}, {"event": "nudge.hold"},
                      {"event": "nudge.handoff", "rail": "budget"}])
    nudges = report.review(project, FEATURE)["nudges"]
    assert dict(nudges["held"]) == {"no_change": 2, "budget": 1, "other": 1} and list(nudges["held"]) == ["no_change", "budget", "other"]
    assert nudges["handed_off"] == 1 and nudges["calls_avoided"] == 2


def test_task_counts_and_attempt_totals(project: Path) -> None:
    seed(project)
    states = {t["id"]: t for t in report.task_states(project, project / ".dk" / "specs" / FEATURE)}
    assert {k: t["attempts"] for k, t in states.items()} == {"T001": 1, "T002": 2, "T003": 1, "T004": 0, "T005": 0, "T006": 2}
    counts = report.build_dashboard_data(project, FEATURE)["counts"]
    assert counts == {"landed": 2, "failed": 1, "awaiting_merge": 1, "waiting": 1, "held": 1}
    assert list(counts) == ["landed", "awaiting_merge", "waiting", "held", "failed"]
