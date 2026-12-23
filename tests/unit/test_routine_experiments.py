"""dk#724: dk-routine-experiments proposes only from named evidence, refuses repeats, and keeps to its cap."""

from __future__ import annotations

import json
import tomllib

from _entries import env, git, project  # noqa: F401
from test_evals import make_suite
from test_routine_evals import commit_experiment, estate  # noqa: F401
from dkify import evals, routine_experiments


def proposal(**fields) -> dict:
    base = {"hypothesis": "the fast lane judges as well", "evidence": "dk#724 and run 20261119-abc",
            "subject": {"kind": "lane", "name": "dk-fast"}, "variant": "dk-fast", "suite": "golden",
            "metric": "accuracy", "margin": 0.02, "budget_usd": 5, "deadline": "2026-12-31"}
    base.update(fields)
    return base


def test_proposals_with_evidence_are_opened_as_one_pr(estate):
    project, origin, facts = estate
    (facts / "proposals.json").write_text(json.dumps([proposal(), proposal(evidence="it feels slow")]))
    run = routine_experiments.run_experiments(project, "o/r", facts)
    refused = [a for a in run.actions if a["outcome"] == "refused"]
    assert [a["reason"] for a in refused] == ["no-named-evidence"]
    opened = json.loads((facts / "opened.json").read_text())
    assert len(opened) == 1
    text = git(origin, "show", f"{opened[0]['head']}:.dk/evals/experiments/001-the-fast-lane-judges-as-well.toml")
    exp = tomllib.loads(text)
    assert exp["state"] == "proposed" and exp["subject"] == {"kind": "lane", "name": "dk-fast"}
    assert evals.check_experiment(exp) == []


def test_a_failed_experiment_is_not_repeated_without_a_change(estate):
    project, _, facts = estate
    commit_experiment(project, "001-cheap-lane", state="failed", reason="accuracy fell", variant="dk-fast",
                      subject=("lane", "dk-fast"))
    accepted, refused = routine_experiments.screen(project, [proposal()], 50)
    assert accepted == [] and refused[0][1] == "repeats-a-failed-experiment-without-a-change"
    accepted, refused = routine_experiments.screen(project, [proposal(change="judge prompt v2")], 50)
    assert len(accepted) == 1 and accepted[0]["id"] == "002"


def test_the_experiments_cap_refuses_the_excess(project):
    make_suite(project)
    accepted, refused = routine_experiments.screen(
        project, [proposal(), proposal(variant="dk-mid", subject={"kind": "lane", "name": "dk-mid"})], 7)
    assert len(accepted) == 1 and refused[0][1] == "budget-cap"


def test_a_proposal_with_a_bad_budget_is_refused_not_a_crash(project):
    make_suite(project)
    bad = [proposal(budget_usd="lots"), proposal(budget_usd=-5), proposal(budget_usd=float("inf"))]
    accepted, refused = routine_experiments.screen(project, bad, 50)
    assert accepted == [] and all("budget_usd" in why for _, why in refused) and len(refused) == 3


def test_the_cap_counts_what_was_already_proposed_today(estate):
    project, _, _ = estate
    commit_experiment(project, "001-earlier", variant="dk-mid", subject=("lane", "dk-mid"), budget_usd=46.0,
                      proposed="2026-11-19")
    accepted, refused = routine_experiments.screen(project, [proposal()], 50, today="2026-11-19")
    assert accepted == [] and refused[0][1] == "budget-cap"  # 46 earlier today + 5 is past 50
    accepted, _ = routine_experiments.screen(project, [proposal()], 50, today="2026-11-20")
    assert len(accepted) == 1 and accepted[0]["proposed"] == "2026-11-20"
