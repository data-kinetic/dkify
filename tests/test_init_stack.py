"""`dkify init` writes the gates and CI for the stack it finds (#269)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.pipeline import gates as gates_mod
from dkify.scaffold.stack import detect_stack

runner = CliRunner()
REPO = Path(__file__).resolve().parents[1]
GATES_TEMPLATE = REPO / "templates" / "scaffold" / "gates.yaml"


def _init(root: Path, monkeypatch, *extra: str):
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--no-runtime", "--no-interactive", *extra]
    )
    assert result.exit_code == 0, result.output
    return result


def _gates(root: Path) -> dict[str, str]:
    rows = yaml.safe_load((root / ".dk" / "gates.yaml").read_text())["gates"]
    return {row["name"]: row["command"] for row in rows}


def _ci(root: Path) -> dict:
    return yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text())


def _pnpm_repo(root: Path, scripts: dict | None = None) -> None:
    (root / "package.json").write_text(json.dumps(
        {"name": "web", "scripts": scripts if scripts is not None
         else {"lint": "eslint .", "test": "vitest", "build": "next build"}}
    ))
    (root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    (root / "tsconfig.json").write_text("{}\n")


@pytest.mark.parametrize(
    "files,stack",
    [
        ({"pyproject.toml": "[project]\nname='x'\n"}, "python"),
        ({"setup.cfg": "[metadata]\nname = x\n"}, "python"),
        ({"package.json": "{}", "pnpm-lock.yaml": ""}, "ts"),
        ({"package.json": "{}", "package-lock.json": "{}"}, "ts"),
        ({"package.json": "{}", "yarn.lock": ""}, "ts"),
        ({"package.json": "{}"}, "unknown"),          # no lockfile: not evidence enough
        ({"go.mod": "module x\n"}, "go"),
        ({}, "unknown"),
    ],
)
def test_the_stack_is_read_from_toolchain_files(tmp_path, files, stack):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    assert detect_stack(tmp_path).name == stack


def test_a_pnpm_repo_gets_node_gates_and_no_python_ones(tmp_path, monkeypatch):
    _pnpm_repo(tmp_path)
    _init(tmp_path, monkeypatch)

    gates = _gates(tmp_path)
    assert gates == {
        "eslint": "pnpm lint",
        "tsc": "pnpm tsc --noEmit",
        "vitest": "pnpm test --run",
        "jev": "python3 .dk/scripts/typesafe/jev_gate.py",
    }
    specs = gates_mod.load_gates(tmp_path)
    assert gates_mod.venv_findings(specs, tmp_path, env={}) == [], "nothing resolves via .dk/.venv"
    got = runner.invoke(app, ["config", "get", "gates.preset"])
    assert got.output.strip().splitlines()[-1] == "ts"

    ci = (tmp_path / ".github" / "workflows" / "ci.yml").read_text()
    assert "ruff" not in ci and "mypy" not in ci
    project = _ci(tmp_path)["jobs"]["project"]
    runs = [s.get("run", "") for s in project["steps"]]
    assert "pnpm install --frozen-lockfile" in runs
    assert {"pnpm lint", "pnpm tsc --noEmit", "pnpm test --run"} <= set(runs)

    # Idempotent: a fresh init has nothing pending, and upgrade leaves the gates alone.
    before = (tmp_path / ".dk" / "gates.yaml").read_bytes()
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (tmp_path / ".dk" / "gates.yaml").read_bytes() == before


def test_an_npm_repo_without_a_lint_script_gets_no_lint_gate(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": "jest"}}))
    (tmp_path / "package-lock.json").write_text("{}")
    _init(tmp_path, monkeypatch)

    assert _gates(tmp_path) == {
        "vitest": "npm test",
        "jev": "python3 .dk/scripts/typesafe/jev_gate.py",
    }
    text = (tmp_path / ".dk" / "gates.yaml").read_text()
    assert "eslint: not active — package.json has no `lint` script" in text


def test_a_go_repo_gets_go_gates(tmp_path, monkeypatch):
    (tmp_path / "go.mod").write_text("module x\n\ngo 1.22\n")
    _init(tmp_path, monkeypatch)

    assert _gates(tmp_path) == {
        "vet": "go vet ./...",
        "gotest": "go test ./...",
        "jev": "python3 .dk/scripts/typesafe/jev_gate.py",
    }
    runs = [s.get("run", "") for s in _ci(tmp_path)["jobs"]["project"]["steps"]]
    assert {"go vet ./...", "go test ./..."} <= set(runs)


def test_an_unknown_stack_ships_no_language_gate_and_says_why(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)

    assert _gates(tmp_path) == {"jev": "python3 .dk/scripts/typesafe/jev_gate.py"}
    text = (tmp_path / ".dk" / "gates.yaml").read_text()
    assert "found no stack it recognises" in text
    assert "  # - name: ruff" in text and "  # - name: eslint" in text and "  # - name: vet" in text
    assert "project" not in _ci(tmp_path)["jobs"]


def test_a_python_repo_gets_the_template_byte_for_byte(tmp_path, monkeypatch):
    """So its gates.yaml keeps matching REFRESH_UNTOUCHED_SEEDS and receives template fixes."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\nversion = '0'\n")
    _init(tmp_path, monkeypatch)
    assert (tmp_path / ".dk" / "gates.yaml").read_bytes() == GATES_TEMPLATE.read_bytes()


def test_upgrade_keeps_python_gates_in_a_node_repo_and_says_how_to_swap(tmp_path, monkeypatch):
    """The project's file: an existing project's gates are never re-targeted, only hinted at."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    _init(tmp_path, monkeypatch)
    (tmp_path / "pyproject.toml").unlink()   # the plan moved the repo to TypeScript
    _pnpm_repo(tmp_path)
    before = (tmp_path / ".dk" / "gates.yaml").read_bytes()

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output   # a hint, not drift
    assert "gates.preset ts" in " ".join(check.output.split())
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (tmp_path / ".dk" / "gates.yaml").read_bytes() == before
