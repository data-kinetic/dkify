"""Aggregate .dk/telemetry/runs/*.json into a markdown leaderboard."""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any



@dataclass(frozen=True)
class PriceRow:
    prompt: float
    completion: float
    thinking: float
    last_verified: date


def load_prices(path: Path | dict, *, project_root=None) -> dict[str, PriceRow]:
    if isinstance(path, dict):
        raw = path
    else:
        if not path.is_file():
            return {}
        from ..layered_io import read
        raw = read("prices", path, project_root=project_root)
    out: dict[str, PriceRow] = {}
    for alias, body in raw.items():
        try:
            lv = body["last_verified"]
            if isinstance(lv, str):
                lv = date.fromisoformat(lv)
            out[alias] = PriceRow(
                prompt=float(body["prompt_per_mtok"]),
                completion=float(body["completion_per_mtok"]),
                thinking=float(body.get("thinking_per_mtok", 0.0)),
                last_verified=lv,
            )
        except (KeyError, ValueError, TypeError):
            continue
    # One row prices a lane under every spelling of it (#414): a pre-3.0 file's `sonnet`
    # prices a `mid` run, and a migrated file's `mid` prices an old run's `sonnet`. A row
    # the file writes under a name of its own is never overwritten.
    from ..lanes import canonical, legacy_names

    for alias, row in list(out.items()):
        lane = canonical(alias) or alias
        for name in (lane, *legacy_names(lane)):
            out.setdefault(name, row)
    return out


def estimate_cost(
    tokens: dict[str, int], price: PriceRow | None
) -> tuple[float | None, bool]:
    """Returns (cost_usd, is_stale). cost is None if no price row."""
    if price is None:
        return None, False
    cost = (
        tokens.get("prompt", 0) * price.prompt
        + tokens.get("completion", 0) * price.completion
        + tokens.get("thinking", 0) * price.thinking
    ) / 1_000_000.0
    is_stale = (date.today() - price.last_verified).days > 30
    return cost, is_stale


