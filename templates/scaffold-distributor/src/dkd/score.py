"""Score table — per-(alias, kind) leaderboard consumed by the hybrid router.

Reuses `telemetry.report.aggregate` as the underlying aggregator and groups
by `(alias, kind)` via `tasks.kind_for_task_id` (which back-derives kind by
joining the run's task_id to its source row in `.dk/specs/*/tasks.md`).
Runs whose source row is gone bucket as `kind="unknown"` and are excluded
from routing decisions per FR-021.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dkd.tasks import kind_for_task_id
from dkd.telemetry.report import (
    PriceRow,
    estimate_cost,
    load_prices,
    load_runs,
)


@dataclass(frozen=True)
class ScoreRow:
    alias: str
    kind: str
    n: int
    pass_rate: float
    mean_cost_usd: float | None
    mean_latency_s: float
    mean_review_score: float | None
    last_seen_at: str  # ISO 8601


def build_table(
    runs_dir: Path,
    specs_dir: Path,
    *,
    since: datetime | None = None,
    prices: dict[str, PriceRow] | None = None,
) -> dict[tuple[str, str], ScoreRow]:
    """Build the per-(alias, kind) score table from .dk/telemetry/runs/.

    `since` filters runs by `ended_at` (inclusive lower bound).
    `prices` overrides; default is to load `.dk/distributor/prices.yaml`.
    """
    runs = load_runs(runs_dir)
    if since is not None:
        runs = [
            r
            for r in runs
            if r.get("ended_at")
            and datetime.fromisoformat(str(r["ended_at"])) >= since
        ]

    if prices is None:
        prices = {}

    # group by (alias, kind)
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in runs:
        alias = (r.get("model") or {}).get("alias") or "(unknown)"
        kind = kind_for_task_id(str(r.get("task_id", "")), specs_dir)
        buckets.setdefault((alias, kind), []).append(r)

    table: dict[tuple[str, str], ScoreRow] = {}
    for (alias, kind), bucket in buckets.items():
        n = len(bucket)
        passes = sum(1 for r in bucket if r.get("outcome") == "done")
        latencies = []
        for r in bucket:
            try:
                t0 = datetime.fromisoformat(str(r["started_at"]))
                t1 = datetime.fromisoformat(str(r["ended_at"]))
                latencies.append((t1 - t0).total_seconds())
            except (KeyError, ValueError):
                pass
        review_scores: list[int] = []
        for r in bucket:
            rev = r.get("reviewer") or {}
            s = rev.get("score")
            if s is not None:
                review_scores.append(int(s))
        # Cost: average across runs that have a price row.
        costs: list[float] = []
        for r in bucket:
            tokens = r.get("tokens") or {}
            cost, _ = estimate_cost(tokens, prices.get(alias))
            if cost is not None:
                costs.append(cost)
        mean_cost = statistics.mean(costs) if costs else None
        last_seen = max(
            (str(r["ended_at"]) for r in bucket if r.get("ended_at")),
            default="",
        )
        table[(alias, kind)] = ScoreRow(
            alias=alias,
            kind=kind,
            n=n,
            pass_rate=passes / n if n else 0.0,
            mean_cost_usd=mean_cost,
            mean_latency_s=statistics.mean(latencies) if latencies else 0.0,
            mean_review_score=(
                statistics.mean(review_scores) if review_scores else None
            ),
            last_seen_at=last_seen,
        )
    return table


def candidates_for_kind(
    table: dict[tuple[str, str], ScoreRow],
    kind: str,
    *,
    pass_rate_floor: float,
    cold_start_min_runs: int,
) -> list[ScoreRow]:
    """Return ScoreRows for `kind` that have ≥cold_start_min_runs and clear
    the floor, sorted cheapest-first (None cost ranks last)."""
    rows = [
        row
        for (alias, k), row in table.items()
        if k == kind and row.n >= cold_start_min_runs and row.pass_rate >= pass_rate_floor
    ]

    def _cost_key(r: ScoreRow) -> tuple[int, float]:
        if r.mean_cost_usd is None:
            return (1, 0.0)
        return (0, r.mean_cost_usd)

    return sorted(rows, key=_cost_key)


def load_default_prices(repo_root: Path) -> dict[str, PriceRow]:
    """The project's price table, best-effort — an empty dict if there isn't one.

    `.dk/prices.yaml` FIRST, and this is the fix rather than an ordering preference. Two
    price tables used to ship: this one read `.dk/distributor/prices.yaml`, while
    `dkify distributor status`, `check` and `run --estimate` all read `.dk/prices.yaml`
    and `dkify distributor sync-models` stamped `_meta.last_synced` into it. So the file
    a person maintained and the file the executor costed runs against were different
    files, and nothing said so — the freshness warning was about a table nobody priced
    with.

    The vendored path stays as a fallback for a project that somehow has only that one.
    Matches `dkify.distributor.prices_path`, deliberately: two readers disagreeing about
    which file wins is how this started.
    """
    configured = repo_root / ".dk" / "prices.yaml"
    if configured.is_file():
        return load_prices(configured)
    return load_prices(repo_root / ".dk" / "distributor" / "prices.yaml")
