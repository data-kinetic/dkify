"""dk#722: every routine files through one path, keyed by its own marker: a second run on the same facts writes nothing."""

from __future__ import annotations

import json

from _entries import env, project  # noqa: F401
from dkify import routine, routine_file


def test_any_routine_files_once_per_cause_under_its_own_marker(project, tmp_path):
    d = tmp_path / "facts"
    d.mkdir()
    (d / "issues.json").write_text("[]")
    tracker = routine_file.GitHub(project, "o/r", d)
    found = [routine_file.finding("flaky-replay", "bug", "replay is flaky", "runs", "job: replay\nsha: a")] * 2

    def work(run):
        routine_file.file(run, tracker, found, tracker.issues("ci"))

    first = routine_file.run_routine(project, "ci", "o/r", work)
    assert [a["kind"] for a in first.taken()] == ["issue.create"]  # a duplicate finding is one cause
    [issue] = json.loads((d / "issues.json").read_text())
    assert routine.markers_in(issue["body"]) == [("ci", "flaky-replay")]
    assert routine_file.run_routine(project, "ci", "o/r", work).taken() == []
    assert tracker.issues("triage") == []  # another routine's issues are not this one's


def test_every_crew_routine_has_a_ceiling():
    for name, tier in (("prs", "pr"), ("sweep", "sweep"), ("hygiene", "pr"), ("ci", "file"), ("digest", "read")):
        assert routine.CEILINGS[name] == tier


def test_a_failed_write_is_recorded_and_the_run_still_finishes(project, tmp_path, monkeypatch):
    tracker = routine_file.GitHub(project, "o/r", None)
    monkeypatch.setattr(tracker, "apply", lambda action: (_ for _ in ()).throw(routine_file.SourceDown("gh-failed")))

    def work(run):
        routine_file.file(run, tracker, [routine_file.finding("x", "bug", "t", "s", "e")], [])

    run = routine_file.run_routine(project, "ci", "o/r", work)
    assert run.state == "finished" and run.actions[0]["outcome"] == "failed" and routine_file.exit_code(run) == 1


def test_after_a_failed_write_the_rest_of_that_cause_is_not_attempted(project, tmp_path):

    class Flaky(routine_file.GitHub):
        def __init__(self):
            self.done = []

        def apply(self, action):
            if action["kind"] == "issue.comment":
                raise routine_file.SourceDown("gh-failed")
            self.done.append(action["kind"])
            return str(action.get("number", 1))

    plan = [{"kind": "issue.comment", "cause": "a", "number": 1, "body": "x"},
            {"kind": "issue.update", "cause": "a", "number": 1, "body": "y"},
            {"kind": "issue.update", "cause": "b", "number": 2, "body": "z"}]
    run = routine.begin(project, "triage", repo="o/r")
    tracker = Flaky()
    routine_file.apply_plan(run, tracker, plan)
    assert tracker.done == ["issue.update"]  # only b's: a's fingerprint must not move past its missing comment
    assert [(a["cause"], a["outcome"], a["reason"]) for a in run.actions] == [
        ("a", "failed", "gh-failed"), ("a", "failed", "earlier-action-failed"), ("b", "done", "")]
