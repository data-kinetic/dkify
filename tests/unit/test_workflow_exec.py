"""`dkify workflow run`: the dispatch, the record, and the dry run — no model call anywhere."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from dkify import __version__, cli

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "agents" / "agent.py"
CONFIG = """agents = ["omp"]

[lanes.fast]
omp = "fast-model"

[lanes.mid]
omp = "mid-model"
"""


def path_with(monkeypatch: pytest.MonkeyPatch, bindir: Path) -> None:
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")


def agent_bin(tmp_path: Path, *names: str) -> Path:
    """A bin directory holding the fake agent under each of `names`."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in names:
        target = bindir / name
        shutil.copy2(FIXTURE, target)
        target.chmod(0o755)
    return bindir


def root_with(tmp_path: Path, gates: tuple[str, ...] = ("true", "true"),
              on_failure: str = "stop", config: str = CONFIG) -> Path:
    root = tmp_path / "app"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text(config)
    steps = "".join(
        f"  - id: step-{index}\n"
        "    agent: fast\n"
        f"    task: do step {index}\n"
        "    inputs: []\n"
        f"    gate: {json.dumps(gate)}\n"
        f"    on_failure: {on_failure}\n"
        "    budget:\n"
        "      minutes: 5\n"
        for index, gate in enumerate(gates, 1))
    (root / "workflow.yaml").write_text(f"name: demo\nversion: 0.1.0\nsteps:\n{steps}")
    return root


def record(root: Path) -> dict:
    [file] = root.glob(".dk/runs/*/workflow.json")
    return json.loads(file.read_text())


def calls(path: Path) -> list[list[str]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_each_step_is_dispatched_once_and_recorded(tmp_path, monkeypatch):
    root = root_with(tmp_path)
    log = tmp_path / "argv.jsonl"
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_RECORD", str(log))
    assert cli.main(["workflow", "run", str(root)]) == 0
    run = record(root)
    assert [(row["step"], row["state"], row["exit"]) for row in run["steps"]] == [
        ("step-1", "ran", 0), ("step-2", "ran", 0)]
    assert [(row["agent"], row["model"], row["kind"], row["attempts"], row["reason"])
            for row in run["steps"]] == [
        ("omp", "fast-model", None, 1, None), ("omp", "fast-model", None, 1, None)]
    assert all(row["seconds"] >= 0 for row in run["steps"])
    assert run["executor"]["dkify"] == __version__
    assert [call[2] for call in calls(log)] == ["do step 1", "do step 2"]


def test_a_failed_gate_fails_the_step_and_stops_the_run(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true", "exit 1", "true"))
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    rows = record(root)["steps"]
    assert [(row["step"], row["state"], row["reason"]) for row in rows] == [
        ("step-1", "ran", None), ("step-2", "failed", "gate"), ("step-3", "skipped", None)]
    assert rows[1]["exit"] == 1
    assert (rows[2]["attempts"], rows[2]["exit"], rows[2]["agent"]) == (0, None, "omp")


def test_a_failing_agent_fails_the_step_without_its_gate(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true",))
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_EXIT", "2")
    assert cli.main(["workflow", "run", str(root)]) == 1
    [row] = record(root)["steps"]
    assert (row["state"], row["exit"], row["reason"]) == ("failed", 2, "runner")


def test_the_dry_run_prints_the_plan_and_writes_nothing(tmp_path, monkeypatch, capsys):
    root = root_with(tmp_path)
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "1. step-1 — fast/omp (fast-model) — task do step 1 — gate true" in out
    assert not (root / ".dk" / "runs").exists()


def test_the_stub_calls_no_agent(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true", "exit 1"))
    log = tmp_path / "argv.jsonl"
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_RECORD", str(log))
    assert cli.main(["workflow", "run", str(root), "--stub"]) == 1
    assert calls(log) == []
    assert [row["state"] for row in record(root)["steps"]] == ["ran", "failed"]


def test_a_refused_plan_writes_no_record(tmp_path, monkeypatch):
    root = root_with(tmp_path, config='agents = ["omp"]\n')
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    assert not (root / ".dk" / "runs").exists()
