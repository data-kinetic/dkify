"""#783 reproduction (planning evidence, red on origin/main f87126ed).

A swarm wave is in flight: T002's lane reported done before the last three nudges, T003's lane is still working.
The stop-hook nudge must see the wave: no handoff for "no progress" while lanes are live, and no row of the wave
listed as runnable with 0 attempts.
"""

from __future__ import annotations

import json
from pathlib import Path

from obs_fixtures import FEATURE, git, project  # noqa: F401
from test_nudge import check, fdir, history, ts

from dkify import nudge


def _wave(root: Path) -> None:
    rdir = root / ".dk" / "runs" / "R1"
    (rdir / "swarm.json").parent.mkdir(parents=True, exist_ok=True)
    (rdir / "swarm.json").write_text(json.dumps({"run": "R1", "feature": FEATURE, "wave": 2, "base": "x",
                                                 "lead_branch": FEATURE, "tasks": ["T002", "T003"],
                                                 "status": "prepared"}))
    for tid in ("T002", "T003"):
        (rdir / "worktrees" / tid / ".dk" / "runs").mkdir(parents=True)
    lane = rdir / "worktrees" / "T002" / ".dk" / "runs"
    (lane / "tasks.jsonl").write_text(json.dumps({"ts": ts(40), "feature": FEATURE, "task": "T002", "attempt": 1,
                                                  "outcome": "done", "gates": [{"name": "pytest", "passed": True}]}) + "\n")
    head = git(root, "rev-parse", "HEAD")  # three nudges after T002's lane finished; T003's lane still at work
    history(root, [{"ts": ts(30 - i), "head": head, "done_rows": 1} for i in range(3)])


def test_a_live_wave_is_not_a_stall(project: Path) -> None:
    _wave(project)
    got = check(project)
    assert got is None or got[0] != "handoff", got  # main: ('handoff', '3 nudges ... without progress', 'stalled')


def test_the_packet_does_not_call_a_lane_runnable_with_no_attempts(project: Path) -> None:
    _wave(project)
    packet = nudge.build_packet(project, fdir(project))
    runnable = {r["id"]: r for r in packet["runnable"]}
    assert "T002" not in runnable and "T003" not in runnable, runnable  # main: both, "attempts": 0
