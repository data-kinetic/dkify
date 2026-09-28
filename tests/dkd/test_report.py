"""T072 — leaderboard aggregation, retired aliases, missing cost cells, stale flag."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from dkd.telemetry.report import (
    PriceRow,
    aggregate,
    estimate_cost,
    load_prices,
    load_runs,
    render_markdown,
    write_leaderboard,
)


def _run(
    *,
    alias: str,
    outcome: str = "done",
    score: int = 4,
    started: str = "2026-04-29T10:00:00+00:00",
    ended: str = "2026-04-29T10:00:30+00:00",
    tokens: dict[str, int] | None = None,
    turns: int = 5,
) -> dict[str, object]:
    return {
        "run_id": f"{started}-{alias}",
        "task_id": "T1",
        "feature": "x",
        "model": {"alias": alias, "id": "vendor/x", "provider": "nvidia"},
        "started_at": started,
        "ended_at": ended,
        "turns": turns,
        "tool_calls": [],
        "tokens": tokens or {"prompt": 1000, "completion": 500, "thinking": 0, "total": 1500},
        "files_touched": [],
        "gates": [],
        "outcome": outcome,
        "reviewer": {
            "model": "rev",
            "score": score,
            "approved": outcome == "done",
            "blockers": [],
            "nits": [],
        },
    }


def test_aggregate_pass_rate_and_percentiles() -> None:
    runs = [_run(alias="a"), _run(alias="a", outcome="gate_failed"), _run(alias="a")]
    aggs = aggregate(runs, known_aliases={"a"})
    assert aggs["a"].runs == 3
    assert aggs["a"].passes == 2
    assert aggs["a"].in_registry is True


def test_retired_alias_flagged() -> None:
    runs = [_run(alias="ghost")]
    aggs = aggregate(runs, known_aliases={"current"})
    assert aggs["ghost"].in_registry is False
    md = render_markdown(aggs, range_start=None, range_end=None)
    assert "(retired)" in md


def test_no_runs_renders_empty_window() -> None:
    md = render_markdown({}, range_start=None, range_end=None)
    assert "No runs in window" in md


def test_estimate_cost_missing_returns_none() -> None:
    cost, stale = estimate_cost({"prompt": 100, "completion": 100}, None)
    assert cost is None and stale is False


def test_estimate_cost_stale_flag() -> None:
    fresh = PriceRow(prompt=1.0, completion=2.0, thinking=0.0, last_verified=date.today())
    stale = PriceRow(prompt=1.0, completion=2.0, thinking=0.0, last_verified=date(2020, 1, 1))
    _, fresh_flag = estimate_cost({"prompt": 1_000_000, "completion": 0}, fresh)
    cost, stale_flag = estimate_cost({"prompt": 1_000_000, "completion": 0}, stale)
    assert fresh_flag is False
    assert stale_flag is True
    assert cost == 1.0


def test_write_leaderboard_end_to_end(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    big_tokens = {
        "prompt": 2_000_000,
        "completion": 1_000_000,
        "thinking": 0,
        "total": 3_000_000,
    }
    (runs_dir / "r1.json").write_text(
        json.dumps(_run(alias="alpha", tokens=big_tokens)),
        encoding="utf-8",
    )
    (runs_dir / "r2.json").write_text(json.dumps(_run(alias="beta")), encoding="utf-8")

    prices = tmp_path / "prices.yaml"
    prices.write_text(
        "alpha:\n"
        "  prompt_per_mtok: 1.0\n"
        "  completion_per_mtok: 2.0\n"
        "  thinking_per_mtok: 0.0\n"
        f"  last_verified: {date.today().isoformat()}\n",
        encoding="utf-8",
    )

    out = tmp_path / "leaderboard.md"
    write_leaderboard(
        runs_dir,
        out,
        prices_path=prices,
        known_aliases={"alpha", "beta"},
    )
    md = out.read_text(encoding="utf-8")
    # alpha had 2M prompt + 1M completion → cost = 2*1 + 1*2 = $4.00, fresh price → no ~
    assert "alpha" in md
    assert "$4.0000" in md
    assert "~$" not in md
    # beta has no price row → "—"
    assert "| `beta`" in md
    assert "—" in md  # at least the beta cost cell renders as em dash


def test_load_prices_round_trips(tmp_path: Path) -> None:
    p = tmp_path / "prices.yaml"
    p.write_text(
        "x:\n"
        "  prompt_per_mtok: 0.5\n"
        "  completion_per_mtok: 1.0\n"
        "  thinking_per_mtok: 2.0\n"
        "  last_verified: 2026-04-01\n",
        encoding="utf-8",
    )
    rows = load_prices(p)
    assert rows["x"].prompt == 0.5
    assert rows["x"].last_verified == date(2026, 4, 1)


def test_load_runs_skips_transcript_jsonl(tmp_path: Path) -> None:
    (tmp_path / "r1.json").write_text(json.dumps(_run(alias="a")), encoding="utf-8")
    (tmp_path / "r1.transcript.jsonl").write_text("not-json\n", encoding="utf-8")
    out = load_runs(tmp_path)
    # transcript files have .jsonl extension — load_runs only globs *.json
    assert len(out) == 1
