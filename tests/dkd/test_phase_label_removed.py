"""routes.by_phase_label is removed: a config that still sets it loads, is ignored, and
says so (DK-OS A2). [TESTE]"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkd.router import resolve
from dkd.tasks import parse_tasks_md
from tests.dkd._roster import SAMPLE_TASKS_PATH, roster, roster_raw


def _with_phase_routes() -> dict:
    raw = roster_raw()
    raw["routes"]["by_phase_label"] = {"User Story": "opus", "Polish": "no-such-alias"}
    return raw


def test_a_config_without_it_has_no_warnings() -> None:
    assert roster().load_warnings == ()


def test_a_config_that_sets_it_loads_and_warns() -> None:
    cfg = roster(_with_phase_routes())
    assert len(cfg.load_warnings) == 1
    assert "routes.by_phase_label" in cfg.load_warnings[0]
    assert "ignored" in cfg.load_warnings[0]
    assert not hasattr(cfg.routes, "by_phase_label")


def test_it_no_longer_changes_any_route() -> None:
    cfg = roster(_with_phase_routes())
    story = parse_tasks_md(
        "## Phase 3 — User Story 1 (P1)\n- [ ] T001 Implement the loader — `src/a.py`\n",
        feature="x",
    )[0]
    decision = resolve(story, cfg)
    assert (decision.alias, decision.predicate) == ("sonnet", "kind")


def test_dkd_route_prints_the_warning_on_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dkd.cli import app

    (tmp_path / ".dk" / "specs" / "sample").mkdir(parents=True)
    (tmp_path / ".dk" / "distributor.yaml").write_text(yaml.safe_dump(_with_phase_routes()))
    shutil.copyfile(SAMPLE_TASKS_PATH, tmp_path / ".dk" / "specs" / "sample" / "tasks.md")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["route", "--feature", "sample", "--json", "T002"])

    assert result.exit_code == 0, result.output
    assert "routes.by_phase_label" in result.stderr
    assert "by_phase_label" not in result.stdout
    # The warning's own remediation text is `[kind:<kind>]` / `[model:<alias>]` — the same
    # bracket-marker syntax Rich reads as console markup. Both examples must survive intact,
    # not be swallowed the way `--explain` output was before it escaped its own text.
    assert "[kind:" in result.stderr
    assert "[model:" in result.stderr
