"""dk#724: dk-routine-evals runs due suites inside its cap and decides running experiments by one PR."""

from __future__ import annotations

import json
import time
import tomllib
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from test_evals import make_suite, row, write_experiment
from dkify import config, evals, routine_evals


@pytest.fixture
def estate(project, tmp_path):
    """A project with the golden suite and a bare origin whose default branch holds it."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    make_suite(project, runner=True)
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "-M", "main")
    git(project, "remote", "add", "origin", str(origin))
    git(project, "push", "-q", "origin", "main")
    git(project, "remote", "set-head", "origin", "main")
    facts = tmp_path / "facts"
    facts.mkdir()
    (facts / "heads.json").write_text("[]")
    (facts / "issues.json").write_text("[]")
    return project, origin, facts


def commit_experiment(project: Path, name: str, **fields) -> None:
    write_experiment(project, name, **fields)
    git(project, "add", "-A")
    git(project, "commit", "-qm", f"experiment {name}")
    git(project, "push", "-q", "origin", "main")


def test_a_due_suite_runs_once_and_is_then_not_due(estate):
    project, _, facts = estate
    run = routine_evals.run_evals(project, "o/r", facts)
    assert any(s["name"] == "suite:golden" and "3 row(s)" in s["detail"] for s in run.sources)
    again = routine_evals.run_evals(project, "o/r", facts)
    assert any(s["name"] == "suite:golden" and s["detail"] == "not due" for s in again.sources)
    assert len(evals.read_rows(project)) == 3


def test_the_cap_stops_a_run(estate):
    project, _, facts = estate
    config.set_value(project / ".dk" / "config.toml", "routines.budget.evals", 0)
    run = routine_evals.run_evals(project, "o/r", facts)
    assert any(s["name"] == "suite:golden" and s["detail"] == "budget-cap" for s in run.sources)
    assert evals.read_rows(project) == []


def test_a_worse_experiment_is_failed_by_one_pr(estate):
    project, origin, facts = estate
    commit_experiment(project, "001-worse", state="running", variant="worse", reason="")
    run = routine_evals.run_evals(project, "o/r", facts)
    opened = json.loads((facts / "opened.json").read_text())
    assert len(opened) == 1 and opened[0]["head"].startswith("routine/evals-")
    assert "**failed**" in opened[0]["body"]
    branch = opened[0]["head"]
    text = git(origin, "show", f"{branch}:.dk/evals/experiments/001-worse.toml")
    assert tomllib.loads(text)["state"] == "failed"
    assert [a["kind"] for a in run.actions] == ["branch.push", "pr.open"]


def test_no_second_pr_while_one_is_open(estate):
    project, _, facts = estate
    commit_experiment(project, "001-worse", state="running", variant="worse", reason="")
    (facts / "heads.json").write_text(json.dumps(["routine/evals-earlier"]))
    run = routine_evals.run_evals(project, "o/r", facts)
    assert run.actions == [] and not (facts / "opened.json").exists()


def test_decide_graduates_past_the_margin_and_fails_at_the_deadline(project):
    make_suite(project)
    suite = evals.load_suite(project, "golden")
    base = [row(f"c{i}", "base", 0.8) for i in range(3)]
    better = [row(f"c{i}", "v2", 0.9, run="exp-001-v2-r2") for i in range(3)]
    exp = {"path": ".dk/evals/experiments/001-v2.toml", "variant": "v2", "metric": "accuracy", "margin": 0.05,
           "deadline": "2099-01-01"}
    assert routine_evals.decide(exp, suite, base + better, time.time())[0] == "graduated"
    assert routine_evals.decide({**exp, "margin": 0.5}, suite, base + better, time.time()) is None
    late = {**exp, "margin": 0.5, "deadline": "2000-01-01"}
    assert routine_evals.decide(late, suite, base + better, time.time())[0] == "failed"


def test_a_suite_that_fails_its_check_is_filed(estate):
    project, _, facts = estate
    (project / ".dk/evals/broken.toml").write_text('owner = "x"\n')
    routine_evals.run_evals(project, "o/r", facts)
    issues = json.loads((facts / "issues.json").read_text())
    assert any("eval-check-broken" in i["body"] for i in issues)


def test_a_graduated_variant_becomes_the_suite_baseline_in_the_same_pr(estate):
    project, origin, facts = estate
    evals.append_rows(project, [row(f"c{i}", "base", 0.5, run="r1", cost=0.4) for i in range(3)])
    commit_experiment(project, "001-better", state="running", variant="better", reason="", margin=0.1)
    routine_evals.run_evals(project, "o/r", facts)  # the runner scores 0.9 on "better": past the margin
    opened = json.loads((facts / "opened.json").read_text())
    branch = opened[0]["head"]
    assert tomllib.loads(git(origin, "show", f"{branch}:.dk/evals/experiments/001-better.toml"))["state"] == "graduated"
    assert tomllib.loads(git(origin, "show", f"{branch}:.dk/evals/golden.toml"))["baseline"] == "better"


def test_a_changed_repeat_is_decided_on_its_own_fresh_rows(project):
    make_suite(project)
    suite = evals.load_suite(project, "golden")
    base = [row(f"c{i}", "base", 0.8) for i in range(3)]
    stale = [row(f"c{i}", "v2", 0.1, run="exp-001-v2-r1") for i in range(3)]  # the failed first attempt
    exp = {"path": ".dk/evals/experiments/002-v2-again.toml", "variant": "v2", "metric": "accuracy", "margin": 0.05,
           "budget_usd": 5.0, "deadline": "2099-01-01"}
    assert routine_evals.decide(exp, suite, base + stale, time.time()) is None  # no rows of its own yet
    fresh = [row(f"c{i}", "v2", 0.9, run="exp-002-v2-again-r2") for i in range(3)]
    assert routine_evals.decide(exp, suite, base + stale + fresh, time.time())[0] == "graduated"


def test_an_inconclusive_experiment_fails_once_its_budget_is_spent(project):
    make_suite(project)
    suite = evals.load_suite(project, "golden")
    base = [row(f"c{i}", "base", 0.8, cost=0.4) for i in range(3)]
    same = [row(f"c{i}", "v2", 0.8, run="exp-001-v2-r1", cost=0.3) for i in range(3)]
    exp = {"path": ".dk/evals/experiments/001-v2.toml", "variant": "v2", "metric": "accuracy", "margin": 0.05,
           "budget_usd": 1.0, "deadline": "2099-01-01"}
    assert routine_evals.decide(exp, suite, base + same, time.time()) is None  # $0.90 of $1
    spent = [{**r, "metrics": {**r["metrics"], "cost_usd": 0.4}} for r in same]
    decision = routine_evals.decide(exp, suite, base + spent, time.time())
    assert decision[0] == "failed" and "budget" in decision[1]


@pytest.mark.parametrize("problem", ["one_pair", "missing", "flat", "nan", "infinite", "missing_guard"])
def test_graduation_needs_the_deciding_metric_and_guards_on_the_same_cases(project, problem):
    make_suite(project)
    suite = evals.load_suite(project, "golden")
    suite["metrics"]["latency"] = "lower"
    exp = {"path": "001-v.toml", "variant": "v", "metric": "latency", "margin": 0, "deadline": "2099-01-01"}
    rows = [row(f"c{i}", variant, score, run=run) for i in range(4)
            for variant, score, run in (("base", 0.7, "base"), ("v", 0.8, "exp-001-v-test"))]
    for r in rows:
        r["metrics"]["latency"] = 100 if r["variant"] == "base" else 90
    assert routine_evals.decide(exp, suite, rows, 0)[0] == "graduated"
    if problem == "missing_guard":
        del rows[1]["metrics"]["cost_usd"]  # still at min_cases, but a different cohort
    elif problem == "nan":
        rows[1]["metrics"]["cost_usd"] = float("nan")
    elif problem == "infinite":
        rows[1]["metrics"]["latency"] = -float("inf")
    else:
        for r in rows[1::2]:
            if problem == "flat":
                r["metrics"]["latency"] = 100
            elif problem == "missing" or r["case"] != "c0":
                del r["metrics"]["latency"]
    assert routine_evals.decide(exp, suite, rows, 0) is None
    expired = {**exp, "deadline": "2000-01-01"}
    assert routine_evals.decide(expired, suite, rows, time.time())[0] == "failed"


def test_deciding_margin_is_checked_before_display_rounding(project):
    make_suite(project)
    suite = evals.load_suite(project, "golden")
    exp = {"path": "001-v.toml", "variant": "v", "metric": "accuracy", "margin": 0.05, "deadline": "2099-01-01"}
    base = [row(f"c{i}", "base", 0.8) for i in range(3)]
    for score, promote in [(0.8499999, False), (0.85, True), (0.8500001, True)]:
        candidate = [row(f"c{i}", "v", score, run="exp-001-v-test") for i in range(3)]
        assert (routine_evals.decide(exp, suite, base + candidate, 0) is not None) == promote
