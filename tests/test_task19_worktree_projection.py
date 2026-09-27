"""Worktree imports project the canonical receipt to the disk index. [NOLOG]"""

import json

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger, Run
from dkify.pipeline.implement import _mirror_attempt
from dkify.store.db import open_store


def _disk_rows(ledger):
    return [json.loads(line) for line in ledger.index_path.read_text().splitlines()]


def test_worktree_runs_reach_index_jsonl(tmp_path):
    from dkify.pipeline.implement import _import_worktree_run

    root, worktree = tmp_path / "root", tmp_path / "worktree"
    main, worker = Ledger(root), Ledger(worktree)
    main.save(Run("existing", "dk-plan", outcome="done"), export=False)
    worker.save(Run("superseded", "dk-implement", kind="worker", outcome="model_error",
                    feature="001-x", task_id="T001"), export=False)
    worker.save(Run("reviewer", "dk-implement", kind="worker", parent_run_id="superseded",
                    outcome="done", feature="001-x", task_id="T001"), export=False)
    _mirror_attempt(root, worktree, worker.load("superseded"))
    assert {row["run_id"] for row in _disk_rows(main)} == {"existing", "superseded", "reviewer"}
    assert main.load("superseded")["worktree"] == str(worktree)
    assert json.loads(main.run_path("superseded").read_text()) == main.load("superseded")

    worker.save(Run("final", "dk-implement", kind="worker", outcome="done",
                    feature="001-x", task_id="T001"), export=False)
    _import_worktree_run(main, worker.load("final"), source="implement-worktree")
    _import_worktree_run(main, worker.load("final"), source="implement-worktree")
    rows = _disk_rows(main)
    assert len(rows) == len({row["run_id"] for row in rows}) == 4
    canonical = main.load("final")
    assert json.loads(main.run_path("final").read_text()) == canonical
    assert next(row for row in rows if row["run_id"] == "final")["outcome"] == canonical["outcome"]

    # A conflicting reimport may update the outcome, but immutable SQLite columns
    # win over contradictory incoming detail in every exported projection.
    changed = {**canonical, "command": "dk-plan", "feature": "wrong",
               "outcome": "conflict", "error": "merge failed"}
    _import_worktree_run(main, changed, source="implement-merge")
    assert main.load("final")["outcome"] == "conflict"
    assert main.load("final")["command"] == "dk-implement"
    assert main.load("final")["feature"] == "001-x"
    assert json.loads(main.run_path("final").read_text()) == main.load("final")
    final_index = next(row for row in _disk_rows(main) if row["run_id"] == "final")
    assert (final_index["command"], final_index["feature"], final_index["outcome"]) == (
        "dk-implement", "001-x", "conflict")
    with open_store(root) as con:
        sources = {row["run_id"]: row["source"] for row in con.execute("SELECT run_id, source FROM runs")}
    assert sources["superseded"] == "implement-worktree"
    assert sources["reviewer"] == "implement-worktree-child"


def test_failed_projection_keeps_sqlite_receipt_until_repair(tmp_path, monkeypatch, capsys):
    from dkify.pipeline.implement import _import_worktree_run

    ledger = Ledger(tmp_path)
    def fail(*args):
        raise OSError("projection unavailable")
    monkeypatch.setattr(ledger, "_index", fail)
    _import_worktree_run(ledger, Run("imported", "dk-implement", outcome="done").to_dict(),
                         source="implement-worktree")
    assert ledger.load("imported")["outcome"] == "done"
    assert not ledger.index_path.exists()
    assert "SQLite saved" in capsys.readouterr().err
    monkeypatch.undo()
    ledger.repair_projections(apply=True)
    assert _disk_rows(ledger)[0]["run_id"] == "imported"


@pytest.mark.parametrize("branch,candidates,override,expected", [
    ("feature/002-b", ("001-a", "002-b"), None, "002-b"),
    ("main", ("001-a",), None, "001-a"),
    ("main", ("001-a", "002-b"), "001-a", "001-a"),
])
def test_graph_adopt_infers_the_feature(tmp_path, monkeypatch, branch, candidates, override, expected):
    from dkify.pipeline import gitops, refinement

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".dk").mkdir()
    for candidate in candidates:
        spec = tmp_path / ".dk/specs" / candidate
        spec.mkdir(parents=True)
        (spec / "tasks.md").write_text("- [ ] T001 task\n")
    monkeypatch.setattr(gitops, "current_branch", lambda root: branch)
    seen = []
    monkeypatch.setattr(refinement, "certify_refinement", lambda root, feature, **kw: seen.append(feature) or "receipt")
    args = ["graph", "adopt"] + (["--feature", override] if override else [])
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert seen == [expected]


def test_graph_adopt_refuses_ambiguous_feature(tmp_path, monkeypatch):
    from dkify.pipeline import gitops, refinement

    monkeypatch.chdir(tmp_path)
    for name in ("001-a", "002-b"):
        spec = tmp_path / ".dk/specs" / name
        spec.mkdir(parents=True)
        (spec / "tasks.md").write_text("- [ ] T001 task\n")
    monkeypatch.setattr(gitops, "current_branch", lambda root: "main")
    monkeypatch.setattr(refinement, "certify_refinement", lambda *a, **kw: pytest.fail("ambiguous feature adopted"))
    result = CliRunner().invoke(app, ["graph", "adopt"])
    assert result.exit_code == 1
    assert "Cannot tell which feature" in result.output


def test_graph_adopt_refuses_absent_feature(tmp_path, monkeypatch):
    from dkify.pipeline import gitops

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".dk/specs").mkdir(parents=True)
    monkeypatch.setattr(gitops, "current_branch", lambda root: "main")
    result = CliRunner().invoke(app, ["graph", "adopt"])
    assert result.exit_code == 1
    assert "candidates: none" in result.output
