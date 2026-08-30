"""Route resolution: marker > by_task_kind > by_phase_label > default.

002-allocator extends `resolve` to optionally accept a `score_table` and
honor `routing.mode`:
  - `static`  → original behavior (current 001 default)
  - `leaderboard` → score table is consulted whenever it has data; static is
                    the cold-start fallback only
  - `hybrid` → score table is consulted only when the (alias, kind) cell has
              ≥ cold_start_min_runs; otherwise static behavior

`RouteDecision` gains `chosen_alias_came_from: static | leaderboard` so the
provenance is explicit.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

from dkd.config import DistributorConfig
from dkd.registry import RegistryError
from dkd.tasks import Task

Predicate = Literal["marker", "kind", "phase", "default"]
DecisionSource = Literal["static", "leaderboard", "escalation"]


@dataclass(frozen=True)
class RouteDecision:
    task_id: str
    alias: str
    predicate: Predicate
    matched_value: str | None  # the kind/phase substring/marker that won
    explanation: str
    chosen_alias_came_from: DecisionSource = "static"


# Structural type so any ScoreRow-shaped dataclass satisfies it without
# import cycles or explicit inheritance.
@runtime_checkable
class _ScoreLike(Protocol):
    alias: str
    kind: str
    n: int
    pass_rate: float
    mean_cost_usd: float | None
    #: Added so `cost_preference: fastest` can mean something. `ScoreRow` has carried it
    #: since the table was written; the protocol simply never asked for it, which is why
    #: `fastest` had nothing to sort by.
    mean_latency_s: float


@dataclass(frozen=True)
class _ScoreLikeFixture:
    """Concrete _ScoreLike implementation used by tests."""

    alias: str
    kind: str
    n: int
    pass_rate: float
    mean_cost_usd: float | None = None
    mean_latency_s: float = 0.0


def _static_resolve(task: Task, config: DistributorConfig) -> RouteDecision:
    """Original 001 logic: marker > by_task_kind > by_phase_label > default."""
    routes = config.routes
    if task.model_marker:
        config.registry.get(task.model_marker)
        return RouteDecision(
            task_id=task.task_id,
            alias=task.model_marker,
            predicate="marker",
            matched_value=task.model_marker,
            explanation=f"explicit [model:{task.model_marker}] marker on {task.task_id}",
            chosen_alias_came_from="static",
        )
    if task.kind in routes.by_task_kind:
        alias = routes.by_task_kind[task.kind]
        return RouteDecision(
            task_id=task.task_id,
            alias=alias,
            predicate="kind",
            matched_value=task.kind,
            explanation=f"by_task_kind[{task.kind!r}] = {alias}",
            chosen_alias_came_from="static",
        )
    for needle, alias in routes.by_phase_label.items():
        if needle.lower() in task.phase_label.lower():
            return RouteDecision(
                task_id=task.task_id,
                alias=alias,
                predicate="phase",
                matched_value=needle,
                explanation=f"by_phase_label substring {needle!r} matched in {task.phase_label!r}",
                chosen_alias_came_from="static",
            )
    return RouteDecision(
        task_id=task.task_id,
        alias=routes.default,
        predicate="default",
        matched_value=None,
        explanation=f"fell through to routes.default = {routes.default}",
        chosen_alias_came_from="static",
    )


def resolve(
    task: Task,
    config: DistributorConfig,
    *,
    score_table: Mapping[tuple[str, str], _ScoreLike] | None = None,
) -> RouteDecision:
    """Return the model alias the task should route to, with provenance.

    When `routing.mode != static`, consult `score_table` and may demote the
    static suggestion to a cheaper alias that has cleared `pass_rate_floor`.
    Explicit `[model:...]` markers always win regardless of mode.
    """
    static = _static_resolve(task, config)

    # Markers are always honored (operator override beats data-driven routing).
    if static.predicate == "marker":
        return static

    mode = config.routing.mode
    if mode == "static" or score_table is None or not score_table:
        return static

    # Consult the score table. Only candidates eligible for this kind that
    # clear the floor and beat cold-start may demote.
    floor = config.routing.pass_rate_floor
    cold = config.routing.cold_start_min_runs

    candidates: list[_ScoreLike] = [
        row
        for (_, kind), row in score_table.items()
        if kind == task.kind and row.n >= cold and row.pass_rate >= floor
    ]
    if not candidates:
        # Hybrid: cold-start fallback. Leaderboard-strict: also fall back
        # for safety, but flag it.
        return static

    # Filter to aliases still in the registry (retired aliases never proposed).
    valid_aliases = set(config.registry.aliases())
    candidates = [c for c in candidates if c.alias in valid_aliases]
    if not candidates:
        return static

    pref = config.routing.cost_preference

    def _key(c: _ScoreLike) -> tuple[float, float]:
        """The sort each preference actually means.

        `fastest` and `balanced` both used to return `(-pass_rate, 0.0)` — the same sort,
        neither of which is what the word says — under a comment reading "for v1". So a
        project that set `cost_preference: fastest` got the highest pass rate at any
        latency, and one that set `balanced` got exactly the same thing. A configuration
        key with three values and two behaviours is a key that lies.

        `getattr` on latency rather than attribute access: the score table has carried
        `mean_latency_s` from the start, but a caller passing its own `_ScoreLike` may
        predate the protocol growing it, and routing must not die over a missing sort key.
        """
        cost = c.mean_cost_usd if c.mean_cost_usd is not None else float("inf")
        latency = float(getattr(c, "mean_latency_s", 0.0) or 0.0)

        if pref == "fastest":
            return (latency or float("inf"), -c.pass_rate)

        if pref == "balanced":
            # Cost per SUCCESSFUL run, which is the number a budget actually cares about:
            # a model half the price that fails twice as often costs the same and takes
            # twice as long. A zero pass rate is infinitely expensive, not free.
            return (
                (cost / c.pass_rate) if c.pass_rate > 0 else float("inf"),
                latency,
            )

        # cheapest — the default, and unchanged.
        return (cost, -c.pass_rate)

    candidates.sort(key=_key)
    pick = candidates[0]
    if pick.alias == static.alias:
        # Score table confirms the static choice; keep static provenance.
        return static
    return RouteDecision(
        task_id=task.task_id,
        alias=pick.alias,
        predicate=static.predicate,
        matched_value=task.kind,
        explanation=(
            f"leaderboard demoted from {static.alias!r} to {pick.alias!r} "
            f"(n={pick.n} pass={pick.pass_rate:.0%} on kind={task.kind!r})"
        ),
        chosen_alias_came_from="leaderboard",
    )


def resolve_reviewer(
    task: Task,
    impl_decision: RouteDecision,
    config: DistributorConfig,
    *,
    allow_self_review: bool = False,
) -> RouteDecision:
    """Pick a reviewer alias; enforce family difference unless overridden."""
    if task.reviewer_marker:
        reviewer_alias = task.reviewer_marker
        config.registry.get(reviewer_alias)
        explanation = f"explicit [reviewer:{reviewer_alias}] marker on {task.task_id}"
    else:
        reviewer_alias = config.routes.by_task_kind.get("review", "")
        if not reviewer_alias:
            raise RegistryError(
                "no reviewer configured: set routes.by_task_kind.review or "
                "use a [reviewer:<alias>] marker on the task"
            )
        explanation = f"by_task_kind['review'] = {reviewer_alias}"

    config.registry.assert_cross_family(
        impl_decision.alias, reviewer_alias, allow_self_review=allow_self_review
    )
    return RouteDecision(
        task_id=task.task_id,
        alias=reviewer_alias,
        predicate="marker" if task.reviewer_marker else "kind",
        matched_value=reviewer_alias,
        explanation=explanation,
    )
