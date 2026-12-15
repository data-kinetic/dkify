"""dk#724: a routine may reuse the history only while the underlying results are unchanged."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from _entries import env  # noqa: F401
from dkify import evals, routine_evals
from test_evals import make_suite, row, write_experiment

pytestmark = pytest.mark.usefixtures("env")
NOW = 1735689600  # 2025-01-01T00:00:00Z


def test_unchanged_history_is_read_once_and_keeps_suites_separate(tmp_path):
    project = tmp_path / "app"
    suites = make_suite(project, runner=True)
    (suites / "second.toml").write_text((suites / "golden.toml").read_text())
    for number, suite in enumerate(("golden", "second")):
        write_experiment(project, f"00{number}-trial", suite=suite, variant="trial", state="running",
                         deadline="2099-01-01")
    # Only golden has a recent baseline. The other suite has a row with golden's experiment prefix.
    rows = [{**row("c0", "base", 0.8), "ts": "2025-01-01T00:00:00Z"},
            {**row("c0", "trial", 0.8, run="exp-000-trial-r"), "suite": "second", "ts": "2025-01-01T00:00:00Z"}]
    evals.append_rows(project, rows)
    (tmp_path / "issues.json").write_text("[]")
    with patch.object(evals, "read_rows", wraps=evals.read_rows) as read:
        run = routine_evals.run_evals(project, "o/r", tmp_path, dry_run=True, now=NOW)
        # A second invocation must take its own snapshot, even with no file changes.
        assert read.call_count == 1
        again = routine_evals.run_evals(project, "o/r", tmp_path, dry_run=True, now=NOW)
        assert read.call_count == 2
        assert again.sources == run.sources
    details = {s["name"]: s["detail"] for s in run.sources}
    assert details["budget"] == f"${routine_evals.cap(project, 'evals') - 0.2:.2f} left today"
    assert details["suite:golden"] == "not due"
    for label in ("suite:second", "experiment:000-trial", "experiment:001-trial"):
        assert details[label].startswith("would run")


def test_decision_sees_rows_created_and_appended_during_run(tmp_path, monkeypatch):
    project = tmp_path / "app"
    make_suite(project, runner=True)
    write_experiment(project, "001-trial", variant="trial", state="running", deadline="2099-01-01")
    (tmp_path / "issues.json").write_text("[]")

    def write_results(project, name, variant, *, budget_usd, run_prefix):
        rows = [row(f"c{i}", variant or "base", 0.9 if variant else 0.8, run=(run_prefix or "") + "run")
                for i in range(3)]
        written, refused = evals.append_rows(project, rows)
        return {"run": rows[0]["run"], "written": len(written), "errors": refused, "spent_usd": 0.3}

    monkeypatch.setattr(evals, "run_suite", write_results)
    with patch.object(routine_evals, "open_pr") as propose:
        run = routine_evals.run_evals(project, "o/r", tmp_path, now=NOW)
    assert any(s["name"] == "experiment:001-trial" and s["detail"] == "graduated" for s in run.sources)
    propose.assert_called_once()


def test_history_refreshes_on_replacement_and_never_hides_read_errors(tmp_path):
    project = tmp_path / "app"
    history = routine_evals._History(project)
    evals.append_rows(project, [row("c0", "base", 0.8)])
    assert history.read("golden")[0]["case"] == "c0"
    evals.append_rows(project, [row("c2", "base", 0.9)])
    assert [r["case"] for r in history.read("golden")] == ["c0", "c2"]
    path = evals.results_path(project)
    replacement = path.with_suffix(".new")
    replacement.write_bytes(path.read_bytes().replace(b"c0", b"c1"))
    replacement.replace(path)
    with (
        patch.object(evals, "read_rows", side_effect=PermissionError("unreadable")),
        pytest.raises(PermissionError, match="unreadable"),
    ):
        history.read("golden")
    assert history.read("golden")[0]["case"] == "c1"
    path.unlink()
    assert history.read("golden") == []
