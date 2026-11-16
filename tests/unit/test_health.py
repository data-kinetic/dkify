"""`dkify health`: six sections, one JSON shape, report-only (intent 860)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dkify import health


def test_the_six_sections_are_the_documented_keys(tmp_path: Path) -> None:
    data = health.report(tmp_path)
    assert data["schema"] == "dk.health.v1"
    assert set(data) == {"schema", "repo", *health.SECTIONS}


def test_a_repo_with_no_surface_still_reports(tmp_path: Path) -> None:
    data = health.report(tmp_path)
    for name in health.SECTIONS:
        assert data[name]["status"] in {"pass", "findings", "unavailable"}
        assert isinstance(data[name]["findings"], list)


def test_only_selects_one_section(tmp_path: Path) -> None:
    data = health.report(tmp_path, only=["docs"])
    assert set(data) == {"schema", "repo", "docs"}


def test_a_finding_never_changes_the_exit_code(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.md").write_text("[missing](nope.md)\n")
    monkeypatch.chdir(tmp_path)
    args = argparse.Namespace(only=None, scorecard=False)
    assert health.cmd_health(args) == 0


def test_a_broken_local_link_is_a_finding(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.md").write_text("[ok](page.md)\n[bad](nope.md)\n")
    (tmp_path / "docs" / "page.md").write_text("# page\n")
    section = health.docs(tmp_path)
    assert section["status"] == "findings"
    assert any("nope.md" in f["file"] for f in section["findings"])


def test_an_unknown_section_is_a_usage_error(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    args = argparse.Namespace(only="nope", scorecard=False)
    assert health.cmd_health(args) == 2
    assert "unknown section" in capsys.readouterr().err


def test_scorecard_is_derived_from_the_json(tmp_path: Path) -> None:
    data = health.report(tmp_path)
    text = health.scorecard(data)
    assert all(name in text for name in health.SECTIONS)


def test_the_health_command_is_registered() -> None:
    from dkify import cli

    parser = cli.build_parser()
    sub = next(action for action in parser._actions if getattr(action, "choices", None))
    assert "health" in sub.choices
