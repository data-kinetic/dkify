"""dk#719: `dkify routine` from the outside — a run begins, a second begin and an action above the tier are refused,
the run finishes, and the record shows what happened. No network, a temp DKIFY_HOME."""

from __future__ import annotations

import json


def test_a_routine_run_end_to_end(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    begun = dk.ok("--json", "routine", "begin", "triage", cwd=repo).result()
    assert begun["state"] == "running" and begun["tier"] == "file"

    again = dk("--json", "routine", "begin", "triage", cwd=repo)
    assert again.returncode == 1 and begun["run_id"] in again.stdout

    dk.ok("routine", "source", "triage", "issues", "--status", "ok", cwd=repo)
    refused = dk("--json", "routine", "action", "triage", "pr.open", "--target", "1", "--cause", "c", cwd=repo)
    assert refused.returncode == 1 and refused.result()["action"]["reason"] == "tier"
    dk.ok("routine", "action", "triage", "issue.comment", "--target", "7", "--cause", "c", cwd=repo)
    dk.ok("routine", "finish", "triage", cwd=repo)

    shown = dk.ok("--json", "routine", "show", "triage", cwd=repo).result()
    assert shown["state"] == "finished" and shown["run_id"] == begun["run_id"]
    assert [a["outcome"] for a in shown["actions"]] == ["refused", "done"]
    record = repo / ".dk" / "runs" / "routines" / "triage" / f"{begun['run_id']}.json"
    assert json.loads(record.read_text())["schema"] == "dk.routine-run.v1"
    assert dk.ok("routine", "begin", "triage", cwd=repo).returncode == 0  # the flight is free again
