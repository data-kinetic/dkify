"""dkify watch, against a fake `gh` that replays the recorded watcher samples in
_research/briefs/dev-watcher/03-watch-output-samples.md (#450, #427)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from obs_fixtures import FEATURE, attempt, bindir, fake_gh, project  # noqa: F401

from dkify import cli, watch

HEAD_450 = "68f4a99" + "0" * 33


def bugbot(cid: int, commit: str, path: str, line: int, title: str, severity: str = "Medium") -> dict:
    return {"id": cid, "original_commit_id": commit + "0" * (40 - len(commit)), "commit_id": HEAD_450,
            "path": path, "original_line": line, "line": None, "user": {"login": "cursor[bot]"},
            "body": f"### {title}\n\n**{severity} Severity**\n\n<!-- DESCRIPTION START -->\nDetails.\n"}


# task b0dtmtfjn: #450 head=68f4a99 CLEAN behind=0; three findings, none on the head commit.
FINDINGS_450 = [
    bugbot(1, "31151d1", "src/dkify/pipeline/swarm.py", 301, "Swarm leaves setup blockers uncommitted"),
    bugbot(2, "31151d1", "templates/scaffold-distributor/src/dkd/cli.py", 1036, "Broken config.yaml silently skips setup"),
    bugbot(3, "de52238", "templates/scaffold-distributor/src/dkd/cli.py", 1108, "In-place setup leaves checkout dirty"),
]
VIEW_450 = {"headRefOid": HEAD_450, "mergeStateStatus": "CLEAN", "headRefName": "fix/450", "baseRefName": "main",
            "state": "OPEN"}
PASS = [{"name": "test", "state": "SUCCESS", "bucket": "pass"}, {"name": "Cursor Bugbot", "state": "SUCCESS", "bucket": "pass"}]
PENDING = {"__exit__": 8, "out": [{"name": "test", "state": "IN_PROGRESS", "bucket": "pending"}]}


def events(project: Path, key: str) -> list[dict]:
    return [json.loads(l) for l in (project / ".dk" / "runs" / "watch" / f"{key}.jsonl").read_text().splitlines()]


def test_pr_findings_on_non_head_commits(project: Path, fake_gh, capsys) -> None:
    fake_gh({"view": [VIEW_450], "checks": [PENDING, PASS], "compare": [{"behind_by": 0}],
             "comments": [FINDINGS_450], "reviews": [[]]})
    code = watch.watch_pr(project, "450", "clean", 0, None)
    assert code == watch.FINDINGS  # checks green, findings present -> 5
    evs = events(project, "pr-450")
    settled = [e for e in evs if e["event"] == "checks_settled"]
    assert len(settled) == 1  # one block per state change, pending polls print nothing
    assert settled[0]["data"] | {} == {"pr": "450", "head": HEAD_450, "merge_state": "CLEAN", "behind": 0, "failed": []}
    found = [e["data"] for e in evs if e["event"] == "review_finding"]
    assert [(f["commit"], f["line"]) for f in found] == [("31151d1", 301), ("31151d1", 1036), ("de52238", 1108)]
    assert all(f["commit"] != HEAD_450[:7] for f in found)  # the #450 lesson: never head-only
    assert found[0]["title"] == "Swarm leaves setup blockers uncommitted"
    assert found[0]["severity"] == "medium" and found[0]["author"] == "cursor[bot]"
    out = capsys.readouterr().out
    assert "#450 head=68f4a99 CLEAN behind=0" in out
    assert "---[de52238] templates/scaffold-distributor/src/dkd/cli.py:1108 In-place setup leaves checkout dirty" in out


def test_pr_head_moves_findings_dedup_until_merged(project: Path, fake_gh) -> None:
    # tasks bzof13bxg / bdk6qaslk: the head moved to 6539bcb and a fourth finding appeared on it.
    new_head = "6539bcb" + "1" * 33
    moved = dict(VIEW_450, headRefOid=new_head)
    fourth = FINDINGS_450 + [bugbot(4, "6539bcb", "templates/scaffold-distributor/src/dkd/worktree_setup.py", 124,
                                    "Staged rename breaks in-place restore")]
    fake_gh({"view": [VIEW_450, moved, moved, dict(moved, state="MERGED")],
             "checks": [PASS, PENDING, PASS], "compare": [{"behind_by": 0}],
             "comments": [FINDINGS_450, FINDINGS_450, fourth], "reviews": [[]]})
    assert watch.watch_pr(project, "450", "merged", 0, None) == watch.OK
    kinds = [e["event"] for e in events(project, "pr-450")]
    assert kinds == ["checks_settled", "review_finding", "review_finding", "review_finding",
                     "head_moved", "checks_settled", "review_finding", "merged"]
    found = [e["data"]["commit"] for e in events(project, "pr-450") if e["event"] == "review_finding"]
    assert found == ["31151d1", "31151d1", "de52238", "6539bcb"]  # each comment once


def test_pr_failed_checks_and_review_changes_requested(project: Path, fake_gh) -> None:
    failed = [{"name": "test", "state": "FAILURE", "bucket": "fail"}, {"name": "lint", "state": "SUCCESS", "bucket": "pass"}]
    review = {"id": 9, "state": "CHANGES_REQUESTED", "commit_id": HEAD_450, "user": {"login": "rev"},
              "body": "Please add the fail-first test."}
    fake_gh({"view": [dict(VIEW_450, mergeStateStatus="BLOCKED")], "checks": [failed], "compare": [{"behind_by": 3}],
             "comments": [[]], "reviews": [[review, {"id": 10, "state": "APPROVED", "body": ""}]]})
    assert watch.watch_pr(project, "450", "clean", 0, None) == watch.FAILED
    evs = events(project, "pr-450")
    assert evs[0]["data"]["failed"] == ["test"] and evs[0]["data"]["behind"] == 3
    reviews = [e["data"] for e in evs if e["event"] == "review_finding"]
    assert len(reviews) == 1 and reviews[0]["severity"] == "high" and reviews[0]["path"] is None


def test_pr_timeout_exit_4(project: Path, fake_gh) -> None:
    fake_gh({"view": [VIEW_450], "checks": [PENDING], "comments": [[]], "reviews": [[]]})
    assert watch.watch_pr(project, "450", "clean", 0, 0.05) == watch.TIMEOUT
    assert events(project, "pr-450")[-1]["event"] == "timeout"


def test_pr_cli_json_and_gh_failure(project: Path, fake_gh, capsys) -> None:
    fake_gh({"view": [VIEW_450], "checks": [PASS], "compare": [{"behind_by": 0}], "comments": [[]], "reviews": [[]]})
    assert cli.main(["watch", "pr", "450", "--interval", "0", "--json"]) == 0
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    assert lines[0]["event"] == "checks_settled" and lines[0]["source"] == "watch"
    fake_gh({})  # every gh call fails
    assert cli.main(["watch", "pr", "450", "--interval", "0"]) == 2
    assert cli.main(["watch", "pr", "450", "--timeout", "soon"]) == 2


def test_ci_run(project: Path, fake_gh) -> None:
    running = {"status": "in_progress", "conclusion": "", "name": "CI", "headSha": "abc", "url": "u",
               "jobs": [{"name": "lint", "status": "completed", "conclusion": "success"},
                        {"name": "test", "status": "in_progress", "conclusion": ""}]}
    done = dict(running, status="completed", conclusion="failure",
                jobs=[{"name": "lint", "status": "completed", "conclusion": "success"},
                      {"name": "test", "status": "completed", "conclusion": "failure"}])
    fake_gh({"run": [running, running, done]})
    assert watch.watch_ci(project, "123", 0, None) == watch.FAILED
    kinds = [(e["event"], e["data"].get("name")) for e in events(project, "ci-123")]
    assert kinds == [("ci_status", None), ("job_finished", "lint"), ("ci_status", None), ("job_finished", "test"),
                     ("ci_completed", None)]


def test_feature_watch_reports_task_delta(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fdir = project / ".dk" / "specs" / FEATURE
    calls = []

    def fake_sleep(seconds: float) -> None:
        calls.append(seconds)
        if len(calls) == 2:
            attempt(project, task="T002", attempt=1, outcome="gate_failed")

    monkeypatch.setattr(watch, "SLEEP", fake_sleep)
    assert watch.watch_feature(project, fdir, "change", 1, None) == watch.FAILED
    evs = events(project, f"feature-{FEATURE}")
    assert [(e["event"], e["data"]["task"], e["data"]["state"]) for e in evs] == [("task_state", "T002", "failed")]
    assert calls == [1, 1.5]  # backed off once while nothing changed


def test_feature_watch_new_blocker_exit_5(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fdir = project / ".dk" / "specs" / FEATURE
    monkeypatch.setattr(watch, "SLEEP", lambda s: (fdir / "memory" / "blockers.md").write_text("- T003-B001 — no DB\n"))
    assert watch.watch_feature(project, fdir, "change", 1, None) == watch.FINDINGS
    assert events(project, f"feature-{FEATURE}")[0]["event"] == "blocker_opened"


def test_session_idle_and_nudge(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert watch.watch_session(project, 0.05, False, 0.01, None) == watch.OK
    assert events(project, "session")[-1]["event"] == "idle"
    from dkify import nudge

    sent = []
    monkeypatch.setattr(nudge, "run", lambda project, feature, **kw: sent.append(kw) or 3)
    assert watch.watch_session(project, 0.05, True, 0.01, None) == watch.OK
    assert sent == [{"send": True, "source": "watch"}]


def test_session_activity_resets_idle(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = []
    (project / ".dk" / "runs").mkdir(exist_ok=True)

    def busy(seconds: float) -> None:
        ticks.append(seconds)
        with (project / ".dk" / "runs" / "events.jsonl").open("a") as fh:
            fh.write('{"event": "task.begin"}\n')

    monkeypatch.setattr(watch, "SLEEP", busy)
    assert watch.watch_session(project, 3600, False, 1, 0.2) == watch.TIMEOUT
    assert all(e["event"] != "idle" for e in events(project, "session"))


def test_pr_nudge_on_findings_keeps_exit_code(project: Path, fake_gh, monkeypatch: pytest.MonkeyPatch) -> None:
    from dkify import nudge

    sent = []
    monkeypatch.setattr(nudge, "run", lambda project, feature, **kw: sent.append((feature, kw)) or 0)
    fake_gh({"view": [VIEW_450], "checks": [PASS], "compare": [{"behind_by": 0}], "comments": [FINDINGS_450],
             "reviews": [[]]})
    assert cli.main(["watch", "pr", "450", "--interval", "0", "--nudge"]) == watch.FINDINGS
    assert sent == [(None, {"send": True, "source": "watch"})]
