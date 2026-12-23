"""A running experiment needs a metric that its suite measures (#724)."""

import json

import pytest
from _entries import env  # noqa: F401
from dkify import config, evals, routine_evals
from test_evals import make_suite, row, write_experiment
from test_evals_cli import dk

pytestmark = pytest.mark.usefixtures("env")


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "app"
    make_suite(root, runner=True)
    (root / ".dk/config.toml").write_text('agents = ["claude"]\n')
    (tmp_path / "issues.json").write_text("[]")
    return root


def test_check_requires_a_declared_metric_only_while_running(project):
    write_experiment(project, "001-new", metric="latency")
    write_experiment(project, "002-old", metric="retired", state="failed", reason="too slow")
    write_experiment(project, "003-active", metric="cost_usd", state="running")
    assert dk(project, "check")[0] == 0
    write_experiment(project, "003-active", metric="latency", state="running")
    code, lines = dk(project, "check")
    assert code == 1
    assert "003-active" in json.dumps(lines) and "latency" in json.dumps(lines)
    assert dk(project, "check", "golden")[0] == 0


@pytest.mark.parametrize("metric", ["latency", "Accuracy", ["accuracy"]])
def test_invalid_metric_leaves_the_budget_for_a_declared_metric(project, tmp_path, monkeypatch, metric):
    config.set_value(project / ".dk/config.toml", "routines.budget.evals", 1)
    write_experiment(project, "001-bad", state="running", metric=metric, variant="bad", deadline="2099-01-01")
    write_experiment(project, "002-ok", state="running", metric="cost_usd", variant="ok", deadline="2099-01-01")
    calls = []

    def record(project, name, variant, *, budget_usd, run_prefix):
        calls.append((variant, budget_usd))
        return {"run": "fixture", "written": 0, "errors": [], "spent_usd": budget_usd}

    monkeypatch.setattr(routine_evals, "due", lambda *args, **kwargs: False)
    monkeypatch.setattr(evals, "run_suite", record)
    run = routine_evals.run_evals(project, "o/r", tmp_path)
    assert calls == [("ok", 1.0)]
    assert [f["cause"] for f in run.findings] == ["eval-check-001-bad"]
    assert "golden" in (tmp_path / "issues.json").read_text()


def test_undeclared_metric_with_existing_rows_is_reported_before_decision(project, tmp_path, monkeypatch):
    write_experiment(project, "001-bad", state="running", metric="unknown", variant="bad", deadline="2000-01-01")
    evals.append_rows(project, [row("c0", "bad", 0.9, run="exp-001-bad-r1")])
    monkeypatch.setattr(routine_evals, "decide", lambda *args: pytest.fail("invalid metric reached decision"))
    run = routine_evals.run_evals(project, "o/r", tmp_path, dry_run=True)
    assert [f["cause"] for f in run.findings] == ["eval-check-001-bad"]
    assert not any(a["kind"] == "pr.open" for a in run.actions)


def test_missing_suite_keeps_its_unavailable_status(project, tmp_path):
    write_experiment(project, "001-away", state="running", suite="absent")
    run = routine_evals.run_evals(project, "o/r", tmp_path, dry_run=True)
    assert {"name": "experiment:001-away", "status": "unavailable", "detail": "no-suite"} in run.sources
    assert not run.findings
