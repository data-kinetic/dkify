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


def _facts(tmp_path, heads=()):
    facts = tmp_path / "facts"
    facts.mkdir(exist_ok=True)
    (facts / "heads.json").write_text(json.dumps(list(heads)))
    (facts / "issues.json").write_text("[]")
    (facts / "open-issues.json").write_text("[]")
    return facts


def test_an_unresolvable_origin_is_recorded_unavailable_and_exits_nonzero(project, tmp_path):
    run, items = closeout.run_closeout(project, "o/r", _facts(tmp_path), dry_run=True)
    assert run.state == "finished"
    assert run.sources == [{"name": "origin", "status": "unavailable", "detail": "default-branch-unknown"},
                           {"name": "open-prs", "status": "ok", "detail": "0 open"},
                           {"name": "open-issues", "status": "ok", "detail": "0 open"}]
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


def test_cmd_runs_the_routine_at_the_read_tier_and_returns_its_code(project, tmp_path):
    args = argparse.Namespace(repo="o/r", source_dir=str(_facts(tmp_path)), dry_run=True, tier=None)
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


def test_a_run_with_an_origin_records_it_and_exits_nonzero_for_unaccounted_rows(project, tmp_path):
    _rows_estate(project)
    run, items = closeout.run_closeout(project, "o/r", _facts(tmp_path), dry_run=True)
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


