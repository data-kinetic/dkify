"""Item 12 — `dkd report` prices runs from the project's real table, `.dk/prices.yaml`."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

import dkd.cli as cli
from dkd.config import DistributorConfig
from tests.dkd._config import CONFIG_PATH

_STUB = "# NOT THE PRICE TABLE. It lives at `.dk/prices.yaml`.\n"


def _run(alias: str) -> dict[str, object]:
    return {
        "run_id": f"r-{alias}", "task_id": "T1", "feature": "x",
        "model": {"alias": alias, "id": "vendor/x", "provider": "openrouter"},
        "started_at": "2026-09-20T10:00:00+00:00", "ended_at": "2026-09-20T10:00:30+00:00",
        "turns": 3, "tool_calls": [],
        "tokens": {"prompt": 1_000_000, "completion": 1_000_000, "thinking": 0,
                   "total": 2_000_000},
        "files_touched": [], "gates": [], "outcome": "done", "reviewer": None,
    }


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str]:
    config = DistributorConfig.load(CONFIG_PATH)
    alias = config.routes.default
    runs = tmp_path / ".dk" / "telemetry" / "runs"
    runs.mkdir(parents=True)
    (runs / "r1.json").write_text(json.dumps(_run(alias)), encoding="utf-8")
    vendored = tmp_path / ".dk" / "distributor"
    vendored.mkdir(parents=True)
    (vendored / "prices.yaml").write_text(_STUB, encoding="utf-8")
    monkeypatch.setattr(cli, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "_load_config_and_env", lambda root: config)
    return tmp_path, alias


def test_report_costs_runs_from_dk_prices_yaml(project: tuple[Path, str]) -> None:
    root, alias = project
    (root / ".dk" / "prices.yaml").write_text(
        "_meta:\n  last_synced: 2026-09-20\n"
        f"{alias}:\n"
        "  prompt_per_mtok: 0.30\n"
        "  completion_per_mtok: 1.20\n"
        "  thinking_per_mtok: 1.20\n"
        f"  last_verified: {date.today().isoformat()}\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(cli.app, ["report"])
    assert result.exit_code == 0, result.output
    md = (root / ".dk" / "telemetry" / "leaderboard.md").read_text(encoding="utf-8")
    # 1M prompt at $0.30 + 1M completion at $1.20.
    assert "$1.5000" in md


def test_report_without_any_price_table_shows_no_cost(project: tuple[Path, str]) -> None:
    root, alias = project
    result = CliRunner().invoke(cli.app, ["report"])
    assert result.exit_code == 0, result.output
    md = (root / ".dk" / "telemetry" / "leaderboard.md").read_text(encoding="utf-8")
    row = next(line for line in md.splitlines() if f"`{alias}`" in line)
    assert row.rstrip().endswith("| — |")
