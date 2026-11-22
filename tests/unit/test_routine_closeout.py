"""dk#722 / feature 893: the closeout is a routine at the `file` ceiling, it begins at the tier it is given,
and one open run is the only one."""

from __future__ import annotations

import argparse
import json

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import intent_sweep, routine, routine_file, runlog, state
from dkify import routine_closeout as closeout


def test_commits_in_answers_for_a_named_ref_and_head_delegates_to_it(project):
    (project / "a.txt").write_text("a\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "main commit")
    main_sha = git(project, "rev-parse", "HEAD").strip()
    git(project, "switch", "-qc", "side")
    (project / "b.txt").write_text("b\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "side commit")
    side_sha = git(project, "rev-parse", "HEAD").strip()

    assert state.commits_in(project, "main", [side_sha, main_sha]) == {main_sha}
    assert state.commits_in(project, "main", [main_sha[:12]]) == {main_sha[:12]}
    assert state.commits_in_head(project, [side_sha, main_sha]) == {side_sha, main_sha}
    assert state.commits_in(project, "no-such-ref", [main_sha]) == set()


def test_closeout_is_registered_at_the_file_ceiling(project):
    assert routine.CEILINGS["closeout"] == "file"
    assert "closeout" in routine.RUNNERS
    assert routine.ceiling(project, "closeout") == "file"


def test_a_runner_begins_at_the_tier_it_is_given(project):
    seen: dict[str, str] = {}

    def work(run: routine.Run) -> None:
        seen["tier"] = run.tier

    run = routine_file.run_routine(project, "closeout", "o/r", work, tier="read")
    assert seen == {"tier": "read"}
    assert run.state == "finished"
    record = json.loads((routine.store(project) / "closeout" / f"{run.run_id}.json").read_text(encoding="utf-8"))
    assert record["tier"] == "read"


def test_a_tier_above_the_ceiling_is_refused(project):
    with pytest.raises(routine.RoutineError, match="above routine closeout"):
        routine.begin(project, "closeout", tier="sweep", repo="o/r")


def test_a_second_run_is_refused_while_one_is_open(project):
    routine.begin(project, "closeout", tier="read", repo="o/r")
    with pytest.raises(routine.RoutineError, match="already has an open run"):
        routine_file.run_routine(project, "closeout", "o/r", lambda run: None)


def test_an_unresolvable_origin_is_recorded_unavailable_and_exits_nonzero(project):
    run, items = closeout.run_closeout(project, "o/r", dry_run=True)
    assert run.state == "finished"
    assert run.sources == [{"name": "origin", "status": "unavailable", "detail": "default-branch-unknown"}]
    assert items == []
    assert closeout.exit_code(run, items) == 1


def test_each_item_is_one_finding_naming_its_proof_and_its_owner(project):
    run = routine.begin(project, "closeout", tier="read", dry_run=True, repo="o/r")
    items = [closeout.Item("row", "T004", "landed-but-unticked", "commit abc is in origin/main"),
             closeout.Item("worktree", "auth-race", "dirty", "3 files uncommitted")]
    closeout.record(run, items)
    assert [(f["cause"], f["class"]) for f in run.findings] == [("row-landed-but-unticked", "improve"),
                                                                ("worktree-dirty", "bug")]
    text = closeout.human(run, items)
    assert "commit abc is in origin/main" in text and "dkify stage close" in text
    assert "3 files uncommitted" in text and "a person" in text


def test_a_clean_run_exits_zero_and_an_unaccounted_unit_does_not(project):
    run = routine.begin(project, "closeout", tier="read", dry_run=True, repo="o/r")
    run.sources.append({"name": "origin", "status": "ok", "detail": "origin/main"})
    assert closeout.exit_code(run, []) == 0
    assert closeout.exit_code(run, [closeout.Item("ref", "leftover", "unnamed", "no feature names it")]) == 1


def test_cmd_runs_the_routine_at_the_read_tier_and_returns_its_code(project):
    args = argparse.Namespace(repo="o/r", source_dir=None, dry_run=True, tier=None)
    assert closeout.cmd(project, args) == 1
    records = sorted((routine.store(project) / "closeout" / "dry-run").glob("*.json"))
    record = json.loads(records[-1].read_text(encoding="utf-8"))
    assert record["routine"] == "closeout" and record["tier"] == "read" and record["state"] == "finished"


def _rows_estate(project) -> None:
    """origin/main plus four kinds of stray row: one merged, one stranded, one on a held branch, one over-ticked."""
    origin = project.parent / "origin.git"
    git(project.parent, "init", "-q", "--bare", "-b", "main", str(origin))
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(origin))
    merged = git(project, "rev-parse", "HEAD").strip()
    git(project, "push", "-q", "origin", "main")
    git(project, "remote", "set-head", "origin", "main")

    def commit_on(branch: str) -> str:
        git(project, "switch", "-qc", branch, "main")
        (project / f"{branch}.txt").write_text(branch)
        git(project, "add", "-A")
        git(project, "commit", "-qm", branch)
        sha = git(project, "rev-parse", "HEAD").strip()
        git(project, "switch", "-q", "main")
        return sha

    stranded = commit_on("throwaway")
    git(project, "branch", "-D", "throwaway")
    held = commit_on("keep")
    ahead = commit_on("ahead")
    spec = project / ".dk" / "specs" / "001-demo"
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text("## Phase 1 — Setup\n\n"
                                   "- [ ] T001 a\n- [ ] T002 b\n- [ ] T003 c\n- [x] T004 d\n- [x] T005 e\n")
    for task, outcome, commit in (("T001", "done", merged), ("T002", "done", stranded),
                                  ("T003", "done", held), ("T004", "done", ahead), ("T005", "merged", None)):
        runlog.record_attempt(project, feature="001-demo", task=task, outcome=outcome, commit=commit, attempt=1)


def test_rows_are_classified_against_the_default_branch_with_their_proofs(project):
    _rows_estate(project)
    items = closeout.rows(project, "main")
    assert [(item.unit, item.klass) for item in items] == [
        ("001-demo/T001", "landed-but-unticked"),
        ("001-demo/T002", "stranded"),
        ("001-demo/T003", "awaiting-ref"),
        ("001-demo/T004", "record-ahead-of-refs"),
    ]
    assert "origin/main" in items[0].proof
    assert "unreachable" in items[1].proof


def test_a_run_with_an_origin_records_it_and_exits_nonzero_for_unaccounted_rows(project):
    _rows_estate(project)
    run, items = closeout.run_closeout(project, "o/r", dry_run=True)
    assert run.sources[0]["status"] == "ok"
    assert len(items) == 4
    assert closeout.exit_code(run, items) == 1


def test_intent_changes_come_from_a_dry_derive_and_the_file_is_not_written(project, monkeypatch):
    path = project / ".dk" / "intents" / "002-demo.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('---\nid: "002"\nstatus: "in-progress"\n---\n\n# Intent: demo\n')
    before = path.read_bytes()
    seen: dict[str, bool] = {}

    def fake_sweep(project, dry_run=False):
        seen["dry_run"] = dry_run
        return intent_sweep.Report(dry_run=dry_run, sha="abc1234", date="2026-11-21", default_branch="origin/main",
                                   states=[intent_sweep.State(id="002", path=path, status="in-progress",
                                                              derived="complete",
                                                              evidence=["002-demo: 4/4 ticked; merged on origin/main"]),
                                           intent_sweep.State(id="003", path=path, status="ready",
                                                              derived="ready", evidence=[])])

    monkeypatch.setattr(closeout.intent_sweep, "sweep", fake_sweep)
    items = closeout.intents(project)
    assert seen == {"dry_run": True}
    assert [(item.unit, item.klass) for item in items] == [("002", "in-progress-to-complete")]
    assert "merged on origin/main" in items[0].proof
    assert path.read_bytes() == before
