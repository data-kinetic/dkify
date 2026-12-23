"""dk#722: dk-routine-hygiene repairs a missing kind appendix by one PR, and files duplicate feature numbers and
intent shape problems once each without renaming anything."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import cli, intent, routine_hygiene as hygiene



def ops_intent(project: Path) -> Path:
    """A valid ops intent with its appendix cut off."""
    text = intent.frontmatter({"id": "007-ops", "title": "an ops change", "kind": "ops", "appetite": "one PR",
                               "status": "proposed", "created": "2026-11-19", "owner": "t"})
    body = intent.body_for("ops")
    cut = body.split("## Log (kind: ops)")[0]
    path = project / ".dk" / "intents" / "007-ops.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n" + cut, encoding="utf-8")
    return path


@pytest.fixture
def estate(project, tmp_path):
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    ops_intent(project)
    for name in ("555-a", "555-b", "556-c"):
        (project / ".dk" / "specs" / name).mkdir(parents=True, exist_ok=True)
        (project / ".dk" / "specs" / name / "spec.md").write_text("# x\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(origin))
    git(project, "push", "-q", "origin", "main")
    git(project, "remote", "set-head", "origin", "main")
    facts = tmp_path / "facts"
    facts.mkdir()
    (facts / "issues.json").write_text("[]")
    (facts / "heads.json").write_text("[]")
    return project, origin, facts


def test_the_appendix_text_is_the_templates(project):
    assert hygiene.appendix_text("ops").startswith("## Log (kind: ops)\n")
    assert hygiene.appendix_text("code") is None


def test_a_repaired_intent_passes_its_kind_rule(project):
    path = ops_intent(project)
    assert intent.rule_kind(intent.Document(path)) is not None
    assert hygiene.repair([path]) == [path]
    assert intent.rule_kind(intent.Document(path)) is None
    assert hygiene.repair([path]) == []  # already present: untouched


def test_one_pr_repairs_the_appendix_and_duplicates_are_filed_not_renamed(estate):
    project, origin, facts = estate
    run = hygiene.run_hygiene(project, "o/r", facts)
    kinds = [(a["kind"], a["outcome"]) for a in run.actions]
    assert kinds[:2] == [("branch.push", "done"), ("pr.open", "done")]
    [branch] = [b for b in git(origin, "for-each-ref", "--format=%(refname:strip=2)", "refs/heads").split()
                if b.startswith("routine/hygiene-")]
    shown = git(origin, "show", f"{branch}:.dk/intents/007-ops.md")
    assert "## Log (kind: ops)" in shown
    assert "## Log (kind: ops)" not in (project / ".dk/intents/007-ops.md").read_text()  # the checkout is untouched
    opened = json.loads((facts / "opened.json").read_text())
    assert [o["head"] for o in opened] == [branch] and opened[0]["base"] == "main"
    assert [f["cause"] for f in run.findings] == ["duplicate-feature-555"]
    assert sorted(p.name for p in (project / ".dk/specs").iterdir()) == ["555-a", "555-b", "556-c"]
    assert git(project, "worktree", "list").count("\n") == 1  # the scratch worktree is gone


def test_an_intent_a_live_lane_holds_is_left_alone(estate, monkeypatch):
    project, origin, facts = estate
    monkeypatch.setattr(hygiene, "held_paths", lambda p: {".dk/intents/007-ops.md"})
    run = hygiene.run_hygiene(project, "o/r", facts)
    assert not [a for a in run.actions if a["kind"] in ("branch.push", "pr.open")]
    assert any("held by a live lane" in s["detail"] for s in run.sources)


def test_held_paths_are_the_open_tasks_declared_files(project):
    from dkify import taskrun

    spec = project / ".dk" / "specs" / "001-x"
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text("# Tasks\n\n## Phase 1\n\n- [ ] T001 Do it — `.dk/intents/007-ops.md`\n")
    taskrun.current_dir(project).mkdir(parents=True, exist_ok=True)
    (taskrun.current_dir(project) / "T001.json").write_text(json.dumps({"task": "T001", "feature": "001-x"}))
    assert ".dk/intents/007-ops.md" in hygiene.held_paths(project)


def test_held_paths_read_a_task_open_in_another_worktree(estate, tmp_path):
    from dkify import taskrun

    project, _, _ = estate
    wt = tmp_path / "lane"
    git(project, "worktree", "add", "-q", "--detach", str(wt))
    spec = wt / ".dk" / "specs" / "001-x"
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text("# Tasks\n\n## Phase 1\n\n- [ ] T001 Do it — `.dk/intents/007-ops.md`\n")
    taskrun.current_dir(wt).mkdir(parents=True, exist_ok=True)
    (taskrun.current_dir(wt) / "T001.json").write_text(json.dumps({"task": "T001", "feature": "001-x"}))
    assert ".dk/intents/007-ops.md" in hygiene.held_paths(project)


def test_a_repo_other_than_origin_opens_nothing(estate):
    project, origin, facts = estate
    run = hygiene.run_hygiene(project, "someone/else", None)
    assert run.actions == []
    assert any(s["detail"] == "repo-mismatch" for s in run.sources)


def test_a_second_run_while_the_pr_is_open_writes_nothing(estate):
    project, _, facts = estate
    first = hygiene.run_hygiene(project, "o/r", facts)
    branch = first.actions[0]["target"]
    (facts / "heads.json").write_text(json.dumps([branch]))
    assert hygiene.run_hygiene(project, "o/r", facts).taken() == []


def test_a_dry_run_pushes_nothing(estate):
    project, origin, facts = estate
    run = hygiene.run_hygiene(project, "o/r", facts, dry_run=True)
    assert {a["outcome"] for a in run.actions} == {"would"}
    assert git(origin, "for-each-ref", "refs/heads").count("\n") == 1
    assert not (facts / "opened.json").exists()


def test_unread_open_prs_open_no_repair(estate):
    project, origin, facts = estate
    (facts / "heads.json").unlink()
    run = hygiene.run_hygiene(project, "o/r", facts)
    assert not [a for a in run.actions if a["kind"] in ("branch.push", "pr.open")]
    assert any(s["name"] == "open-prs" and s["status"] == "unavailable" for s in run.sources)


def test_unread_issues_file_nothing(estate):
    project, _, facts = estate
    (facts / "heads.json").write_text(json.dumps(["routine/hygiene-x"]))
    (facts / "issues.json").unlink()
    run = hygiene.run_hygiene(project, "o/r", facts)
    assert run.findings and run.taken() == []


def test_other_shape_errors_are_one_intent_shape_finding(project):
    bad = project / ".dk" / "intents" / "008-bad.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("no frontmatter at all\n")
    _, broken = hygiene.survey(project)
    assert broken and broken[0].startswith("008-bad.md: intent.")
    assert [f["cause"] for f in hygiene.findings(project, broken) if f["source"] != "health"] == ["intent-shape"]


def test_health_warnings_are_one_finding_per_section(project):
    (project / "docs").mkdir(exist_ok=True)
    (project / "docs" / "a.md").write_text("[gone](missing/file.md)\n")
    causes = [f["cause"] for f in hygiene.health_findings(project)]
    assert causes == ["health-docs"]


def test_the_cli_runs_hygiene(estate):
    project, _, facts = estate
    assert cli.main(["routine", "hygiene", "--repo", "o/r", "--from", str(facts), "--dry-run"]) == 0
