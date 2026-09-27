"""Installed agent surfaces retain the clarification recovery policy. [NOLOG]"""

import json
import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app


def test_scaffold_delivers_clarification_policy_to_goose(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    result = CliRunner().invoke(app, [
        "init", "feedback", "--ai", "goose", "--profile", "full", "--no-git",
        "--no-interactive", "--distributor", "off",
    ])
    assert result.exit_code == 0, result.output
    from dkify.command_bodies import body as command_body
    canonical = command_body(tmp_path, "dk-clarify").text
    recipe = yaml.safe_load((tmp_path / ".goose/recipes/dk-clarify.yaml").read_text())
    surface = json.dumps(recipe)
    for policy in (
        "dkify_mode: auto", "autonomous assumption", "resolved_blockers",
        "questions_resolved", "memory/blockers.md", "actual pending question",
        "A headless process or `dk_result_path` alone does not authorize",
    ):
        assert policy in canonical
        assert policy in surface


def test_new_feature_memory_has_real_lines_and_no_inherited_answers(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    result = CliRunner().invoke(app, [
        "init", "feedback", "--ai", "goose", "--profile", "full", "--no-git",
        "--no-interactive", "--distributor", "off",
    ])
    assert result.exit_code == 0, result.output
    previous = tmp_path / ".dk/specs/001-previous"
    previous.mkdir(parents=True)
    (previous / "spec.md").write_text("## Clarifications\n### Session 2026-09-11\nQ: Old policy? A: yes\n")
    script = tmp_path / ".dk/scripts/bash/create-new-feature.sh"
    created = subprocess.run(
        ["bash", str(script), str(previous / "spec.md"), "--json", "--short-name", "fresh", "Fresh feature"],
        check=True, capture_output=True, text=True,
    )
    paths = json.loads(created.stdout)
    feature = Path(paths["SPEC_FILE"]).parent
    assert "Old policy" not in (feature / "spec.md").read_text()
    changelog = (feature / "memory/changelog.md").read_text()
    assert "\n## Session " in changelog
    assert "\n- Feature created: fresh\n" in changelog
    assert r"\n" not in changelog
    from dkify.command_bodies import body as command_body
    specify = command_body(tmp_path, "dk-specify").text
    plan = command_body(tmp_path, "dk-plan").text
    assert "Do not copy another feature's Q&A" in specify
    assert "Never replace the entire file" in plan
    assert "Current Stage" in plan and "run ledger" in plan
