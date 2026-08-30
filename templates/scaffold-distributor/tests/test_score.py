"""T232 — score-table aggregator."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from dkd.score import build_table, candidates_for_kind
from dkd.telemetry.report import PriceRow


def _run(
    *,
    alias: str,
    task_id: str = "T010",
    outcome: str = "done",
    started: str = "2026-05-01T10:00:00+00:00",
    ended: str = "2026-05-01T10:00:30+00:00",
    score: int = 4,
    tokens: dict | None = None,
) -> dict:
    return {
        "run_id": f"{ended}-{task_id}-{alias}",
        "task_id": task_id,
        "feature": "001-distributor",
        "model": {"alias": alias, "id": "vendor/x", "provider": "nvidia"},
        "started_at": started,
        "ended_at": ended,
        "turns": 3,
        "tool_calls": [],
        "tokens": tokens or {"prompt": 1000, "completion": 200, "thinking": 0, "total": 1200},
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


def _write_runs(runs_dir: Path, runs: list[dict]) -> None:
    runs_dir.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(runs):
        (runs_dir / f"r{i}.json").write_text(json.dumps(r), encoding="utf-8")


def _make_specs_dir(tmp_path: Path) -> Path:
    """Synthesize .dk/specs/001-distributor/tasks.md so kind_for_task_id resolves."""
    specs = tmp_path / "specs"
    feat = specs / "001-distributor"
    feat.mkdir(parents=True)
    (feat / "tasks.md").write_text(
        "# Tasks\n\n## Phase 3 — US-1\n\n- [ ] T010 Implement `src/foo.py` to do X.\n",
        encoding="utf-8",
    )
    return specs


def test_build_table_groups_by_alias_and_kind(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    specs_dir = _make_specs_dir(tmp_path)
    _write_runs(runs_dir, [_run(alias="alpha"), _run(alias="alpha"), _run(alias="beta")])
    table = build_table(runs_dir, specs_dir)
    # Both runs of alpha for T010 (kind=code) bucket together.
    assert ("alpha", "code") in table
    assert ("beta", "code") in table
    assert table[("alpha", "code")].n == 2


def test_build_table_unknown_kind_when_source_row_missing(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    specs_dir = _make_specs_dir(tmp_path)  # only T010 exists
    _write_runs(runs_dir, [_run(alias="alpha", task_id="T999")])
    table = build_table(runs_dir, specs_dir)
    assert ("alpha", "unknown") in table


def test_build_table_since_filter(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    specs_dir = _make_specs_dir(tmp_path)
    apr = ("2026-04-01T10:00:00+00:00", "2026-04-01T10:00:30+00:00")
    may = ("2026-05-01T10:00:00+00:00", "2026-05-01T10:00:30+00:00")
    _write_runs(
        runs_dir,
        [
            _run(alias="alpha", started=apr[0], ended=apr[1]),
            _run(alias="alpha", started=may[0], ended=may[1]),
        ],
    )
    cutoff = datetime.fromisoformat("2026-04-15T00:00:00+00:00")
    table = build_table(runs_dir, specs_dir, since=cutoff)
    # Only the May run survives the cutoff.
    assert table[("alpha", "code")].n == 1


def test_build_table_pass_rate(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    specs_dir = _make_specs_dir(tmp_path)
    _write_runs(
        runs_dir,
        [
            _run(alias="alpha"),  # done
            _run(alias="alpha", outcome="gate_failed"),
            _run(alias="alpha"),  # done
        ],
    )
    table = build_table(runs_dir, specs_dir)
    cell = table[("alpha", "code")]
    assert cell.n == 3
    assert abs(cell.pass_rate - (2 / 3)) < 1e-6


def test_candidates_for_kind_floor_and_cold_start(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    specs_dir = _make_specs_dir(tmp_path)
    _write_runs(
        runs_dir,
        # alpha: 5 runs, 100% pass — eligible
        [_run(alias="alpha") for _ in range(5)]
        # beta: 5 runs, 60% pass — fails the floor
        + [_run(alias="beta") for _ in range(3)]
        + [_run(alias="beta", outcome="reviewer_rejected") for _ in range(2)]
        # gamma: 3 runs, 100% pass — fails cold-start
        + [_run(alias="gamma") for _ in range(3)],
    )
    table = build_table(runs_dir, specs_dir)
    candidates = candidates_for_kind(
        table, kind="code", pass_rate_floor=0.80, cold_start_min_runs=5
    )
    aliases = [c.alias for c in candidates]
    assert "alpha" in aliases  # eligible
    assert "beta" not in aliases  # below floor
    assert "gamma" not in aliases  # below cold start


def test_candidates_sorted_cheapest_first(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    specs_dir = _make_specs_dir(tmp_path)
    _write_runs(runs_dir, [_run(alias=a) for a in ("alpha", "beta") for _ in range(5)])
    today = date.today()
    table = build_table(
        runs_dir,
        specs_dir,
        prices={
            "alpha": PriceRow(prompt=10.0, completion=10.0, thinking=0.0, last_verified=today),
            "beta": PriceRow(prompt=1.0, completion=1.0, thinking=0.0, last_verified=today),
        },
    )
    candidates = candidates_for_kind(
        table, kind="code", pass_rate_floor=0.80, cold_start_min_runs=5
    )
    # beta is 10x cheaper -> ranks first
    assert [c.alias for c in candidates] == ["beta", "alpha"]


def test_empty_runs_dir_returns_empty_table(tmp_path: Path) -> None:
    table = build_table(tmp_path / "missing", tmp_path / "specs")
    assert table == {}