def load_runs(runs_dir: Path) -> list[dict[str, Any]]:
    """Load all *.json (excluding *.transcript.jsonl) under runs_dir."""
    if not runs_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(runs_dir.glob("*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    return out


@dataclass
class _Agg:
    alias: str
    provider: str
    runs: int = 0
    passes: int = 0
    latencies_s: list[float] = None  # type: ignore[assignment]
    tokens_total: list[int] = None  # type: ignore[assignment]
    reviewer_scores: list[int] = None  # type: ignore[assignment]
    turns: list[int] = None  # type: ignore[assignment]
    cost_sum: float = 0.0
    cost_seen: int = 0
    cost_stale_flag: bool = False
    last_seen: str | None = None
    in_registry: bool = True

    def __post_init__(self) -> None:
        self.latencies_s = []
        self.tokens_total = []
        self.reviewer_scores = []
        self.turns = []


def _percentile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs_sorted = sorted(xs)
    k = (len(xs_sorted) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs_sorted) - 1)
    return xs_sorted[lo] + (xs_sorted[hi] - xs_sorted[lo]) * (k - lo)


def aggregate(
    runs: list[dict[str, Any]],
    *,
    prices: dict[str, PriceRow] | None = None,
    known_aliases: set[str] | None = None,
) -> dict[str, _Agg]:
    aggs: dict[str, _Agg] = {}
    prices = prices or {}
    for r in runs:
        m = r.get("model") or {}
        alias = m.get("alias", "(unknown)")
        provider = m.get("provider", "?")
        agg = aggs.setdefault(alias, _Agg(alias=alias, provider=provider))
        agg.runs += 1
        if r.get("outcome") == "done":
            agg.passes += 1
        # Latency
        try:
            t0 = datetime.fromisoformat(r["started_at"])
            t1 = datetime.fromisoformat(r["ended_at"])
            agg.latencies_s.append((t1 - t0).total_seconds())
        except (KeyError, ValueError):
            pass
        agg.turns.append(int(r.get("turns", 0)))
        toks = r.get("tokens") or {}
        agg.tokens_total.append(int(toks.get("total", 0)))
        rev = r.get("reviewer") or {}
        if rev.get("score") is not None:
            agg.reviewer_scores.append(int(rev["score"]))
        if known_aliases is not None and alias not in known_aliases:
            agg.in_registry = False
        # Cost
        cost, is_stale = estimate_cost(toks, prices.get(alias))
        if cost is not None:
            agg.cost_sum += cost
            agg.cost_seen += 1
            agg.cost_stale_flag = agg.cost_stale_flag or is_stale
        agg.last_seen = r.get("ended_at") or agg.last_seen
    return aggs


def render_markdown(
    aggs: dict[str, _Agg],
    *,
    range_start: str | None,
    range_end: str | None,
) -> str:
    lines: list[str] = ["# dkd model leaderboard"]
    if range_start and range_end:
        lines.append(f"\n_Aggregated runs from {range_start} to {range_end}._\n")
    elif aggs:
        lines.append("")
    if not aggs:
        return "# dkd model leaderboard\n\n_No runs in window._\n"

    lines.append(
        "| alias | provider | runs | pass | p50 (s) | p95 (s) | mean tokens | "
        "mean turns | mean review | $ est |"
    )
    lines.append(
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    )
    rows = sorted(
        aggs.values(), key=lambda a: (-a.runs, a.alias)
    )
    for a in rows:
        pass_rate = (a.passes / a.runs * 100) if a.runs else 0.0
        p50 = _percentile(a.latencies_s, 0.5)
        p95 = _percentile(a.latencies_s, 0.95)
        mean_tokens = int(statistics.mean(a.tokens_total)) if a.tokens_total else 0
        mean_turns = (
            f"{statistics.mean(a.turns):.1f}" if a.turns else "—"
        )
        mean_rev = (
            f"{statistics.mean(a.reviewer_scores):.2f}"
            if a.reviewer_scores
            else "—"
        )
        if a.cost_seen == 0:
            cost_cell = "—"
        else:
            mean_cost = a.cost_sum / a.cost_seen
            prefix = "~$" if a.cost_stale_flag else "$"
            cost_cell = f"{prefix}{mean_cost:.4f}"
        retired = " (retired)" if not a.in_registry else ""
        lines.append(
            f"| `{a.alias}`{retired} | {a.provider} | {a.runs} | "
            f"{pass_rate:.0f}% | {p50:.1f} | {p95:.1f} | {mean_tokens} | "
            f"{mean_turns} | {mean_rev} | {cost_cell} |"
        )
    return "\n".join(lines) + "\n"


def write_leaderboard(
    runs_dir: Path,
    out_path: Path,
    *,
    prices_path: Path | None = None,
    prices: dict[str, PriceRow] | None = None,
    known_aliases: set[str] | None = None,
    since: datetime | None = None,
) -> Path:
    """`prices` (already loaded) wins over `prices_path`; with neither, no cost cells."""
    runs = load_runs(runs_dir)
    if since is not None:
        runs = [
            r
            for r in runs
            if r.get("ended_at") and datetime.fromisoformat(r["ended_at"]) >= since
        ]
    if prices is None:
        prices = load_prices(prices_path) if prices_path else {}
    aggs = aggregate(runs, prices=prices, known_aliases=known_aliases)

    starts: list[str] = [str(r["started_at"]) for r in runs if r.get("started_at")]
    ends: list[str] = [str(r["ended_at"]) for r in runs if r.get("ended_at")]
    md = render_markdown(
        aggs,
        range_start=min(starts) if starts else None,
        range_end=max(ends) if ends else None,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    return out_path


__all__ = [
    "PriceRow",
    "aggregate",
    "estimate_cost",
    "load_prices",
    "load_runs",
    "render_markdown",
    "write_leaderboard",
]


# Helper used by tests — exposes a deterministic recent-window cutoff.
def thirty_days_ago(today: date | None = None) -> date:
    return (today or date.today()) - timedelta(days=30)
