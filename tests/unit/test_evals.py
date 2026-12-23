"""dk#724: one eval record, a suite that cannot pass by default, a fixed comparison, and experiment history."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import evals

SUITE = """subject = {kind = "station", name = "judge"}
owner = "nick"
cases = "cases/golden"
metrics = {accuracy = "higher", cost_usd = "lower"}
primary = "accuracy"
baseline = "base"
max_regression = {accuracy = 0.05, cost_usd = 0.5}
min_cases = 3
cadence = "daily"
budget_usd = 1.0
"""

RUNNER = """import json, sys
case, variant = sys.argv[1], sys.argv[3]
score = json.load(open(case))["score"]
if variant == "worse":
    score -= 0.5
print("noise line")
print(json.dumps({"metrics": {"accuracy": score, "cost_usd": 0.4}, "pass": score >= 0.5,
                  "evidence": {"log": f"runs/{variant}/{case}"}}))
"""


def make_suite(project: Path, *, cases: int = 3, runner: bool = False, text: str = SUITE) -> Path:
    d = project / ".dk" / "evals"
    (d / "cases" / "golden").mkdir(parents=True, exist_ok=True)
    for i in range(cases):
        (d / "cases" / "golden" / f"c{i}.json").write_text(json.dumps({"score": 0.9}))
    if runner:
        (project / "runner.py").write_text(RUNNER)
        text += f'runner = ["{sys.executable}", "runner.py"]\n'
    (d / "golden.toml").write_text(text)
    return d


def row(case: str, variant: str, accuracy: float, run: str = "r1", cost: float = 0.1, ok: bool = True) -> dict:
    return {"suite": "golden", "run": run, "case": case, "subject": {"kind": "station", "name": "judge"},
            "variant": variant, "head": None, "metrics": {"accuracy": accuracy, "cost_usd": cost}, "pass": ok,
            "evidence": {"trace": f"t/{run}/{case}"}}


def test_a_complete_suite_passes_its_check(project):
    make_suite(project)
    assert evals.check_suite(project, evals.load_suite(project, "golden")) == []


def test_a_suite_that_cannot_fail_is_refused(project):
    make_suite(project, cases=1, text=SUITE.replace('owner = "nick"\n', "").replace('baseline = "base"\n', ""))
    problems = evals.check_suite(project, evals.load_suite(project, "golden"))
    assert "no owner" in problems and "no baseline" in problems
    assert any("fewer than min_cases 3" in p for p in problems)


def test_baseline_against_itself_is_inconclusive_with_no_delta(project):
    make_suite(project)
    rows = [row(f"c{i}", "base", 0.8) for i in range(3)]
    result = evals.compare(evals.load_suite(project, "golden"), rows, "base", "base")
    assert result["verdict"] == "inconclusive"
    assert all(m["delta"] == 0 for m in result["metrics"].values())


def test_a_variant_past_max_regression_is_worse(project):
    make_suite(project)
    rows = [row(f"c{i}", "base", 0.8) for i in range(3)] + [row(f"c{i}", "v2", 0.6, run="r2") for i in range(3)]
    result = evals.compare(evals.load_suite(project, "golden"), rows, "base", "v2")
    assert result["verdict"] == "worse" and result["metrics"]["accuracy"]["regressed"]


def test_better_needs_the_primary_to_improve_and_nothing_to_regress(project):
    make_suite(project)
    suite = evals.load_suite(project, "golden")
    base = [row(f"c{i}", "base", 0.8) for i in range(3)]
    better = [row(f"c{i}", "v2", 0.9, run="r2") for i in range(3)]
    assert evals.compare(suite, base + better, "base", "v2")["verdict"] == "better"
    pricier = [row(f"c{i}", "v3", 0.9, run="r3", cost=0.3) for i in range(3)]
    assert evals.compare(suite, base + pricier, "base", "v3")["verdict"] == "worse"


def test_a_verdict_needs_min_cases_measured_pairs_of_each_deciding_metric(project):
    make_suite(project)
    rows = [row(f"c{i}", "base", 0.8) for i in range(3)] + [row(f"c{i}", "v2", 0.9, run="r2") for i in range(3)]
    for r in rows:
        if r["case"] != "c0":
            del r["metrics"]["accuracy"]  # only one case measured the primary metric
    result = evals.compare(evals.load_suite(project, "golden"), rows, "base", "v2")
    assert result["verdict"] == "inconclusive" and "accuracy" in result["why"]


def test_too_few_paired_cases_is_inconclusive_even_when_worse(project):
    make_suite(project)
    rows = [row("c0", "base", 0.9), row("c0", "v2", 0.1, run="r2")]
    assert evals.compare(evals.load_suite(project, "golden"), rows, "base", "v2")["verdict"] == "inconclusive"


def test_rows_are_written_once_per_run_and_case_and_need_evidence(project):
    written, refused = evals.append_rows(project, [row("c0", "base", 0.8), row("c0", "base", 0.8)])
    assert len(written) == 1 and refused == []
    written, refused = evals.append_rows(project, [row("c0", "base", 0.8)])
    assert written == []
    bare = row("c1", "base", 0.8)
    bare["evidence"] = {}
    written, refused = evals.append_rows(project, [bare])
    assert written == [] and "no evidence" in refused[0][1]
    assert len(evals.read_rows(project)) == 1


def test_concurrent_writers_never_duplicate_a_row(project):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: evals.append_rows(project, [row(f"c{i}", "base", 0.8) for i in range(5)]), range(8)))
    assert len(evals.read_rows(project)) == 5


def test_evidence_is_redacted_before_it_is_written(project):
    leaky = row("c0", "base", 0.8)
    leaky["evidence"] = {"log": "api_key=sk-abcdefghijklmnop"}
    evals.append_rows(project, [leaky])
    assert "sk-abcdef" not in evals.results_path(project).read_text()


def test_run_writes_one_row_per_case_and_compares(project):
    make_suite(project, runner=True)
    base = evals.run_suite(project, "golden")
    assert base["written"] == 3 and base["errors"] == [] and base["mirror"] == "off"
    worse = evals.run_suite(project, "golden", "worse")
    assert worse["written"] == 3
    result = evals.compare(evals.load_suite(project, "golden"), evals.read_rows(project, suite="golden"), "base",
                           "worse")
    assert result["verdict"] == "worse" and result["flipped"] == ["c0", "c1", "c2"]


def test_run_stops_at_the_budget(project):
    make_suite(project, runner=True, text=SUITE.replace("budget_usd = 1.0", "budget_usd = 0.5"))
    summary = evals.run_suite(project, "golden")
    assert summary["written"] == 2 and len(summary["skipped"]) == 1  # 0.4 + 0.4 crosses 0.5


def test_a_missing_or_negative_cost_stops_the_run(project):
    for bad in ('"cost_usd": -1.0', '"other": 0.4'):
        make_suite(project, runner=True)
        text = (project / "runner.py").read_text().replace('"cost_usd": 0.4', bad)
        (project / "runner.py").write_text(text)
        summary = evals.run_suite(project, "golden")
        assert summary["written"] == 0 and len(summary["errors"]) == 1 and len(summary["skipped"]) == 2


def test_a_suite_with_no_runner_cannot_run(project):
    make_suite(project)
    with pytest.raises(evals.EvalError) as caught:
        evals.run_suite(project, "golden")
    assert caught.value.code == 2


def test_a_failing_mirror_never_fails_the_run(project):
    from dkify import config

    make_suite(project, runner=True)
    config.set_value(project / ".dk" / "config.toml", "evals.mirror", [sys.executable, "-c", "raise SystemExit(3)"])
    summary = evals.run_suite(project, "golden")
    assert summary["written"] == 3 and summary["mirror"] == "failed"


def write_experiment(project: Path, name: str, **fields) -> None:
    d = project / ".dk" / "evals" / "experiments"
    d.mkdir(parents=True, exist_ok=True)
    base = {"id": name.split("-")[0], "hypothesis": "a shorter judge prompt keeps accuracy",
            "evidence": "dk#724", "variant": "short-prompt", "suite": "golden", "metric": "accuracy",
            "margin": 0.02, "budget_usd": 5.0, "deadline": "2026-12-01", "state": "proposed"}
    base.update(fields)
    lines = [f"{k} = {json.dumps(v)}" for k, v in base.items() if k != "subject"]
    lines.append('subject = {kind = "%s", name = "%s"}' % tuple(fields.get("subject", ("station", "judge"))))
    (d / f"{name}.toml").write_text("\n".join(lines) + "\n")


def test_experiments_are_checked_and_mined(project):
    write_experiment(project, "001-short-prompt")
    write_experiment(project, "002-cheap-lane", state="failed", reason="accuracy fell 8%", variant="dk-fast",
                     hypothesis="the fast lane judges as well", subject=("lane", "dk-fast"))
    write_experiment(project, "003-no-reason", state="shelved")
    checks = {e["id"]: evals.check_experiment(e) for e in evals.experiments(project)}
    assert checks["001"] == [] and checks["002"] == []
    assert any("reason" in p for p in checks["003"])
    assert [e["id"] for e in evals.history(project, outcomes=["failed"])] == ["002"]
    assert [e["id"] for e in evals.history(project, subject="lane:dk-fast")] == ["002"]
    assert [e["id"] for e in evals.history(project, search="fast lane")] == ["002"]
