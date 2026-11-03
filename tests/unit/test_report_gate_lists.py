"""`report review --ci`: a run's gate list against the local attempt's (FR-006, FR-009).

Nothing here touches the network: `gh` is a stub that prints prepared JSON, and the artifact is a real zip built in the
test, so the parsing path (zip → NDJSON → gate names) is exercised rather than mocked away.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from dkify import report

SHA = "a" * 40

STUB = """#!/bin/sh
if [ "$1" = "api" ]; then
  case "$2" in
    *"/artifacts?per_page=100") cat "$GH_LIST" ;;
    *"/artifacts/"*"/zip") cat "$GH_ZIP" ;;
    *"/actions/runs?head_sha="*) cat "$GH_RUNS" ;;
  esac
  exit 0
fi
exit 1
"""


def test_the_comparison_is_the_list_in_order():
    assert report.compare_gate_lists(["lint", "test"], ["lint", "test"])
    assert not report.compare_gate_lists(["lint", "test"], ["test", "lint"]), "order is part of the claim"
    assert not report.compare_gate_lists(["lint"], ["lint", "test"]), "a shorter list is not the same list"


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".dk" / "runs").mkdir(parents=True)
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/data-kinetic/dk.git"], cwd=tmp_path,
                   check=True)
    (tmp_path / ".dk" / "runs" / "tasks.jsonl").write_text(json.dumps({
        "feature": "006-replay-under-six", "task": "T001", "attempt": 1, "outcome": "done", "commit": SHA,
        "gates": [{"name": "lint", "passed": True}, {"name": "test", "passed": True}],
        "ts": "2026-11-02T18:00:00Z"}) + "\n")
    return tmp_path


def test_without_gh_nothing_is_comparable(project, tmp_path, monkeypatch):
    empty = tmp_path / "no-gh"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    data = report.review(project, ci=True)

    assert data["ci"]["not_comparable"] == "gh not available"
    assert data["gate_lists"][0]["equal"] is None
    assert data["gate_lists"][0]["local"] == ["lint", "test"]


def proof(project: Path, tmp_path: Path, monkeypatch, ci_gates: list[str]) -> None:
    """A stub `gh` that publishes one checkset artifact for SHA, and a run that took ten minutes."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    gh = bindir / "gh"
    gh.write_text(STUB)
    gh.chmod(0o755)
    bundle = tmp_path / "checkset.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("checkset-abc.json", json.dumps({"preset": "none", "gates": [{"name": g} for g in ci_gates]}))
    (tmp_path / "list.json").write_text(json.dumps({"artifacts": [
        {"id": 11, "name": "checkset-abc", "workflow_run": {"head_sha": SHA}}]}))
    (tmp_path / "runs.json").write_text(json.dumps({"workflow_runs": [
        {"created_at": "2026-11-02T18:00:00Z", "updated_at": "2026-11-02T18:10:00Z", "run_attempt": 1,
         "conclusion": "success"}]}))
    monkeypatch.setenv("GH_LIST", str(tmp_path / "list.json"))
    monkeypatch.setenv("GH_ZIP", str(bundle))
    monkeypatch.setenv("GH_RUNS", str(tmp_path / "runs.json"))
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")


def test_an_equal_list_is_reported_with_the_median_and_the_first_pass_ratio(project, tmp_path, monkeypatch):
    proof(project, tmp_path, monkeypatch, ["lint", "test"])

    data = report.review(project, ci=True)

    row = data["gate_lists"][0]
    assert row["equal"] is True and row["ci"] == ["lint", "test"]
    assert data["ci"]["runs"] == 1
    assert data["ci"]["median_seconds"] == 600.0
    assert data["ci"]["first_pass_green"] == 1.0


def test_a_different_list_is_unequal(project, tmp_path, monkeypatch):
    proof(project, tmp_path, monkeypatch, ["lint"])

    data = report.review(project, ci=True)

    assert data["gate_lists"][0]["equal"] is False


def test_the_cli_exits_on_the_comparison(project, tmp_path, monkeypatch):
    proof(project, tmp_path, monkeypatch, ["lint", "test"])
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home")}

    same = subprocess.run([sys.executable, "-m", "dkify", "--json", "report", "review", "--ci"], cwd=project,
                          env=env, capture_output=True, text=True, timeout=180)
    assert same.returncode == 0, same.stdout + same.stderr
    payload = next(json.loads(line) for line in same.stdout.splitlines()
                   if line.startswith("{") and '"event": "result"' in line)
    assert payload["gate_lists"][0]["equal"] is True

    proof(project, tmp_path, monkeypatch, ["lint"])
    different = subprocess.run([sys.executable, "-m", "dkify", "--json", "report", "review", "--ci"], cwd=project,
                               env=env, capture_output=True, text=True, timeout=180)
    assert different.returncode == 1, "an unequal gate list is a finding, not a pass"


def test_the_human_report_shows_the_comparison(project, tmp_path, monkeypatch):
    proof(project, tmp_path, monkeypatch, ["lint"])
    data = report.review(project, ci=True)

    text = report.review_markdown(data)

    assert "### Gate lists: local vs the commit's replay" in text
    assert "**differs**" in text and "replay: lint" in text
    assert "Replay median" in text and "600.0s" in text


def test_the_human_report_says_not_comparable_when_there_is_nothing_to_compare(project, tmp_path, monkeypatch):
    empty = tmp_path / "no-gh-human"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    text = report.review_markdown(report.review(project, ci=True))

    assert "not comparable — gh not available" in text
