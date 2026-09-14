"""T242 — leaderboard-aware routing: cold-start, demotion, retired-alias filter."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from dkd.config import DistributorConfig
from dkd.router import _ScoreLikeFixture, resolve
from dkd.tasks import Task

REPO_ROOT = Path(__file__).resolve().parents[3]


def _config(*, mode: str = "static", **overrides: object) -> DistributorConfig:
    raw = yaml.safe_load((REPO_ROOT / "templates" / "scaffold" / "distributor.yaml").read_text())
    raw.setdefault("routing", {})
    raw["routing"]["mode"] = mode
    for k, v in overrides.items():
        raw["routing"][k] = v
    return DistributorConfig.from_dict(raw)


def _task(**overrides: object) -> Task:
    base: dict[str, object] = {
        "task_id": "T100",
        "feature": "x",
        "kind": "code",
        "phase_label": "Phase 3 — User Story (P1)",
        "parallelizable": False,
        "description": "Implement",
    }
    base.update(overrides)
    return Task(**base)  # type: ignore[arg-type]


def _score_row(
    alias: str,
    kind: str,
    *,
    n: int,
    pass_rate: float,
    cost: float | None = None,
    latency: float = 0.0,
) -> _ScoreLikeFixture:
    return _ScoreLikeFixture(
        alias=alias,
        kind=kind,
        n=n,
        pass_rate=pass_rate,
        mean_cost_usd=cost,
        mean_latency_s=latency,
    )


def test_static_mode_ignores_score_table() -> None:
    cfg = _config(mode="static")
    static_alias = cfg.routes.by_task_kind["code"]
    other_alias = next(
        a for a in cfg.registry.aliases() if a != static_alias and a != "gpt-5.4-reviewer"
    )
    table = {
        (other_alias, "code"): _score_row(
            other_alias, "code", n=10, pass_rate=1.0, cost=0.001,
        ),
    }
    decision = resolve(_task(), cfg, score_table=table)
    assert decision.alias == static_alias
    assert decision.chosen_alias_came_from == "static"


def test_marker_overrides_leaderboard() -> None:
    cfg = _config(mode="hybrid")
    table = {
        ("deepseek-flash", "code"): _score_row("deepseek-flash", "code",
            n=10, pass_rate=1.0, cost=0.001,
        ),
    }
    decision = resolve(_task(model_marker="qwen-coder-480b"), cfg, score_table=table)
    assert decision.predicate == "marker"
    assert decision.alias == "qwen-coder-480b"
    assert decision.chosen_alias_came_from == "static"


def test_hybrid_demotes_to_cheaper_eligible_alias() -> None:
    # Build a config where the static `code` rule points at deepseek-pro
    # (the pre-002 default) so we can confirm leaderboard demotes to flash.
    raw = yaml.safe_load((REPO_ROOT / "templates" / "scaffold" / "distributor.yaml").read_text())
    raw["routes"]["by_task_kind"]["code"] = "deepseek-pro"
    raw["routing"] = {
        "mode": "hybrid",
        "cold_start_min_runs": 5,
        "pass_rate_floor": 0.80,
        "cost_preference": "cheapest",
    }
    cfg = DistributorConfig.from_dict(raw)
    table = {
        ("deepseek-flash", "code"): _score_row(
            "deepseek-flash", "code", n=10, pass_rate=0.95, cost=0.001
        ),
        ("deepseek-pro", "code"): _score_row(
            "deepseek-pro", "code", n=10, pass_rate=0.98, cost=0.05
        ),
    }
    decision = resolve(_task(), cfg, score_table=table)
    # Both clear floor; flash is 50x cheaper -> demoted.
    assert decision.alias == "deepseek-flash"
    assert decision.chosen_alias_came_from == "leaderboard"
    assert "demoted" in decision.explanation


def test_hybrid_falls_back_static_below_cold_start() -> None:
    cfg = _config(mode="hybrid", cold_start_min_runs=5)
    table = {
        # Only 3 runs — below cold start.
        ("deepseek-flash", "code"): _score_row("deepseek-flash", "code",
            n=3, pass_rate=1.0, cost=0.001,
        ),
    }
    decision = resolve(_task(), cfg, score_table=table)
    assert decision.chosen_alias_came_from == "static"


def test_hybrid_falls_back_when_pass_rate_below_floor() -> None:
    cfg = _config(mode="hybrid", pass_rate_floor=0.80)
    table = {
        # 10 runs but only 60% pass — below floor.
        ("deepseek-flash", "code"): _score_row("deepseek-flash", "code",
            n=10, pass_rate=0.60, cost=0.001,
        ),
    }
    decision = resolve(_task(), cfg, score_table=table)
    assert decision.chosen_alias_came_from == "static"


def test_retired_alias_never_proposed() -> None:
    """An alias not in the registry must not be picked even if its score is great."""
    cfg = _config(mode="hybrid")
    table = {
        ("ghost-model", "code"): _score_row("ghost-model", "code",
            n=20, pass_rate=1.0, cost=0.0001,
        ),
    }
    decision = resolve(_task(), cfg, score_table=table)
    # Ghost is not in registry -> static fallback.
    assert decision.chosen_alias_came_from == "static"
    assert decision.alias != "ghost-model"


def test_score_table_confirming_static_keeps_static_provenance() -> None:
    """When the score table happens to pick the same alias as static, the
    decision is reported as static (no spurious 'demoted' message)."""
    cfg = _config(mode="hybrid", cold_start_min_runs=5, pass_rate_floor=0.80)
    static_alias = cfg.routes.by_task_kind["code"]
    table = {
        (static_alias, "code"): _score_row(
            static_alias, "code", n=10, pass_rate=1.0, cost=0.05,
        ),
    }
    decision = resolve(_task(), cfg, score_table=table)
    assert decision.alias == static_alias
    assert decision.chosen_alias_came_from == "static"


def test_unknown_kind_excluded_from_leaderboard_decisions() -> None:
    """Runs with kind=unknown must not influence routing for other kinds."""
    cfg = _config(mode="hybrid")
    table = {
        ("deepseek-flash", "unknown"): _score_row(
            "deepseek-flash", "unknown", n=20, pass_rate=1.0, cost=0.0001
        ),
    }
    # Routing a `code` task should not be swayed by `unknown` data.
    decision = resolve(_task(kind="code"), cfg, score_table=table)
    assert decision.chosen_alias_came_from == "static"


def test_invalid_routing_mode_rejected() -> None:
    with pytest.raises(Exception, match=r"routing\.mode"):
        _config(mode="bogus")


# ---------- cost_preference means three different things ----------
#
# `fastest` and `balanced` both returned the same sort — highest pass rate, nothing else —
# under a comment reading "for v1". A key with three values and two behaviours is a key
# that lies to whoever sets it, so each of these pins a DIFFERENT winner from one table.


def _three_way_table() -> dict[tuple[str, str], _ScoreLikeFixture]:
    """One table where each preference has a different right answer.

      cheap-slow    cheapest per call, worst latency, and it fails half the time
      quick-dear    fastest, and the most expensive
      middling      neither, but the best cost per SUCCESSFUL run

    The margins are deliberately narrow. A first draft of this fixture priced `middling`
    at 0.020 against `cheap-slow` at 0.010/0.50 — which is 0.0211 versus 0.020 per
    success, so `cheap-slow` won `balanced` too and the test was asserting the wrong
    answer rather than catching a wrong sort.
    """
    return {
        ("cheap-slow", "code"): _score_row(
            "cheap-slow", "code", n=10, pass_rate=0.50, cost=0.010, latency=90.0
        ),   # 0.0200 per success
        ("quick-dear", "code"): _score_row(
            "quick-dear", "code", n=10, pass_rate=0.90, cost=0.500, latency=5.0
        ),   # 0.5556 per success
        ("middling", "code"): _score_row(
            "middling", "code", n=10, pass_rate=0.95, cost=0.012, latency=30.0
        ),   # 0.0126 per success
    }


def _resolve_with(pref: str) -> str:
    raw = yaml.safe_load((REPO_ROOT / "templates" / "scaffold" / "distributor.yaml").read_text())
    raw["routes"]["by_task_kind"]["code"] = "cheap-slow"
    raw["routing"] = {
        "mode": "hybrid",
        "cold_start_min_runs": 5,
        "pass_rate_floor": 0.40,
        "cost_preference": pref,
    }
    # Registered so `resolve` does not filter them out as retired aliases. One
    # `family:` tag each is required by the registry, and they differ so a reviewer
    # could never end up in the same family as its implementer ([FAMLY]).
    for alias in ("cheap-slow", "quick-dear", "middling"):
        raw.setdefault("models", {})[alias] = {
            "provider": "nvidia",
            "id": f"vendor/{alias}",
            "tags": ["code", f"family:{alias}"],
        }
    cfg = DistributorConfig.from_dict(raw)
    return resolve(_task(), cfg, score_table=_three_way_table()).alias


def test_cheapest_picks_the_cheapest() -> None:
    assert _resolve_with("cheapest") == "cheap-slow"


def test_fastest_picks_the_fastest() -> None:
    """Not "the highest pass rate", which is what it used to return."""
    assert _resolve_with("fastest") == "quick-dear"


def test_balanced_picks_the_best_cost_per_success() -> None:
    """0.012/0.95 = 0.0126 beats 0.010/0.50 = 0.020 and 0.500/0.90 = 0.556.

    A model at half the price that fails twice as often costs the same and takes twice as
    long, which is why the denominator is the pass rate rather than nothing.
    """
    assert _resolve_with("balanced") == "middling"


def test_the_three_preferences_do_not_all_agree() -> None:
    """The regression guard. Two of these returning the same alias is how it shipped."""
    picks = {p: _resolve_with(p) for p in ("cheapest", "fastest", "balanced")}
    assert len(set(picks.values())) == 3, picks
