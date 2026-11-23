"""report review / log / issue / prune."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from obs_fixtures import FEATURE, attempt, bindir, fake_gh, git, project  # noqa: F401

from dkify import __version__, cli, report

GREEN = [{"name": "pytest", "exit": 0, "passed": True, "ms": 100}]


def red(log: str | None = None) -> list[dict]:
    return [{"name": "ruff", "exit": 0, "passed": True},
            {"name": "pytest", "exit": 1, "passed": False, "log": log}]


def seed(root: Path) -> None:
    # T001: first pass. Jev shadow says pass -> agrees.
    attempt(root, task="T001", attempt=1, lane="fast", outcome="done", gates=GREEN, duration_ms=10_000,
            plugin_gates={"jev": {"mode": "shadow", "verdict": "pass"}}, commit="aaa1111")
    # T002: fails once on fast, escalates to mid, passes. Jev said pass on the red one (disagree).
    attempt(root, task="T002", attempt=1, lane="fast", outcome="gate_failed", gates=red(), duration_ms=20_000,
            plugin_gates={"jev": {"verdict": "pass"}}, run_id="r2")
    attempt(root, task="T002", attempt=2, lane="mid", escalated_from="fast", outcome="done", gates=GREEN,
            duration_ms=30_000, run_id="r2b")
    attempt(root, task="T002", attempt=2, lane="mid", outcome="merged", run_id="r2b")  # lifecycle, not an attempt
    # T003: Jev uncertain but gates green (flagged, gates passed). Verdict comes from plugin_gates.
    attempt(root, task="T003", attempt=1, lane="mid", outcome="awaiting_merge", gates=GREEN, duration_ms=40_000,
            plugin_gates={"jev": {"verdict": "uncertain"}}, run_id="r3")
    # T006: env failure, twice.
    attempt(root, task="T006", attempt=1, lane="fast", outcome="env_failed", gates=red(), duration_ms=5_000)
    attempt(root, task="T006", attempt=2, lane="fast", outcome="env_failed", gates=red(), duration_ms=5_000)
    (root / ".dk" / "specs" / FEATURE / "memory" / "blockers.md").write_text(
        "## T006-B001 — Postgres not running (2026-09-28)\n**Status**: Active\n**Affects**: T006\n\n"
        "## T002-B001 — flaky port (2026-09-27)\n**Status**: Resolved\n")


def test_review_metrics_on_fixture(project: Path) -> None:
    seed(project)
    data = report.review(project, FEATURE)
    assert data["tasks"] == 4
    assert data["attempts"] == 6  # the `merged` line is lifecycle, not an attempt
    assert data["first_pass"] == 2 and data["first_pass_rate"] == 0.5  # T001, T003
    assert data["attempts_per_task"] == 1.5
    assert data["escalations"] == [{"feature": FEATURE, "task": "T002", "from": "fast", "to": "mid", "attempt": 2}]
    assert data["gate_failures"] == {"pytest": 3}
    jev = data["jev"]
    assert jev["judged"] == 3
    assert jev["matrix"]["pass"] == {"green": 1, "red": 1}
    assert jev["matrix"]["uncertain"] == {"green": 1, "red": 0}
    assert [p["task"] for p in jev["flagged_but_gates_green"]] == ["T003"]
    assert [p["task"] for p in jev["passed_but_gates_red"]] == ["T002"]
    assert jev["agreement"] == 0.5  # decisive verdicts only: pass/green agrees, pass/red does not
    assert jev["decisive"] == 2 and jev["uncertain"] == 1
    lanes = {l["lane"]: l for l in data["lanes"]}
    assert lanes["fast"]["attempts"] == 4 and lanes["fast"]["succeeded"] == 1
    assert lanes["mid"]["success_rate"] == 1.0
    assert data["median_task_ms"] == 25_000  # per task totals: 10k, 50k, 40k, 10k
    assert [b["id"] for b in data["blockers"]] == ["T006-B001"]


def test_review_since_window_and_markdown(project: Path) -> None:
    seed(project)
    attempt(project, task="T004", attempt=1, lane="mid", outcome="done", gates=GREEN, ts="2026-09-28T12:00:00+0000")
    data = report.review(project, FEATURE, report.since_cutoff("2026-09-28T11:00:00+00:00"))
    assert data["tasks"] == 1
    assert report.since_cutoff("24h") < report.now() and report.parse_duration("45m") == 2700
    md = report.review_markdown(report.review(project, FEATURE))
    # #795: the lane numbers are the declared lanes; a fallback is not in the record, and the report says which it is
    assert data["lane_source"] == "declared"
    assert "### Lanes (declared" in md
    for heading in ("First-pass rate", "### Gate failures", "### Jev vs gates", "### Lanes", "### Nudges", "### Open blockers"):
        assert heading in md


def test_review_nudge_progress(project: Path) -> None:
    seed(project)
    runs = project / ".dk" / "runs"
    (runs / "nudges.jsonl").write_text("".join(json.dumps(n) + "\n" for n in [
        {"ts": "2026-09-28T09:00:00+0000", "feature": FEATURE, "text": "fix T002", "delivered": "printed", "head": "h1", "done_rows": 1},
        {"ts": "2026-09-28T09:30:00+0000", "feature": FEATURE, "text": "again", "delivered": "printed", "head": "h1", "done_rows": 1},
        {"ts": "2026-09-28T11:00:00+0000", "feature": FEATURE, "text": "last", "delivered": "printed", "head": "h1", "done_rows": 1},
    ]))
    data = report.review(project, FEATURE)
    # 09:00 -> 09:30 nothing; 09:30 -> 11:00 the 10:00 attempts passed gates; last one pending.
    assert [n["progress"] for n in data["nudges"]["timeline"]] == [False, True, None]
    assert data["nudges"]["sent"] == 3 and data["nudges"]["progress_followed"] == 1


def test_report_cli_json_and_exit_codes(project: Path, capsys) -> None:
    assert cli.main(["report", "review", "--json"]) == 3  # nothing recorded yet
    seed(project)
    capsys.readouterr()
    assert cli.main(["report", "review", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["event"] == "result" and payload["first_pass_rate"] == 0.5
    assert cli.main(["report", "log", "--md"]) == 0
    out = capsys.readouterr().out
    assert "| T002 | 2 | done | mid |" in out and "**Failures**" in out


# ----------------------------------------------------------------------------- issue


def bundle(root: Path, run_id: str, error_line: str) -> None:
    run = root / ".dk" / "runs" / run_id
    (run / "gates").mkdir(parents=True)
    (run / "gates" / "pytest.log").write_text(
        "collected 12 items\n\ntests/test_tokens.py F\n\n"
        f"E   {error_line}\nFAILED tests/test_tokens.py::test_refresh - AssertionError\n1 failed, 11 passed in 0.42s\n")
    (run / "invocation.json").write_text(json.dumps({"argv": ["dkify", "task", "verify", "T002"], "cwd": str(root)}))
    (run / "diff-at-failure.patch").write_text(
        "diff --git a/src/app/tokens.py b/src/app/tokens.py\n--- a/src/app/tokens.py\n+++ b/src/app/tokens.py\n"
        "@@ -1 +1,2 @@\n-old\n+new\n+more\n")
    attempt(root, task="T002", attempt=1, run_id=run_id, lane="fast", agent="claude", model="haiku",
            outcome="gate_failed", gates=red(f".dk/runs/{run_id}/gates/pytest.log"), duration_ms=1000)


def test_issue_draft_sections_and_signature(project: Path) -> None:
    bundle(project, "20260928T100000-aaaaaa", "AssertionError: expected 3600 got 60 at 0x7f3a2b1c")
    draft = report.issue_draft(project, "20260928T100000-aaaaaa")
    body = draft["body"]
    for section in ("### From", "### Version", "### Repro", "### Expected / Actual", "### Failing gate log",
                    "### Diff at failure", "### Attempts"):
        assert section in body, section
    assert "dkify task verify T002" in body
    assert f"dkify {__version__}" in body
    assert "`src/app/tokens.py` +2 −1" in body
    assert "| 1 | gate_failed | fast | pytest |" in body
    assert draft["gate"] == "pytest" and draft["outcome"] == "gate_failed" and draft["command"] == "task verify"
    assert draft["signature"].startswith("dk-sig-") and draft["signature"] in body
    assert "gh issue create" in body  # a draft; a human files it
    # Same failure, different volatile numbers/addresses -> same signature (dedupe works).
    bundle(project, "20260928T110000-bbbbbb", "AssertionError: expected 7200 got 120 at 0x7f00dead")
    assert report.issue_draft(project, "20260928T110000-bbbbbb")["signature"] == draft["signature"]


def test_issue_signature_changes_with_gate_and_outcome() -> None:
    base = report.signature("task verify", "gate_failed", "E <n>", "pytest")
    assert base != report.signature("task verify", "gate_failed", "E <n>", "ruff")
    assert base != report.signature("task verify", "timeout", "E <n>", "pytest")


def test_issue_dedupe_prints_existing(project: Path, fake_gh, capsys) -> None:
    bundle(project, "20260928T100000-aaaaaa", "AssertionError: boom")
    calls = fake_gh({"issues": [[{"number": 77, "title": "task verify: T002 gate_failed", "url": "https://x/77", "state": "OPEN"}]]})
    capsys.readouterr()
    assert cli.main(["report", "issue", "20260928T100000-aaaaaa", "--dedupe"]) == 2  # #547: never the cwd's repo
    got = capsys.readouterr()
    assert "--dedupe needs --repo" in got.out + got.err
    assert not calls.exists() or not calls.read_text()
    assert cli.main(["report", "issue", "20260928T100000-aaaaaa", "--dedupe", "--repo", "acme/app"]) == 0
    out = capsys.readouterr().out
    assert "already filed: #77" in out and "### Repro" not in out
    argv = json.loads(calls.read_text().splitlines()[0])
    assert argv[:4] == ["issue", "list", "--repo", "acme/app"] and any(a.startswith("dk-sig-") for a in argv)
    # never files anything
    assert not any(json.loads(l)[:2] == ["issue", "create"] for l in calls.read_text().splitlines())


def test_issue_missing_run_is_usage(project: Path) -> None:
    assert cli.main(["report", "issue", "nope"]) == 2


# ----------------------------------------------------------------------------- prune


def test_prune_check_then_prune(project: Path, capsys) -> None:
    runs = project / ".dk" / "runs"
    old_fail, old_ok, fresh = "20200101T000000-aaaaaa", "20200101T000000-bbbbbb", report.now().strftime("%Y%m%dT%H%M%S") + "-cccccc"
    for rid in (old_fail, old_ok, fresh):
        (runs / rid / "gates").mkdir(parents=True)
    (runs / "watch").mkdir()  # not a run dir: never pruned
    attempt(project, task="T002", outcome="gate_failed", run_id=old_fail, ts="2020-01-01T00:00:00+0000")
    attempt(project, task="T003", outcome="done", run_id=old_ok, ts=report.now().strftime("%Y-%m-%dT%H:%M:%S+0000"))
    attempt(project, task="T004", outcome="gate_failed", run_id=fresh, ts=report.now().strftime("%Y-%m-%dT%H:%M:%S+0000"))
    # an attempt ref with an old committer date
    env = {**__import__("os").environ, "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z", "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z"}
    tree = git(project, "write-tree")
    old_commit = git(project, "commit-tree", tree, "-m", "attempt", env=env)
    git(project, "update-ref", f"refs/dkify/attempts/{old_fail}/T002", old_commit)
    git(project, "update-ref", f"refs/dkify/attempts/{fresh}/T004", git(project, "rev-parse", "HEAD"))

    capsys.readouterr()
    assert cli.main(["report", "prune", "--check"]) == 1
    out = capsys.readouterr().out
    assert f"would remove .dk/runs/{old_fail}" in out and f"would remove .dk/runs/{old_ok}" in out
    assert fresh not in out and "watch" not in out.replace("would", "")
    assert f"refs/dkify/attempts/{old_fail}/T002" in out
    assert "1 expired lines" in out
    assert (runs / old_fail).is_dir()  # --check deletes nothing
    lines_before = (runs / "tasks.jsonl").read_text()

    assert cli.main(["report", "prune"]) == 0
    assert not (runs / old_fail).exists() and not (runs / old_ok).exists()
    assert (runs / fresh).is_dir() and (runs / "watch").is_dir()
    assert len((runs / "tasks.jsonl").read_text().splitlines()) == len(lines_before.splitlines()) - 1
    refs = git(project, "for-each-ref", "refs/dkify/attempts", "--format=%(refname)")
    assert refs == f"refs/dkify/attempts/{fresh}/T004"
    assert cli.main(["report", "prune", "--check"]) == 0


def test_prune_landed_drops_only_refs_of_tasks_state_calls_landed(project: Path, capsys) -> None:
    """#333: --landed deletes the attempt refs of tasks `state.view` calls landed (row ticked, or the done commit
    in HEAD), whatever their age. A lane's mirrored `done` whose merge conflicted (commit not in HEAD), a task
    still red, and a ref no record names keep their refs."""
    head = git(project, "rev-parse", "HEAD")
    elsewhere = git(project, "commit-tree", git(project, "write-tree"), "-p", head, "-m", "lane work, never merged")
    now = report.now().strftime("%Y-%m-%dT%H:%M:%S+0000")
    for task, later in (("T001", None), ("T002", {"outcome": "done", "commit": head}),
                        ("T003", {"outcome": "done", "commit": elsewhere}), ("T004", {"outcome": "merged", "commit": head}),
                        ("T006", None)):
        attempt(project, task=task, outcome="gate_failed", run_id=f"r-{task}", ts=now)
        if later:
            attempt(project, task=task, run_id=f"r-{task}b", ts=now, **later)
        git(project, "update-ref", f"refs/dkify/attempts/r-{task}/{task}", head)
    git(project, "update-ref", "refs/dkify/attempts/r-x/T009", head)  # no record names it
    capsys.readouterr()
    assert cli.main(["report", "prune", "--check"]) == 0  # every ref is fresh: age alone drops none
    assert cli.main(["report", "prune", "--landed", "--check"]) == 1
    out = capsys.readouterr().out
    assert all(f"would remove refs/dkify/attempts/r-{t}/{t}" in out for t in ("T001", "T002", "T004"))
    assert "r-T003" not in out and "r-T006" not in out and "r-x" not in out
    assert cli.main(["report", "prune", "--landed"]) == 0
    assert "removed refs/dkify/attempts/r-T002/T002" in capsys.readouterr().out
    refs = git(project, "for-each-ref", "refs/dkify/attempts", "--format=%(refname)").split()
    assert refs == ["refs/dkify/attempts/r-T003/T003", "refs/dkify/attempts/r-T006/T006", "refs/dkify/attempts/r-x/T009"]


def test_prune_reports_a_ref_it_could_not_delete_as_a_failure(project: Path, capsys) -> None:
    attempt(project, task="T001", outcome="gate_failed", run_id="r-a", ts=report.now().strftime("%Y-%m-%dT%H:%M:%S+0000"))
    git(project, "update-ref", "refs/dkify/attempts/r-a/T001", git(project, "rev-parse", "HEAD"))
    lock = project / ".git" / "refs" / "dkify" / "attempts" / "r-a" / "T001.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("")  # another git holds the ref: update-ref -d fails
    capsys.readouterr()
    assert cli.main(["report", "prune", "--landed"]) == 1
    out = capsys.readouterr().out
    assert "could not remove refs/dkify/attempts/r-a/T001" in out and "removed refs/dkify/attempts/r-a/T001" not in out
    assert "1 ref(s) could not be removed" in out
    assert git(project, "for-each-ref", "refs/dkify/attempts", "--format=%(refname)") == "refs/dkify/attempts/r-a/T001"


def test_doctor_names_a_dkos_advisory_for_an_open_local_incident(project: Path, capsys) -> None:
    from dkify import doctor, feedback, paths

    store = paths.dk_home() / "feedback"
    store.mkdir(parents=True)
    fps = {"new": "0123456789abcdef", "closed": "fedcba9876543210", "unfixed": "1111111111111111", "installed": "2222222222222222",
           "wontfix": "3333333333333333"}
    for name, fp in fps.items():
        (store / f"{fp}.json").write_text(json.dumps({"schema": feedback.SCHEMA, "fp": fp, "kind": "crash",
                                                      "status": "fixed" if name == "closed" else "open"}))
    ops = project / ".dk" / "runs" / "ops"
    ops.mkdir(parents=True)
    entry = lambda name, status, fixed_in=None: {"fingerprint": f"dkfp{fps[name]}", "status": status, "hint": "upgrade",  # noqa: E731
                                                 "advised_at": "2026-10-19T10:00:00Z", **({"fixed_in": fixed_in} if fixed_in else {})}
    rows = [entry("new", "fixed", "99.0.0"), entry("closed", "fixed", "99.0.0"), entry("unfixed", "open"),
            entry("installed", "fixed", "0.1.0"), entry("wontfix", "wontfix", "99.0.0")]
    # Track B's published shape (dkify#738, seam D165): keyed by fingerprint, fixed_in a release, not a sha
    (ops / "advisories.json").write_text(json.dumps({"schema": "dk.incident.advisories.v1",
                                                     "advisories": {r["fingerprint"]: r for r in rows}}))
    capsys.readouterr()
    doctor.run(project)
    out = capsys.readouterr().out
    assert f"incident dkfp{fps['new']} is fixed in 99.0.0: upgrade" in out
    for name in ("closed", "unfixed", "installed", "wontfix"):  # closed here, no fix yet, already installed, or never fixed
        assert f"dkfp{fps[name]} is fixed" not in out
    (ops / "advisories.json").write_text(json.dumps({"schema": "dk.incident.advisories.v1", "advisories": rows}))
    doctor.run(project)
    assert "is fixed in 99.0.0" not in capsys.readouterr().out  # an array is not the contract
    (ops / "advisories.json").write_text("{broken")
    doctor.run(project)
    assert "is fixed in 99.0.0" not in capsys.readouterr().out
