"""M4: `dkify upgrade` hints when gates need a venv that is absent.

`venv_findings` already knows how to tell a venv-bound gate (one that resolves its tool
through `.dk/.venv` / `$DK_VENV`, or through `gate-changed.sh`) from a gate that doesn't
need one. `dkify upgrade` never consulted it, so a project could upgrade cleanly and
still have every task gate fail for an environment reason nobody was told about at the
one moment they were already looking at the terminal. The hint is bookkeeping — it must
never fail the upgrade, and a missing/invalid gates.yaml must print nothing.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from tests.conftest import make_fake_venv

runner = CliRunner()

HINT = "gates need"
REMEDY = "setup-runtime.sh"


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _init_project(tmp_path: Path) -> None:
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])


def _write_venv_bound_gate(project_root: Path) -> None:
    body = {"gates": [{"name": "pytest", "command": '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'}]}
    (project_root / ".dk" / "gates.yaml").write_text(yaml.safe_dump(body))


def test_upgrade_hints_when_a_venv_bound_gate_has_no_venv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    _write_venv_bound_gate(tmp_path)
    assert not (tmp_path / ".dk" / ".venv").exists()

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0
    assert HINT in result.output
    assert ".dk/.venv" in result.output
    assert REMEDY in result.output


def test_upgrade_says_nothing_when_the_venv_is_fully_built(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    _write_venv_bound_gate(tmp_path)
    make_fake_venv(tmp_path)

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0
    assert HINT not in result.output


def test_upgrade_says_nothing_with_no_venv_bound_gates_configured(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    (tmp_path / ".dk" / "gates.yaml").write_text(yaml.safe_dump({"gates": []}))
    assert not (tmp_path / ".dk" / ".venv").exists()

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0
    assert HINT not in result.output


def test_upgrade_says_nothing_with_gates_yaml_missing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    (tmp_path / ".dk" / "gates.yaml").unlink()
    assert not (tmp_path / ".dk" / ".venv").exists()

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0
    assert HINT not in result.output


def test_upgrade_says_nothing_over_an_invalid_gates_yaml(tmp_path, monkeypatch):
    """Malformed gates refuse migration without an unrelated venv hint or writes."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    (tmp_path / ".dk" / "gates.yaml").write_text("gates: [{name: pytest}\n")  # malformed YAML

    gates = tmp_path / ".dk/gates.yaml"
    config = tmp_path / ".dk/config.yaml"
    before = (gates.read_bytes(), config.read_bytes())
    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 1
    assert HINT not in result.output
    assert (gates.read_bytes(), config.read_bytes()) == before


def test_upgrade_exit_code_unchanged_by_the_hint(tmp_path, monkeypatch):
    """The hint is bookkeeping: it must not turn a clean upgrade non-zero."""
    monkeypatch.chdir(tmp_path)
    _init_project(tmp_path)
    _write_venv_bound_gate(tmp_path)

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0
