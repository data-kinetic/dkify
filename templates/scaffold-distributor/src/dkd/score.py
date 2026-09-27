"""Score table — per-(alias, kind) leaderboard consumed by the hybrid router.

Reuses `telemetry.report.aggregate` as the underlying aggregator and groups
by `(alias, kind)` via `tasks.kind_for_task_id` (which back-derives kind by
joining the run's task_id to its source row in `.dk/specs/*/tasks.md`).
Runs whose source row is gone bucket as `kind="unknown"` and are excluded
from routing decisions per FR-021.
"""

from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .tasks import kind_for_task_id
from .telemetry.report import (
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


def _sqlite_db(start: Path) -> Path | None:
    for parent in [start, *start.parents]:
        candidate = parent / ".dk" / "dkify.sqlite"
        if candidate.is_file():
            return candidate
    return None


def _table_from_sqlite(start: Path, since: datetime | None = None) -> dict[tuple[str, str], ScoreRow]:
    """Only measured, dimensioned cases are evidence; catalog rows are not trials."""
    db = _sqlite_db(start)
    if db is None:
        return {}
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
            con.row_factory = sqlite3.Row
            columns = {r[1] for r in con.execute("PRAGMA table_info(model_scores)")}
            if "kind" not in columns:
                return {}  # Legacy catalog checks have no task-kind evidence.
            rows = con.execute(
                "SELECT alias, kind, COUNT(*) n, "
                "AVG(CASE WHEN outcome IN ('pass','done') THEN 1.0 ELSE 0 END) pass_rate, "
                "AVG(latency_s) latency, AVG(cost_usd) cost, MAX(reviewed_at) last_seen "
                "FROM model_scores WHERE kind IS NOT NULL AND kind != 'unknown' "
                "AND outcome IN ('pass','done','fail','gate_failed','reviewer_rejected') "
                "AND (? IS NULL OR julianday(reviewed_at) >= julianday(?)) GROUP BY alias, kind",
                (since.isoformat() if since else None,) * 2).fetchall()
        return {(r['alias'], r['kind']): ScoreRow(r['alias'], r['kind'], r['n'],
                    r['pass_rate'], r['cost'], r['latency'] or 0.0, None, r['last_seen']) for r in rows}
    except sqlite3.OperationalError:
        return {}


def build_table(
    runs_dir: Path,
    specs_dir: Path,
    *,
    since: datetime | None = None,
    prices: dict[str, PriceRow] | None = None,
) -> dict[tuple[str, str], ScoreRow]:
    """Build the per-(alias, kind) score table from sqlite when present, else JSON runs."""
    sqlite_table = _table_from_sqlite(runs_dir, since)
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
        kind = r.get("task_kind") or kind_for_task_id(str(r.get("task_id", "")), specs_dir / str(r.get("feature", "")))
        if kind == "unknown" and r.get("feature"):
            from .tasks import load_tasks_md
            try:
                kind = next(t.kind for t in load_tasks_md(specs_dir / r["feature"] / "tasks.md", feature=r["feature"]) if t.task_id == r.get("task_id"))
            except (OSError, StopIteration, ValueError):
                pass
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
    # Keep observed execution cells authoritative; benchmarks fill missing cells.
    for key, row in sqlite_table.items():
        table.setdefault(key, row)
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
    import os
    import yaml

    config_path = repo_root / ".dk/config.yaml"
    try:
        raw = yaml.safe_load(config_path.read_text()) or {} if config_path.is_file() else {}
    except yaml.YAMLError:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    block = raw.get("distributor")
    configured = os.environ.get("DK_DISTRIBUTOR_PRICES_PATH") or (block.get("prices_path") if isinstance(block, dict) else None) or ".dk/prices.yaml"
    return load_prices(repo_root / configured, project_root=repo_root)
