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
    raw = yaml.safe_load((REPO_ROOT / ".dk" / "distributor.yaml").read_text())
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
) -> _ScoreLikeFixture:
    return _ScoreLikeFixture(
        alias=alias, kind=kind, n=n, pass_rate=pass_rate, mean_cost_usd=cost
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
    raw = yaml.safe_load((REPO_ROOT / ".dk" / "distributor.yaml").read_text())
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
