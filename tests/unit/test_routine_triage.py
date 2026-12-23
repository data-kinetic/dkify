"""dk#719's exit: two dk-routine-triage runs on the same facts — the second writes nothing. One cause, one issue."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from _entries import env, project  # noqa: F401
from dkify import cli, routine, routine_triage as triage

INCIDENT = {"fp": "a1b2c3d4e5f6a7b8", "kind": "exception", "command": "tasks", "exc_type": "KeyError",
            "frame": "dkify/tasks.py:parse", "summary": "KeyError: 'T001'", "status": "open", "count": 3}
RED = {"name": "ci", "status": "completed", "conclusion": "failure", "head_sha": "abc123", "html_url": "u/1"}
GREEN = {"name": "publish", "status": "completed", "conclusion": "success", "head_sha": "abc123", "html_url": "u/2"}


def fixtures(tmp: Path, issues=(), incidents=(INCIDENT,), runs=(RED, GREEN), skip=()) -> Path:
    d = tmp / "facts"
    d.mkdir(exist_ok=True)
    for name, rows in (("issues.json", issues), ("incidents.json", incidents), ("runs.json", runs)):
        if name not in skip:
            (d / name).write_text(json.dumps(list(rows)))
    return d


def issues(d: Path) -> list[dict]:
    return json.loads((d / "issues.json").read_text())


def test_two_runs_on_the_same_facts_the_second_writes_nothing(project, tmp_path, monkeypatch):
    for key in [k for k in os.environ if k not in ("PATH", "HOME", "DKIFY_HOME", "GIT_CONFIG_GLOBAL",
                                                   "GIT_CONFIG_NOSYSTEM", "DKIFY_NO_EVENTS")]:
        monkeypatch.delenv(key)  # FR-013: nothing from the scheduler's environment is needed
    d = fixtures(tmp_path)
    first = triage.run_triage(project, "o/r", d)
    assert [a["kind"] for a in first.taken()] == ["issue.create", "issue.create"]
    assert first.state == "finished" and {f["cause"] for f in first.findings} == {
        "dkify-incident-a1b2c3d4e5f6a7b8", "ci-red-ci"}
    second = triage.run_triage(project, "o/r", d)
    assert second.taken() == [] and second.actions == []
    assert len(issues(d)) == 2
    for issue in issues(d):
        assert len(routine.markers_in(issue["body"])) == 1 and triage.EVIDENCE.search(issue["body"])


def test_new_evidence_is_one_comment_and_the_fingerprint_moves(project, tmp_path):
    d = fixtures(tmp_path)
    triage.run_triage(project, "o/r", d)
    (d / "runs.json").write_text(json.dumps([{**RED, "head_sha": "def456"}]))
    again = triage.run_triage(project, "o/r", d)
    assert [a["kind"] for a in again.taken()] == ["issue.comment", "issue.update"]
    assert triage.run_triage(project, "o/r", d).taken() == []
    [ci] = [i for i in issues(d) if "ci-red-ci" in i["body"]]
    assert len(ci["comments"]) == 1 and "def456" in ci["comments"][0]


def test_a_closed_issue_found_again_is_reopened_unless_not_planned(project, tmp_path):
    d = fixtures(tmp_path)
    triage.run_triage(project, "o/r", d)
    rows = issues(d)
    rows[0]["state"], rows[0]["state_reason"] = "closed", "completed"
    rows[1]["state"], rows[1]["state_reason"] = "closed", "not_planned"
    (d / "issues.json").write_text(json.dumps(rows))
    again = triage.run_triage(project, "o/r", d)
    assert [a["kind"] for a in again.taken()] == ["issue.reopen", "issue.comment", "issue.update"]
    assert [i["state"] for i in issues(d)] == ["open", "closed"]
    assert triage.run_triage(project, "o/r", d).taken() == []


def test_an_unanswered_source_is_one_unknown_finding_filed_once(project, tmp_path):
    d = fixtures(tmp_path, skip=("runs.json",))
    first = triage.run_triage(project, "o/r", d)
    assert {s["name"]: s["status"] for s in first.sources}["runs"] == "unavailable"
    unknown = [f for f in first.findings if f["class"] == "unknown"]
    assert [f["cause"] for f in unknown] == ["source-unavailable-runs"]
    assert triage.run_triage(project, "o/r", d).taken() == []  # a source that stays down alerts exactly once


def test_a_dry_run_plans_and_writes_nothing(project, tmp_path):
    d = fixtures(tmp_path)
    run = triage.run_triage(project, "o/r", d, dry_run=True)
    assert [a["outcome"] for a in run.actions] == ["would", "would"] and issues(d) == []
    assert routine.latest(project, "triage") is None  # nothing a real run reads


def test_the_plan_is_pure_and_keys_on_the_marker():
    f = triage._finding("ci-red-ci", "bug", "t", "runs", "e")
    body = triage.body(f)
    assert triage.reconcile([f], []) and triage.reconcile([f], [{"number": 1, "state": "open", "body": body}]) == []
    other = {"number": 2, "state": "open", "body": body.replace("dk-routine:triage:", "dk-routine:security:")}
    assert triage.reconcile([f], [other])[0]["kind"] == "issue.create"  # another routine's marker is not ours


def test_secrets_in_gathered_text_are_redacted(project, tmp_path):
    leaky = {**INCIDENT, "summary": "boom token=ghp_" + "c" * 36}
    d = fixtures(tmp_path, incidents=(leaky,), runs=())
    triage.run_triage(project, "o/r", d)
    written = (d / "issues.json").read_text() + "".join(p.read_text() for p in routine.store(project).rglob("*.json"))
    assert "ghp_" not in written


def test_the_cli_runs_triage_from_fixtures(project, tmp_path, capsys):
    d = fixtures(tmp_path)
    assert cli.main(["routine", "triage", "--repo", "o/r", "--from", str(d)]) == 0
    capsys.readouterr()
    assert cli.main(["--json", "routine", "triage", "--repo", "o/r", "--from", str(d)]) == 0
    doc = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert doc["actions"] == [] and doc["state"] == "finished"


def test_triage_is_refused_while_another_triage_run_is_open(project, tmp_path):
    routine.begin(project, "triage", repo="o/r")
    with pytest.raises(routine.RoutineError):
        triage.run_triage(project, "o/r", fixtures(tmp_path))
