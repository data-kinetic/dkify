"""dk#722: dk-routine-prs classifies every open PR, arms green ones only on a read merge queue that CI listens to,
updates a cancelled-only PR's branch once per head, and names stale and dirty PRs once."""

from __future__ import annotations

import calendar
import json
import time
from pathlib import Path

import pytest

from _entries import env, project  # noqa: F401
from dkify import cli, routine_prs as prs

NOW = calendar.timegm((2026, 11, 19, 12, 0, 0, 0, 0, 0))
FRESH, OLD = "2026-11-19T10:00:00Z", "2026-11-15T10:00:00Z"
OK = [{"name": "replay", "status": "completed", "conclusion": "success"},
      {"name": "proof", "status": "completed", "conclusion": "skipped"}]
CANCELLED = [{"name": "replay", "status": "completed", "conclusion": "cancelled"}]
FAILED = [{"name": "replay", "status": "completed", "conclusion": "failure"}, *CANCELLED]


def pr(number, checks=OK, draft=False, state="clean", updated=FRESH, armed=False, sha="s"):
    return {"number": number, "draft": draft, "title": f"PR {number}", "updated_at": updated, "head_sha": f"{sha}{number}",
            "base": "main", "auto_merge": armed, "mergeable_state": state, "checks": checks}


def facts(tmp: Path, rows, rules=("merge_queue",)) -> Path:
    d = tmp / "facts"
    d.mkdir(exist_ok=True)
    (d / "prs.json").write_text(json.dumps(rows))
    (d / "rules.json").write_text(json.dumps({"main": list(rules)}))
    (d / "issues.json").write_text("[]")
    return d


def listens(project: Path, yes: bool = True) -> None:
    flows = project / ".github" / "workflows"
    flows.mkdir(parents=True, exist_ok=True)
    (flows / "ci.yml").write_text("on:\n  pull_request:\n" + ("  merge_group:\n" if yes else ""))


@pytest.mark.parametrize("row,klass", [
    (pr(1), "green"), (pr(2, draft=True), "draft"), (pr(3, state="dirty"), "dirty"), (pr(4, checks=[]), "unknown"),
    (pr(5, checks=[{"name": "x", "status": "in_progress", "conclusion": None}]), "unknown"),
    (pr(6, checks=CANCELLED), "blocked-cancelled"), (pr(7, checks=FAILED), "blocked-other"),
])
def test_each_pr_gets_one_of_six_classes(row, klass):
    assert prs.classify(row) == klass


def test_only_non_draft_green_prs_are_armed_and_only_once(project, tmp_path):
    listens(project)
    d = facts(tmp_path, [pr(1), pr(2, draft=True), pr(3, armed=True), pr(4, checks=FAILED)])
    first = prs.run_prs(project, "o/r", d, now=NOW)
    assert [(a["kind"], a["target"]) for a in first.taken()] == [("pr.arm", "1@s1")]
    assert prs.run_prs(project, "o/r", d, now=NOW).taken() == []  # it is armed now


def test_no_arming_without_a_merge_queue_and_one_finding_when_ci_ignores_merge_group(project, tmp_path):
    listens(project, yes=False)
    run = prs.run_prs(project, "o/r", facts(tmp_path, [pr(1)]), now=NOW)
    assert [a["kind"] for a in run.taken()] == ["issue.create"]
    assert [f["cause"] for f in run.findings] == ["merge-group-missing-main"]
    listens(project)
    d = facts(tmp_path, [pr(1)], rules=())
    assert prs.run_prs(project, "o/r", d, now=NOW).taken() == []  # no queue on the base: no merge path to arm


def test_a_cancelled_only_pr_is_updated_once_per_head(project, tmp_path):
    listens(project)
    d = facts(tmp_path, [pr(6, checks=CANCELLED)])
    assert [a["kind"] for a in prs.run_prs(project, "o/r", d, now=NOW).taken()] == ["pr.update-branch"]
    assert prs.run_prs(project, "o/r", d, now=NOW).taken() == []
    (d / "prs.json").write_text(json.dumps([pr(6, checks=CANCELLED, sha="t")]))  # a new head may be asked again
    assert [a["kind"] for a in prs.run_prs(project, "o/r", d, now=NOW).taken()] == ["pr.update-branch"]


def test_stale_and_dirty_prs_are_one_issue_each_and_filed_once(project, tmp_path):
    listens(project)
    d = facts(tmp_path, [pr(1, updated=OLD, checks=FAILED), pr(2, updated=OLD, draft=True), pr(3, state="dirty"),
                         pr(4, updated=OLD, state="dirty")])
    first = prs.run_prs(project, "o/r", d, now=NOW)
    assert sorted(f["cause"] for f in first.findings) == ["dirty-prs", "stale-prs"]
    issues = {i["title"]: i["body"] for i in json.loads((d / "issues.json").read_text())}
    [stale] = [b for t, b in issues.items() if "stale" in t]
    assert "#1 " in stale and "#4 " in stale and "#2 " not in stale  # every stale non-draft PR named
    assert prs.run_prs(project, "o/r", d, now=NOW).taken() == []


def test_a_dry_run_arms_nothing(project, tmp_path):
    listens(project)
    d = facts(tmp_path, [pr(1)])
    run = prs.run_prs(project, "o/r", d, dry_run=True, now=NOW)
    assert [a["outcome"] for a in run.actions] == ["would"]
    assert json.loads((d / "prs.json").read_text())[0]["auto_merge"] is False


def test_an_unanswered_pr_source_is_one_unknown_finding(project, tmp_path):
    d = tmp_path / "facts"
    d.mkdir()
    (d / "issues.json").write_text("[]")
    run = prs.run_prs(project, "o/r", d, now=NOW)
    assert [f["cause"] for f in run.findings] == ["source-unavailable-prs"] and run.actions[0]["kind"] == "issue.create"
    assert prs.run_prs(project, "o/r", d, now=NOW).taken() == []


def test_the_cli_runs_prs(project, tmp_path):
    listens(project)
    assert cli.main(["routine", "prs", "--repo", "o/r", "--from", str(facts(tmp_path, [pr(1)])), "--dry-run"]) == 0


def test_age_reads_github_timestamps():
    assert prs._age({"updated_at": "2026-11-17T12:00:00Z"}, NOW) == 2 * 24 * 3600
    assert prs._age({"updated_at": "garbage"}, time.time()) == 0.0