def _refs_estate(project, tmp_path):
    """origin with four branches: merged, held by a PR, held by a worktree (dirty), and unmerged."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(origin))
    for name in ("merged", "openpr", "wt", "unmerged"):
        git(project, "switch", "-qc", name, "main")
        (project / f"{name}.txt").write_text(name)
        git(project, "add", "-A")
        git(project, "commit", "-qm", name)
        if name != "unmerged":
            git(project, "switch", "-q", "main")
            git(project, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)
    git(project, "switch", "-q", "main")
    git(project, "push", "-q", "origin", "--all")
    git(project, "remote", "set-head", "origin", "main")
    wt = tmp_path / "wt"
    git(project, "worktree", "add", "-q", str(wt), "wt")
    (wt / "dirty.txt").write_text("x\n")
    return _facts(tmp_path, ["openpr"]), wt, origin


def test_refs_and_a_dirty_worktree_are_classified_and_nothing_is_deleted(project, tmp_path):
    facts, wt, origin = _refs_estate(project, tmp_path)
    items = closeout.refs(project, "main", {"openpr"})
    assert {item.unit: item.klass for item in items if item.kind == "ref"} == {
        "merged": "sweepable", "openpr": "open-pr", "wt": "worktree", "unmerged": "unnamed"}
    assert [item.klass for item in items if item.kind == "worktree"] == ["dirty"]
    assert "no intent or feature names it" in items[-1].proof
    assert set(git(origin, "for-each-ref", "--format=%(refname:strip=2)", "refs/heads").split()) == {
        "main", "merged", "openpr", "wt", "unmerged"}
    assert (wt / "dirty.txt").exists()


def test_a_run_reads_open_prs_from_the_fixture_and_records_both_sources(project, tmp_path):
    facts, wt, _origin = _refs_estate(project, tmp_path)
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    statuses = {source["name"]: source["status"] for source in run.sources}
    assert statuses["origin"] == statuses["open-prs"] == statuses["open-issues"] == "ok"
    assert {item.unit: item.klass for item in items if item.kind == "ref"}["openpr"] == "open-pr"
    assert (wt / "dirty.txt").exists()


def test_an_unreadable_pr_source_is_named_and_no_branch_is_classified(project, tmp_path):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    (facts / "heads.json").unlink()
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert {source["name"]: source["status"] for source in run.sources}["open-prs"] == "unavailable"
    assert [item for item in items if item.kind == "ref"] == []
    assert closeout.exit_code(run, items) == 1


def test_the_read_tier_records_findings_and_files_nothing(project, tmp_path):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    (facts / "issues.json").write_text("[]")
    run, items = closeout.run_closeout(project, "o/r", facts)
    assert [action for action in run.actions if action["outcome"] == "done"] == []
    assert {action["reason"] for action in run.actions if action["kind"].startswith("issue.")} == {"tier"}
    assert json.loads((facts / "issues.json").read_text()) == []
    assert run.findings


def test_the_file_tier_creates_one_marked_issue_per_cause_and_a_second_run_writes_nothing(project, tmp_path):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    (facts / "issues.json").write_text("[]")
    first, items = closeout.run_closeout(project, "o/r", facts, tier="file")
    created = [action for action in first.actions if action["kind"] == "issue.create"]
    assert [action["cause"] for action in created] == ["ref-unnamed", "worktree-dirty"]
    issues = json.loads((facts / "issues.json").read_text())
    assert len(issues) == 2 and "<!-- dk-routine:closeout:worktree-dirty -->" in issues[1]["body"]
    second, _ = closeout.run_closeout(project, "o/r", facts, tier="file")
    assert [action for action in second.actions if action["kind"] == "issue.create"] == []


def test_an_open_issue_no_intent_or_feature_names_is_the_only_one_reported(project, tmp_path):
    facts = _facts(tmp_path)
    (facts / "open-issues.json").write_text(json.dumps([
        {"number": 7, "title": "named work", "body": ""},
        {"number": 9, "title": "orphan work", "body": ""},
        {"number": 11, "title": "already tracked", "body": "<!-- dk-routine:closeout:worktree-dirty -->"}]))
    root = project / ".dk" / "intents"
    root.mkdir(parents=True, exist_ok=True)
    (root / "007-x.md").write_text("Source: https://github.com/o/r/issues/7\n")
    items, total = closeout.open_issues(project, routine_file.GitHub(project, "o/r", facts))
    assert total == 3
    assert [(item.unit, item.klass) for item in items] == [("#9", "unnamed")]
    assert "orphan work" in items[0].proof


def test_an_unreadable_open_issue_source_is_named_and_no_issue_is_reported(project, tmp_path):
    facts = _facts(tmp_path)
    (facts / "open-issues.json").unlink()
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert {source["name"]: source["status"] for source in run.sources}["open-issues"] == "unavailable"
    assert [item for item in items if item.kind == "issue"] == []
    assert closeout.exit_code(run, items) == 1


A = "sha256:" + "a" * 64
B = "sha256:" + "b" * 64


def _pins_estate(project, tmp_path, images, commit=None):
    facts = _facts(tmp_path)
    origin = tmp_path / "pins-origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(origin))
    git(project, "push", "-q", "origin", "main")
    git(project, "remote", "set-head", "origin", "main")
    head = git(project, "rev-parse", "HEAD").strip()
    prd = project / "k8s" / "overlays" / "prd" / "kustomization.yaml"
    prd.parent.mkdir(parents=True, exist_ok=True)
    prd.write_text(f"images:\n  - name: ghcr.io/o/a\n    digest: {A}\n"
                   f"  - name: ghcr.io/o/b\n    digest: {B}\n")
    (facts / "verdict.json").write_text(json.dumps({"images": images, "commit": commit or head}))
    return facts


def test_a_declared_pin_the_verdict_does_not_name_is_reported(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {"a": f"ghcr.io/o/a@{A}"})
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    assert {source["name"]: source["status"] for source in run.sources}["verdict"] == "ok"
    pins = [item for item in items if item.kind == "pin"]
    assert [(item.unit, item.klass) for item in pins] == [("ghcr.io/o/b", "ungraded")]
    assert B[:19] in pins[0].proof


def test_a_pin_every_verdict_image_names_is_accounted_for(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {"a": f"ghcr.io/o/a@{A}", "b": f"ghcr.io/o/b@{B}"})
    _run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    assert [item for item in items if item.kind == "pin"] == []


def test_without_the_flag_the_verdict_is_not_read(project, tmp_path):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    run, _items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert "verdict" not in {source["name"] for source in run.sources}


def test_an_unreadable_verdict_is_named_and_exits_nonzero(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {})
    (facts / "verdict.json").unlink()
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    assert {source["name"]: source["status"] for source in run.sources}["verdict"] == "unavailable"
    assert [item for item in items if item.kind == "pin"] == []
    assert closeout.exit_code(run, items) == 1


def test_the_routine_parser_accepts_the_verdict_flag():
    from dkify import cli

    args = cli.build_parser().parse_args(["routine", "closeout", "--verdict"])
    assert args.action == "closeout" and args.verdict is True


def test_the_command_file_is_a_valid_skill_and_closeout_is_registered():
    from pathlib import Path
    import re

    from dkify import cli
    from dkify.render import split_frontmatter

    path = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands" / "dk-routine-closeout.md"
    text = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(text)
    assert meta["name"] == "dk-routine-closeout"
    assert "twice weekly" in meta["description"]
    headings = re.findall(r"^## (.+)$", body, re.M)
    assert headings[-1].strip().lower() == "user input" and body.rstrip().endswith("$ARGUMENTS")
    assert "{{" not in text
    routine_parser = cli.build_parser()._subparsers._group_actions[0].choices["routine"]
    actions = next(action for action in routine_parser._actions if getattr(action, "choices", None))
    assert "closeout" in actions.choices
    assert "closeout" in routine.RUNNERS


def test_origin_is_fetched_before_a_branch_is_classified(project, tmp_path):
    facts, _wt, origin = _refs_estate(project, tmp_path)
    git(origin, "branch", "-D", "merged")  # the remote moved; the local tracking ref is now stale
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert {s["name"]: s["status"] for s in run.sources}["origin"] == "ok"
    assert "merged" not in {item.unit for item in items if item.kind == "ref"}


def test_a_failed_fetch_is_unavailable_and_classifies_no_branch(project, tmp_path):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    git(project, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert {s["name"]: s["status"] for s in run.sources}["origin"] == "unavailable"
    assert run.sources[0]["detail"] == "git-fetch-failed"
    assert [item for item in items if item.kind == "ref"] == []
    assert closeout.exit_code(run, items) == 1


def test_a_verdict_from_a_non_ancestor_commit_is_unavailable(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {})
    git(project, "switch", "-qc", "side")
    (project / "side.txt").write_text("side\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "side")
    side = git(project, "rev-parse", "HEAD").strip()
    git(project, "switch", "-q", "main")
    (facts / "verdict.json").write_text(json.dumps({"images": {}, "commit": side}))

    run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)

    source = {s["name"]: s for s in run.sources}["verdict"]
    assert source["status"] == "unavailable" and source["detail"].startswith("verdict-commit-not-an-ancestor")
    assert [item for item in items if item.kind == "pin"] == []
    assert closeout.exit_code(run, items) == 1


def test_a_verdict_without_a_commit_is_unavailable(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {})
    (facts / "verdict.json").write_text(json.dumps({"images": {}}))
    run, _items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    assert {s["name"]: s for s in run.sources}["verdict"]["detail"] == "verdict-commit-unknown"


def test_a_pin_is_compared_with_its_own_component(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {"b": f"ghcr.io/o/a@{A}"})
    _run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    pins = {item.unit: item.klass for item in items if item.kind == "pin"}
    assert pins == {"ghcr.io/o/a": "ungraded", "ghcr.io/o/b": "ungraded"}


def test_an_at_risk_unit_is_recorded_once(project, tmp_path):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    run, _items = closeout.run_closeout(project, "o/r", facts, dry_run=True)
    causes = [finding["cause"] for finding in run.findings]
    assert causes.count("worktree-dirty") == 1
    assert causes.count("ref-unnamed") == 1


def test_a_rewritten_image_is_accounted_under_its_component(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {"api": f"ghcr.io/o/backend@{A}"})
    prd = project / "k8s" / "overlays" / "prd" / "kustomization.yaml"
    prd.write_text(f"images:\n  - name: api\n    newName: ghcr.io/o/backend\n    digest: {A}\n")
    _run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    assert [item for item in items if item.kind == "pin"] == []


def test_a_proved_default_branch_runs_the_ref_derived_intent_sweep(project, tmp_path, monkeypatch):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    calls = []
    monkeypatch.setattr(closeout, "intents", lambda p: calls.append(p) or [])
    closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert calls == [project]


def test_a_failed_fetch_skips_the_ref_derived_intent_sweep(project, tmp_path, monkeypatch):
    facts, _wt, _origin = _refs_estate(project, tmp_path)
    git(project, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    calls = []
    monkeypatch.setattr(closeout, "intents", lambda p: calls.append(p) or [])
    closeout.run_closeout(project, "o/r", facts, dry_run=True)
    assert calls == []


def test_a_renamed_source_image_is_accounted_through_the_app_declaration(project, tmp_path):
    facts = _pins_estate(project, tmp_path, {"backend": f"ghcr.io/o/backend@{A}"})
    (project / ".dk").mkdir(exist_ok=True)
    (project / ".dk" / "app.toml").write_text('[images]\nbackend = "ghcr.io/o/backend"\n')
    prd = project / "k8s" / "overlays" / "prd" / "kustomization.yaml"
    prd.write_text(f"images:\n  - name: ghcr.io/o/legacy\n    newName: ghcr.io/o/backend\n    digest: {A}\n")
    _run, items = closeout.run_closeout(project, "o/r", facts, dry_run=True, verdict=True)
    assert [item for item in items if item.kind == "pin"] == []
