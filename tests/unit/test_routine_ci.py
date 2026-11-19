"""dk#722: dk-routine-ci files a flaky job and a required check with no run on the default head, once per cause."""

from __future__ import annotations

import json
from pathlib import Path

from _entries import env, project  # noqa: F401
from dkify import cli, routine_ci as ci


def run(id, name="ci", sha="a", conclusion="success", attempt=1, status="completed"):
    return {"id": id, "name": name, "head_sha": sha, "status": status, "conclusion": conclusion,
            "run_attempt": attempt}


def facts(tmp: Path, runs, jobs=None, required=(), checks=()) -> Path:
    d = tmp / "facts"
    d.mkdir(exist_ok=True)
    (d / "runs.json").write_text(json.dumps(runs))
    (d / "jobs.json").write_text(json.dumps(jobs or {}))
    (d / "required.json").write_text(json.dumps(list(required)))
    (d / "head.json").write_text(json.dumps({"sha": "h", "checks": list(checks)}))
    (d / "issues.json").write_text("[]")
    return d


def test_a_rerun_that_passed_names_the_job_that_failed_before_it():
    assert ci.flaky_attempts([run(1, attempt=2)]) == [("ci", 1, 1)]


def test_a_failed_run_then_a_passing_run_on_the_same_commit_is_flaky_and_another_commit_is_not():
    rows = [run(2, sha="a"), run(1, sha="a", conclusion="failure"), run(3, sha="b", conclusion="failure"),
            run(4, sha="c", conclusion="cancelled"), run(5, sha="c")]
    assert ci.flaky_attempts(rows) == [("ci", 1, 1)]


def test_a_failure_after_the_last_pass_is_not_flaky():
    rows = [run(1, sha="a"), run(2, sha="a", conclusion="failure")]  # passed, then genuinely broke
    assert ci.flaky_attempts(rows) == []


def test_one_flaky_finding_per_job_filed_once(project, tmp_path):
    d = facts(tmp_path, [run(7, attempt=2)],
              {"7/1": [{"name": "test", "conclusion": "failure"}, {"name": "lint", "conclusion": "success"}]})
    first = ci.run_ci(project, "o/r", d)
    assert [f["cause"] for f in first.findings] == ["flaky-ci-test"]
    assert [a["kind"] for a in first.taken()] == ["issue.create"]
    assert ci.run_ci(project, "o/r", d).taken() == []


def test_a_required_check_with_no_run_on_the_head_is_one_finding(project, tmp_path):
    d = facts(tmp_path, [], required=["replay", "lint"], checks=["replay", "other"])
    found = ci.run_ci(project, "o/r", d)
    assert [f["cause"] for f in found.findings] == ["required-missing-lint"]
    (d / "head.json").write_text(json.dumps({"sha": "new", "checks": ["replay"]}))
    assert ci.run_ci(project, "o/r", d).taken() == []  # a new head is not new evidence


def test_an_unanswered_source_is_one_unknown_finding_each(project, tmp_path):
    d = tmp_path / "facts"
    d.mkdir()
    (d / "issues.json").write_text("[]")
    found = ci.run_ci(project, "o/r", d)
    assert [f["cause"] for f in found.findings] == ["source-unavailable-runs", "source-unavailable-rules"]
    assert all(f["class"] == "unknown" for f in found.findings)


def test_the_cli_runs_ci(project, tmp_path):
    assert cli.main(["routine", "ci", "--repo", "o/r", "--from", str(facts(tmp_path, [])), "--dry-run"]) == 0
