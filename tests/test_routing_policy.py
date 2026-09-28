"""Route behavior, shadow evidence and nonmutating previews. [NOLOG]"""
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from dkify.routing import Candidate, Evidence, RoutingError, evaluate, select
from dkify.routing_cli import compare_results


def evidence(**kwargs):
    return replace(Evidence("dk-implement", "code", "medium", "normal", 2000, 1000,
                            ("shell", "files"), "fingerprint"), **kwargs)


def candidate(alias="mid", **kwargs):
    return replace(Candidate(alias, "codex", alias, tier="mid", context_window=10000,
                   mean_cost_usd=.1, pass_rate=.98, samples=30, review_cost_usd=.02), **kwargs)


def promotion(baseline="mid", chosen="cheap"):
    return compare_results([dict(model_alias=alias, case_id="regression", outcome="pass", cost_usd=cost, latency_s=1, retries=0)
                            for alias, cost in ((baseline, .2), (chosen, .1))], baseline, chosen)


def test_shadow_retains_incumbent_and_active_uses_same_recommendation():
    first, cheap = candidate(), candidate("cheap", mean_cost_usd=.03)
    shadow = select(evidence(), [first, cheap], first)
    active = select(evidence(), [first, cheap], first, mode="active", promotion=promotion())
    assert shadow.selected == first
    assert shadow.recommended == active.selected == cheap


@pytest.mark.parametrize("change", [dict(context_window=2000), dict(tools=("files",)),
    dict(available=False), dict(quota_remaining=0), dict(samples=0), dict(pass_rate=.5)])
def test_ineligible_discount_never_wins(change):
    first, other = candidate(), candidate("other", mean_cost_usd=.001, **change)
    assert select(evidence(), [first, other], first, mode="active").selected == first


def test_unknown_cost_is_not_free_and_explicit_pin_survives():
    first, other = candidate(), candidate("other", mean_cost_usd=None)
    assert select(evidence(), [first, other], first, mode="active").selected == first
    assert select(evidence(explicit_alias="other"), [first, other], first).selected == other
    with pytest.raises(RoutingError, match="cost"):
        select(evidence(explicit_alias="other"), [first, other], first, budget_usd=1)


def test_high_risk_requires_premium_and_cap_fails_closed():
    first = candidate()
    with pytest.raises(RoutingError, match="no candidate"):
        select(evidence(complexity="high", risk="high"), [first], first, mode="active")
    with pytest.raises(RoutingError):
        select(evidence(), [first], first, mode="active", budget_usd=.01)


def test_evidence_changes_with_dependency_and_keeps_task_pin(tmp_path):
    feature = tmp_path / ".dk/specs/001-test"
    feature.mkdir(parents=True)
    (feature / "tasks.md").write_text("- [ ] T001 [model:mid] update auth\n")
    first = evaluate(tmp_path, "dk-implement", "body", "001-test T001")
    (feature / "plan.md").write_text("new dependency requirement")
    second = evaluate(tmp_path, "dk-implement", "body", "001-test T001")
    assert first.fingerprint != second.fingerprint
    assert first.explicit_alias == "mid" and first.risk == "high"
    assert "new dependency" not in str(second)


