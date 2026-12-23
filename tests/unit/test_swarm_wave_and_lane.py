"""#894, #940, #942: the nudge ignores its own machinery, an `[intent:verify]` row gets no worker lane, and a lane
starts with the lead's run records so verified evidence survives a new wave."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from dkify import nudge, runlog, swarm


def test_the_nudge_ignores_its_own_hooks_and_telemetry() -> None:
    """#894: a slow tag-gate and a code-2 hook block were cited back as 'unexplained' evidence."""
    assert nudge.own_event({"event": "hook.block", "hook": "stop", "code": 2})  # the nudge's own block
    assert not nudge.own_event({"event": "hook.fail", "hook": "tag-gate"})  # a real hook failure
    assert nudge.own_event({"event": "incident", "kind": "hook_slow"})
    assert nudge.own_event({"event": "nudge.sent"})
    assert nudge.own_event({"event": "swarm.stash"})
    assert not nudge.own_event({"event": "hook.block", "hook": "plan-gate", "code": 2})  # a real blocked write
    assert not nudge.own_event({"event": "task.rollback"})
    assert not nudge.own_event({"event": "incident", "kind": "friction"})


def test_an_intent_verify_row_gets_no_worker_lane() -> None:
    """#940: `swarm prepare` put an owner hand-acceptance row into a fast lane."""
    rows = {"T1": SimpleNamespace(row=SimpleNamespace(intent="change")),
            "T2": SimpleNamespace(row=SimpleNamespace(intent="verify"))}
    view = SimpleNamespace(tasks=rows)
    wave, hand = swarm.worker_wave(view, ["T1", "T2"])
    assert wave == ["T1"] and hand == ["T2"]


def test_a_lane_starts_with_the_leads_records_and_the_mirror_adds_only_its_own(tmp_path: Path) -> None:
    lead, lane = tmp_path / "lead", tmp_path / "lane"
    for root in (lead, lane):
        (root / ".dk" / "runs").mkdir(parents=True)
    lead_log = runlog.runs_dir(lead) / "tasks.jsonl"
    lead_log.write_text('{"task": "T001", "outcome": "done"}\n{"task": "T002", "outcome": "merged"}\n')
    m = {"run": "r1", "feature": "001-demo"}
    offsets = swarm.seed_lane(lead, m, lane)
    assert offsets == {"tasks.jsonl": 2}
    assert (runlog.runs_dir(lane) / "tasks.jsonl").read_text() == lead_log.read_text()

    with (runlog.runs_dir(lane) / "tasks.jsonl").open("a") as fh:
        fh.write('{"task": "T003", "outcome": "done"}\n')
    swarm.mirror(lead, m, "T003", lane)
    lines = lead_log.read_text().splitlines()
    assert len(lines) == 3 and json.loads(lines[-1])["task"] == "T003"


def test_the_packet_says_which_rows_are_a_persons_evidence(monkeypatch, tmp_path: Path) -> None:
    """#883: the nudge told the agent to `task verify T037`, an `[intent:verify]` row waiting on a run due the next day."""
    from dkify import report

    states = [{"id": "T037", "description": "accept the nightly run", "files": [], "status": "runnable",
               "attempts": 0, "intent": "verify"}]
    monkeypatch.setattr(report, "task_states", lambda project, fdir: states)
    packet = nudge.build_packet(tmp_path, None)
    assert packet["runnable"] == [{"id": "T037", "description": "accept the nightly run", "files": [],
                                   "status": "runnable", "attempts": 0, "intent": "verify"}]
