"""DK-OS acceptance: `dkd route --explain` gives every row of a sample tasks.md its
kind-appropriate alias, before and after `dkd allocate`. [TESTE]"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from tests._roster import KIND_ROUTES, ROSTER_PATH, SAMPLE_KINDS, SAMPLE_TASKS_PATH, roster_raw

EXPECTED = {tid: KIND_ROUTES[kind] for tid, kind in SAMPLE_KINDS.items()}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".dk" / "specs" / "sample").mkdir(parents=True)
    shutil.copyfile(ROSTER_PATH, tmp_path / ".dk" / "distributor.yaml")
    shutil.copyfile(SAMPLE_TASKS_PATH, tmp_path / ".dk" / "specs" / "sample" / "tasks.md")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _route_all() -> dict[str, dict]:
    from dkd.cli import app

    rows = {}
    for task_id in SAMPLE_KINDS:
        result = CliRunner().invoke(
            app, ["route", "--feature", "sample", "--explain", "--json", task_id]
        )
        assert result.exit_code == 0, result.output
        rows[task_id] = json.loads(result.stdout)
    return rows


def _aliases(rows: dict[str, dict]) -> dict[str, str]:
    return {tid: row["implementer"]["alias"] for tid, row in rows.items()}


def test_every_row_routes_by_kind_before_and_after_allocate(project: Path) -> None:
    from dkd.cli import app

    before = _route_all()
    assert _aliases(before) == EXPECTED

    result = CliRunner().invoke(app, ["allocate", "sample"])
    assert result.exit_code == 0, result.output
    assert (project / ".dk" / "specs" / "sample" / "tasks.routing.json").is_file()

    after = _route_all()
    assert _aliases(after) == EXPECTED
    assert {row["implementer"]["predicate"] for row in after.values()} == {"recommendation"}


def test_add_code_review_checklist_goes_to_an_implementer(project: Path) -> None:
    row = _route_all()["T003"]
    assert row["kind"] == "code"
    assert row["implementer"]["alias"] == "sonnet"
    assert row["reviewer"]["alias"] == "judge"


def test_explain_says_where_the_kind_came_from(project: Path) -> None:
    from dkd.cli import app

    result = CliRunner().invoke(app, ["route", "--feature", "sample", "--explain", "T008"])
    assert result.exit_code == 0, result.output
    assert "by_task_kind['docs'] = docs (kind from marker)" in " ".join(result.stdout.split())


def test_explain_keeps_the_marker_bracket_literal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The human `--explain` line prints `[model:flash]` literally.

    Rich reads a bare `[model:flash]` as console markup and swallows it, so the pin the
    marker predicate is named for silently vanished from `--explain` output. Escaping the
    explanation text before printing keeps it visible.
    """
    from dkd.cli import app

    (tmp_path / ".dk" / "specs" / "sample").mkdir(parents=True)
    shutil.copyfile(ROSTER_PATH, tmp_path / ".dk" / "distributor.yaml")
    (tmp_path / ".dk" / "specs" / "sample" / "tasks.md").write_text(
        "# Tasks: sample\n\n## Phase 1 — Setup\n\n"
        "- [ ] T001 [model:flash] Do a thing — `src/a.py`\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["route", "--feature", "sample", "--explain", "T001"])

    assert result.exit_code == 0, result.output
    assert "[model:flash]" in result.stdout


def test_reviewer_skip_message_keeps_the_marker_bracket_literal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The "reviewer: (skipped — ...)" line also prints a literal bracket marker.

    `resolve_reviewer`'s own "no reviewer configured" message names `[reviewer:<alias>]`,
    the same bracket-marker syntax Rich reads as console markup. Same bug class as the
    `--explain` and `load_warnings` prints; same fix.
    """
    from dkd.cli import app

    raw = roster_raw()
    del raw["routes"]["by_task_kind"]["review"]
    (tmp_path / ".dk" / "specs" / "sample").mkdir(parents=True)
    (tmp_path / ".dk" / "distributor.yaml").write_text(yaml.safe_dump(raw))
    (tmp_path / ".dk" / "specs" / "sample" / "tasks.md").write_text(
        "# Tasks: sample\n\n## Phase 1 — Setup\n\n"
        "- [ ] T001 Do a thing — `src/a.py`\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["route", "--feature", "sample", "T001"])

    assert result.exit_code == 0, result.output
    assert "[reviewer:" in result.stdout