def test_runtime_preview_is_read_only_and_dispatch_model_matches(tmp_path, monkeypatch):
    from dkify.runtime.invoke import build
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    dk = tmp_path / ".dk"
    (dk / "commands").mkdir(parents=True)
    (dk / "commands/dk-implement.md").write_text("Implement carefully")
    (dk / "models.yaml").write_text(yaml.safe_dump({"models": {
        "base": {"tier": "mid", "codex": "model-base"},
        "small": {"tier": "mid", "codex": "model-small"}}}))
    (dk / "routing.yaml").write_text(yaml.safe_dump({"schema": "dk.routing.v1", "mode": "active", "default_alias": "base",
        "candidates": [dict(alias=alias, agent="codex", context_window=100000, mean_cost_usd=cost,
                            review_cost_usd=.01, pass_rate=.99, samples=30) for alias,cost in (("base", .2),("small", .02))]}))
    matrix = [dict(model_alias=alias, case_id="tested", outcome="pass", cost_usd=cost, latency_s=1, retries=0) for alias,cost in (("base", .2),("small", .02))]
    import json
    (dk / "comparison.json").write_text(json.dumps(matrix))
    config = yaml.safe_load((dk / "routing.yaml").read_text())
    config["promotion"] = {"matrix": ".dk/comparison.json", "baseline": "base", "candidate": "small"}
    (dk / "routing.yaml").write_text(yaml.safe_dump(config))
    before = {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    spec, argv, run = build("codex", "dk-implement", project_root=tmp_path)
    assert spec.model == run.model_alias == "small"
    assert "model-small" in argv.argv
    assert run.result["routing"]["selected"]["alias"] == "small"
    assert {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert not (dk / "runs").exists()


def test_observed_comparison_rejects_regression_and_unknown_stays_unknown():
    cells = [dict(model_alias="base", case_id="a", outcome="pass", latency_s=2),
             dict(model_alias="new", case_id="a", outcome="fail", latency_s=1)]
    report = compare_results(cells, "base", "new")
    assert not report["eligible"] and report["newly_failing"] == ["a"]
    assert report["metrics"]["new"]["cost_usd"] is None
    cells[1]["outcome"] = "pass"
    assert compare_results(cells, "base", "new")["quality_parity"]
    assert not compare_results(cells, "base", "new")["eligible"]
    for row, cost in zip(cells, (.2, .1)):
        row.update(cost_usd=cost, retries=0)
    assert compare_results(cells, "base", "new")["eligible"]


def test_fidelity_inventory_never_infers_a_pass():
    from dkify.fidelity import inventory
    data = inventory(Path(__file__).parents[1] / "templates")
    # 24 since dk-nudge (2026-09-21). Deliberately a literal and not len(catalog): the
    # point of the number is that growing the command surface has to be acknowledged by a
    # person. Deriving it would make this assertion agree with whatever it is handed.
    assert len(data["commands"]) == 24 and len(data["packs"]) == 8
    assert all(c["status"] == "not_exercised" for c in data["commands"])
    with pytest.raises(ValueError):
        inventory(Path(__file__).parents[1] / "templates", {"dk-plan": {"status": "verified"}})


def test_catalog_dry_run_does_not_create_store_and_live_does_not_fake_scores(tmp_path, monkeypatch):
    from dkify.store.models_review import review_models
    from dkify.store.db import open_store
    monkeypatch.setattr("dkify.store.models_review.fetch_openrouter_ids", lambda _: ["new-model"])
    assert review_models(tmp_path)["benchmark_status"] == "not_run"
    assert not list(tmp_path.iterdir())
    review_models(tmp_path, dry_run=False)
    with open_store(tmp_path) as con:
        assert con.execute("SELECT COUNT(*) FROM model_scores").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM model_catalog").fetchone()[0] == 1


def test_active_without_matching_promoted_comparison_stays_shadow():
    first, other = candidate(), candidate("cheap", mean_cost_usd=.01)
    decision = select(evidence(), [first, other], first, mode="active")
    assert decision.mode == "shadow" and decision.selected == first and decision.recommended == other
    wrong = promotion("mid", "different")
    assert select(evidence(), [first, other], first, mode="active", promotion=wrong).mode == "shadow"


@pytest.mark.parametrize("field,value", [("mean_cost_usd", float("nan")), ("input_per_million", float("inf")),
    ("pass_rate", 1.1), ("samples", True), ("context_window", 1.5), ("quota_remaining", -1)])
def test_candidates_reject_invalid_numbers(field, value):
    with pytest.raises(RoutingError): candidate(**{field: value})


def test_reasoning_support_is_not_invented():
    with pytest.raises(RoutingError, match="reasoning"):
        candidate(reasoning="ultra")


def test_pins_fail_closed_on_unknown_context_and_reviewer_collision():
    pinned = candidate(context_window=None)
    with pytest.raises(RoutingError, match="context"):
        select(evidence(explicit_alias="mid"), [pinned], pinned)
    pinned = candidate(family="same")
    reviewer = candidate("review", agent="goose", family="same", model="another-version")
    with pytest.raises(RoutingError):
        select(evidence(explicit_alias="mid"), [pinned], pinned, reviewer=reviewer)
    reviewer = candidate("review", agent="goose", family=None, model="different")
    with pytest.raises(RoutingError):
        select(evidence(explicit_alias="mid"), [pinned], pinned, reviewer=reviewer)


def test_evaluation_cache_binds_command_policy_and_output_without_writes(tmp_path):
    a = evaluate(tmp_path, "dk-plan", "body", "", policy_fingerprint="one")
    assert evaluate(tmp_path, "dk-plan", "body", "", policy_fingerprint="one") is a
    assert evaluate(tmp_path, "dk-plan", "body", "", policy_fingerprint="two").fingerprint != a.fingerprint
    assert evaluate(tmp_path, "dk-plan", "body", "", output_tokens=2048, policy_fingerprint="one").fingerprint != a.fingerprint
    assert evaluate(tmp_path, "dk-implement", "body", "", policy_fingerprint="one").fingerprint != a.fingerprint
    assert list(tmp_path.iterdir()) == []


def test_comparison_requires_actual_cost_gain_and_finite_metrics():
    cells = [dict(model_alias=a, case_id="x", outcome="pass", cost_usd=.1, latency_s=1, retries=0) for a in ("base", "new")]
    assert not compare_results(cells, "base", "new")["eligible"]
    cells[1]["cost_usd"] = .01
    cells[1]["latency_s"] = 10
    assert not compare_results(cells, "base", "new")["eligible"]
    cells[1]["latency_s"] = float("nan")
    with pytest.raises(RoutingError): compare_results(cells, "base", "new")


def test_history_uses_recent_dimension_matched_verified_ledger_rows(tmp_path):
    from datetime import datetime, timedelta, timezone
    from dkify.routing import _history
    from dkify.ledger.schema import Run, GateResult
    from dkify.store.runs import upsert_run
    from dataclasses import asdict
    now = datetime.now(timezone.utc)
    first = candidate()
    for name, days, risk, done in (("good", 1, "normal", True), ("failed", 2, "normal", False),
                                   ("old", 60, "normal", True), ("other-risk", 1, "high", True)):
        run = Run(name, "dk-implement", agent="codex", model_alias="mid", model_id="mid", outcome="done" if done else "gate_failed",
                  ended_at=now - timedelta(days=days), cost_actual_usd=.1, commit_sha="a" * 40,
                  gates=[GateResult("unit", "pytest", exit_code=0 if done else 1)],
                  result={"routing": {"evidence": asdict(evidence(risk=risk))}})
        upsert_run(tmp_path, run)
    before = {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    measured = _history(tmp_path, evidence(), [first], 30)[0]
    assert measured.samples == 2 and measured.pass_rate == .5 and measured.mean_cost_usd == .1
    assert {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert _history(tmp_path, evidence(risk="never-observed"), [first], 30)[0].samples == 0


@pytest.mark.parametrize("change,budget", [({"available": False}, None), ({"quota_remaining": 0}, None),
                                          ({"mean_cost_usd": 5.0}, 1.0)])
def test_unpromoted_active_route_cannot_fallback_to_ineligible_incumbent(change, budget):
    first, cheap = candidate(**change), candidate("cheap", mean_cost_usd=.03)
    with pytest.raises(RoutingError, match="incumbent cannot meet"):
        select(evidence(), [first, cheap], first, mode="active", budget_usd=budget)


# ---------- command spelling ----------

@pytest.mark.parametrize("command,expected_kind", [
    ("dk-plan", "plan"),
    ("dk-tasks", "tasks"),
    ("dk-analyze", "analyze"),
    ("dk-implement", "code"),     # explicit branch, not a prefix strip
    ("dk.review", "review"),      # the dotted internal pseudo-command
])
def test_kind_strips_the_prefix_in_either_spelling(tmp_path, command, expected_kind):
    """`removeprefix("dk.")` stripped only the DOTTED prefix.

    After the 2.5.1 rename every catalog command is dashed, so `dk-plan` produced
    `kind="dk-plan"` rather than `"plan"`. Only `dk.review` still came out right, and only
    because it is the one id that stayed dotted.
    """
    (tmp_path / ".dk").mkdir()
    assert evaluate(tmp_path, command, "body", "args").kind == expected_kind


def test_both_spellings_of_one_command_classify_identically(tmp_path):
    """The v1 wire is dotted and the catalog is dashed; they describe the same work."""
    (tmp_path / ".dk").mkdir()
    dotted = evaluate(tmp_path, "dk.plan", "body", "args")
    dashed = evaluate(tmp_path, "dk-plan", "body", "args")
    assert (dotted.kind, dotted.complexity) == (dashed.kind, dashed.complexity)


def test_review_is_complex_in_either_spelling(tmp_path):
    """The hazard this fixes.

    The membership test read `{"dk-plan", "dk-analyze", "dk-specify", "dk.review"}` —
    three dashed ids and one dotted. It worked only because `dk.review` is dotted
    everywhere. Normalizing command ids anywhere upstream (010's A-INV proposes exactly
    that for the executor) would have silently classified every review as not-complex,
    and complexity feeds the tier floor at `select()`.
    """
    (tmp_path / ".dk").mkdir()
    for spelling in ("dk.review", "dk-review"):
        assert evaluate(tmp_path, spelling, "body", "args").complexity == "high", spelling


def test_a_non_dk_command_still_classifies_without_raising(tmp_path):
    """Normalization must not turn a classification heuristic into a validator."""
    (tmp_path / ".dk").mkdir()
    assert evaluate(tmp_path, "not a command", "body", "args").complexity == "medium"


def test_an_app_id_is_kept_as_written_and_takes_the_default_route(tmp_path, monkeypatch):
    """Spec 015 FR-009: `dataset-onboard` is never classified as `dk-dataset-onboard`."""
    from dkify import routing
    from tests.app_harness_fixtures import make_harness

    def refuse(value):
        raise AssertionError(f"normalize_command saw {value!r}")

    (tmp_path / ".dk").mkdir()
    make_harness(tmp_path, "dataset")
    monkeypatch.setattr("dkify.command_names.normalize_command", refuse)
    assert routing._canonical("dataset-onboard") == "dataset-onboard"
    evidence = evaluate(tmp_path, "dataset-onboard", "body", "args")
    assert (evidence.kind, evidence.complexity) == ("dataset-onboard", "medium")
