"""dkify feedback e4a3ab7e (kitman-review, 3.6.5) and d8f2b9b3 (kitman-labs-workshop, 3.6.7): plan-gate
blocked every edit in a swarm lane, because the lane's branch dkify/wt/<run>-<task> is not the feature's.
The lane's feature comes from its run's manifest in the main checkout."""

from __future__ import annotations

import json
from pathlib import Path

from _entries import env, git, project  # noqa: F401
from dkify import features, hooks

RUN = "20261007T120000-abc123"


def lane(project: Path, *, plan: bool, manifest: bool = True) -> Path:
    spec = project / ".dk" / "specs" / "001-demo"
    spec.mkdir(parents=True)
    (spec / "spec.md").write_text("# Spec\n")
    if plan:
        (spec / "plan.md").write_text("# Plan\n")
    git(project, "add", "-A")
    git(project, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "feature")
    git(project, "branch", "-M", "main")  # a known default branch: plan-gate's branch rule is live, as in the reports
    run_dir = project / ".dk" / "runs" / RUN
    wt = run_dir / "worktrees" / "T001"
    git(project, "worktree", "add", "-q", "-b", f"dkify/wt/{RUN}-T001", str(wt))
    if manifest:
        (run_dir / "swarm.json").write_text(json.dumps({"schema": "dk.swarm-run.v1", "run": RUN, "feature": "001-demo"}))
    return wt


def edit(wt: Path, rel: str) -> dict:
    return {"cwd": str(wt), "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": str(wt / rel)}}


def test_a_lane_resolves_its_feature_and_the_planned_edit_passes(project):
    wt = lane(project, plan=True)
    assert features.active(wt) == "001-demo"
    assert hooks.plan_gate(wt, edit(wt, "src/app.py")) == 0


def test_a_lane_of_an_unplanned_feature_is_still_gated(project, capsys):
    wt = lane(project, plan=False)
    assert hooks.plan_gate(wt, edit(wt, "src/app.py")) == hooks.BLOCK
    assert "001-demo is a dkify feature with no plan.md" in capsys.readouterr().err


def test_without_a_manifest_nothing_is_guessed(project):
    wt = lane(project, plan=True, manifest=False)
    assert features.lane_feature(wt, f"dkify/wt/{RUN}-T001") is None
    assert features.lane_feature(project, f"dkify/wt/{RUN}-T001") is None  # not a lane's path
