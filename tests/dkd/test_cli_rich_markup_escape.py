"""Unescaped Rich prints (DK-OS PR 3, silent failures): `cmd_bench` and `cmd_report`
interpolate a `Path` straight into an f-string passed to `console.print`. Rich reads the
string as markup, so a path segment shaped like `[x]` (a real bracketed task/story marker
convention elsewhere in this codebase, e.g. `[model:alias]`, `[P]`) is silently swallowed
from the printed line rather than shown — the exact "silent failure" this PR is about.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import dkd.cli as cli
from dkd.config import DistributorConfig
from tests.dkd._config import CONFIG_PATH


def _run(alias: str) -> dict[str, object]:
    return {
        "run_id": f"r-{alias}", "task_id": "T1", "feature": "x",
        "model": {"alias": alias, "id": "vendor/x", "provider": "openrouter"},
        "started_at": "2026-09-20T10:00:00+00:00", "ended_at": "2026-09-20T10:00:30+00:00",
        "turns": 3, "tool_calls": [],
        "tokens": {"prompt": 100, "completion": 100, "thinking": 0, "total": 200},
        "files_touched": [], "gates": [], "outcome": "done", "reviewer": None,
    }


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str]:
    config = DistributorConfig.load(CONFIG_PATH)
    alias = config.routes.default
    runs = tmp_path / ".dk" / "telemetry" / "runs"
    runs.mkdir(parents=True)
    (runs / "r1.json").write_text(json.dumps(_run(alias)), encoding="utf-8")
    monkeypatch.setattr(cli, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "_load_config_and_env", lambda root: config)
    return tmp_path, alias


def test_report_out_path_with_brackets_is_not_swallowed(project: tuple[Path, str]) -> None:
    """`cmd_report`'s `console.print(f"[green]wrote[/green] {written}")` must escape
    `written` — a `[x]`-shaped path segment used to vanish from the printed line
    entirely rather than merely render oddly."""
    root, _alias = project
    out_dir = root / "reports[x]"
    out_dir.mkdir()
    out_path = out_dir / "leaderboard.md"

    result = CliRunner().invoke(cli.app, ["report", "--out", str(out_path)])

    assert result.exit_code == 0, result.output
    assert out_path.is_file()
    # Rich wraps long lines at the console width by inserting a bare newline
    # mid-path (no space); strip those, don't join with spaces, or the path
    # comparison would itself be corrupted.
    unwrapped = result.output.replace("\n", "")
    assert "reports[x]" in unwrapped
    assert str(out_path) in unwrapped
