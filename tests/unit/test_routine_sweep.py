"""dk#722: dk-routine-sweep deletes a remote branch only on git's own ancestor proof and when nothing holds it."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import routine_sweep as sweep


def remote(repo: Path) -> set[str]:
    return set(git(repo, "for-each-ref", "--format=%(refname:strip=2)", "refs/heads").split())


@pytest.fixture
def estate(project, tmp_path):
    """origin (bare) with: merged, merged-held-by-pr, merged-in-worktree, gh-readonly-queue/main/pr-9, unmerged."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(origin))
    for name in ("merged", "merged-held-by-pr", "merged-in-worktree", "gh-readonly-queue/main/pr-9", "unmerged"):
        git(project, "switch", "-qc", name, "main")
        (project / f"{name.replace('/', '-')}.txt").write_text(name)
        git(project, "add", "-A")
        git(project, "commit", "-qm", name)
        if name != "unmerged":
            git(project, "switch", "-q", "main")
            git(project, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)
    git(project, "switch", "-q", "main")
    git(project, "push", "-q", "origin", "--all")
    git(project, "remote", "set-head", "origin", "main")
    git(project, "worktree", "add", "-q", str(tmp_path / "wt"), "merged-in-worktree")
    facts = tmp_path / "facts"
    facts.mkdir()
    (facts / "heads.json").write_text(json.dumps(["merged-held-by-pr"]))
    return project, origin, facts


def test_only_contained_unheld_branches_are_deleted_and_a_second_run_does_nothing(estate):
    project, origin, facts = estate
    run = sweep.run_sweep(project, "o/r", facts)
    assert [(a["kind"], a["target"], a["outcome"]) for a in run.actions] == [("ref.delete", "merged", "done")]
    assert remote(origin) == {"main", "merged-held-by-pr", "merged-in-worktree", "gh-readonly-queue/main/pr-9",
                              "unmerged"}
    assert sweep.run_sweep(project, "o/r", facts).taken() == []


def test_why_each_kept_branch_is_kept(estate):
    project, _, _ = estate
    _, kept = sweep.candidates(project, "main", {"merged-held-by-pr"})
    assert kept == {"main": "default", "merged-held-by-pr": "open-pr", "merged-in-worktree": "worktree",
                    "gh-readonly-queue/main/pr-9": "merge-queue", "unmerged": "not-contained"}


def test_without_an_answer_about_open_prs_nothing_is_deleted(estate):
    project, origin, facts = estate
    (facts / "heads.json").unlink()
    run = sweep.run_sweep(project, "o/r", facts)
    assert run.actions == [] and {s["name"]: s["status"] for s in run.sources}["open-prs"] == "unavailable"
    assert [f["class"] for f in run.findings] == ["unknown"] and "merged" in remote(origin)


def test_a_dry_run_deletes_nothing(estate):
    project, origin, facts = estate
    run = sweep.run_sweep(project, "o/r", facts, dry_run=True)
    assert [a["outcome"] for a in run.actions] == ["would"] and "merged" in remote(origin)


def test_a_dead_worktree_is_pruned(estate, tmp_path):
    project, _, facts = estate
    subprocess.run(["rm", "-rf", str(tmp_path / "wt")], check=True)
    run = sweep.run_sweep(project, "o/r", facts)
    assert ("worktree.prune", "done") in [(a["kind"], a["outcome"]) for a in run.actions]


def test_an_unfetchable_origin_deletes_nothing(estate, tmp_path):
    project, origin, facts = estate
    origin.rename(tmp_path / "gone.git")
    run = sweep.run_sweep(project, "o/r", facts)
    assert run.actions == [] and [f["cause"] for f in run.findings] == ["source-unavailable-origin"]


def test_an_unknown_default_branch_deletes_nothing(estate):
    project, origin, facts = estate
    git(project, "remote", "set-head", "origin", "--delete")
    git(project, "config", "remote.origin.followRemoteHEAD", "never")  # git >= 2.48 would restore it on fetch
    run = sweep.run_sweep(project, "o/r", facts)
    assert run.actions == [] and "merged" in remote(origin)
    assert {s["name"]: s["detail"] for s in run.sources}["origin"] == "default-branch-unknown"


def test_another_repository_than_origin_deletes_nothing(estate):
    project, origin, _ = estate
    run = sweep.run_sweep(project, "someone/else", None)
    assert run.actions == [] and "merged" in remote(origin)
    assert {s["name"]: s["detail"] for s in run.sources}["origin"] == "repo-mismatch"


def test_a_tip_that_moved_after_the_proof_is_not_deleted(estate, monkeypatch):
    project, origin, facts = estate
    monkeypatch.setattr(sweep, "tip", lambda project, branch: "0" * 40)  # a lease on a tip origin no longer has
    run = sweep.run_sweep(project, "o/r", facts)
    assert [(a["target"], a["outcome"]) for a in run.actions] == [("merged", "failed")] and "merged" in remote(origin)


def test_an_unanswered_open_pr_source_is_filed_once(estate):
    project, origin, facts = estate
    (facts / "heads.json").unlink()
    (facts / "issues.json").write_text("[]")
    first = sweep.run_sweep(project, "o/r", facts)
    assert [(a["kind"], a["cause"]) for a in first.taken()] == [("issue.create", "source-unavailable-open-prs")]
    assert "merged" in remote(origin)
    assert sweep.run_sweep(project, "o/r", facts).taken() == []
