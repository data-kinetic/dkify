"""`dkify init` writes the gates and CI for the stack it finds (#269), and CI that reaches
dkify's make targets when the repo's Makefile is its own (#417)."""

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
    return {row.name: row.command for row in gates_mod.load_gates(root)}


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


def test_a_python_repo_inherits_the_packaged_gates(tmp_path, monkeypatch):
    """Fresh Python projects explicitly inherit the effective packaged gate list."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\nversion = '0'\n")
    _init(tmp_path, monkeypatch)
    from dkify.config import layered
    raw = yaml.safe_load((tmp_path / ".dk/gates.yaml").read_text())
    assert raw["_dk"]["inherit"] == "defaults"
    assert layered.inputs("gates", tmp_path / ".dk/gates.yaml", raw, {})[0] == yaml.safe_load(GATES_TEMPLATE.read_text())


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


# ---------- #417: a repo whose Makefile is its own ----------

def _guard(ci: dict) -> str:
    return next(s["run"] for s in ci["jobs"]["test"]["steps"]
                if s.get("name") == "The suite guard still refuses an unregistered suite")


def test_a_foreign_makefile_gets_ci_that_calls_only_dkify_targets(tmp_path, monkeypatch):
    (tmp_path / "Makefile").write_text("test:\n\t./scripts/test-model.sh\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    _init(tmp_path, monkeypatch)

    assert "include .dk/make/common.mk" not in (tmp_path / "Makefile").read_text()
    ci = _ci(tmp_path)
    runs = [s.get("run", "") for job in ci["jobs"].values() for s in job["steps"]]
    make_calls = [line.strip() for run in runs for line in run.splitlines()
                  if line.strip().startswith(("make ", "out=$(make "))]
    assert make_calls, runs
    assert all('-f "$RUNNER_TEMP/dk.mk"' in call for call in make_calls), make_calls

    # And the wired entry really reaches dkify's guard: run the two steps as CI would.
    env = {**os.environ, "RUNNER_TEMP": str(tmp_path / "runner")}
    (tmp_path / "runner").mkdir()
    wire = next(s["run"] for s in ci["jobs"]["test"]["steps"]
                if s.get("name", "").startswith("Wire dkify's make targets"))
    subprocess.run(["bash", "-ec", wire], cwd=tmp_path, env=env, check=True)
    guard = subprocess.run(["bash", "-ec", _guard(ci)], cwd=tmp_path, env=env,
                           capture_output=True, text=True)
    assert guard.returncode == 0, guard.stdout + guard.stderr
    assert "correctly refused" in guard.stdout


def test_the_suite_guard_fails_when_there_is_no_lint_suites_target(tmp_path):
    """The vacuous pass: make exits 2 on "No rule to make target", and the guard used to
    accept any non-zero exit as the refusal it was looking for."""
    shipped = yaml.safe_load((REPO / "templates" / "scaffold" / "github-ci.yml").read_text())
    (tmp_path / "Makefile").write_text("test:\n\ttrue\n")
    guard = subprocess.run(["bash", "-ec", _guard(shipped)], cwd=tmp_path,
                           capture_output=True, text=True)
    assert guard.returncode != 0, guard.stdout
    assert "did not refuse" in guard.stdout


def test_a_dkify_makefile_keeps_plain_make(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    ci = (tmp_path / ".github" / "workflows" / "ci.yml").read_text()
    assert "run: make test" in ci
    assert "dk.mk" not in ci


# ---------- fix round 1 ----------

import pytest as _pytest  # noqa: E402


@_pytest.mark.parametrize(
    "extra,expected",
    [
        ({}, "yarn install --frozen-lockfile"),
        ({".yarnrc.yml": "nodeLinker: node-modules\n"}, "yarn install --immutable"),
        ({"__packageManager__": "yarn@4.1.0"}, "yarn install --immutable"),
    ],
    ids=["classic", "berry-yarnrc", "berry-packageManager"],
)
def test_yarn_ci_installs_are_frozen(tmp_path, monkeypatch, extra, expected):
    """Bugbot: a plain `yarn install` re-resolves in CI instead of failing on a stale lock."""
    pkg = {"name": "web", "scripts": {"lint": "eslint ."}}
    if "__packageManager__" in extra:
        pkg["packageManager"] = extra.pop("__packageManager__")
    (tmp_path / "package.json").write_text(json.dumps(pkg))
    (tmp_path / "yarn.lock").write_text("")
    for name, text in extra.items():
        (tmp_path / name).write_text(text)
    _init(tmp_path, monkeypatch)
    runs = [s.get("run", "") for s in _ci(tmp_path)["jobs"]["project"]["steps"]]
    assert expected in runs, runs


@_pytest.mark.parametrize("stack", ["pnpm", "go", "unknown"])
def test_no_python_template_nag_for_other_stacks(tmp_path, monkeypatch, stack):
    """Important 2: every upgrade told a TS/Go/unknown project to compare its gates.yaml with
    the PYTHON template."""
    if stack == "pnpm":
        _pnpm_repo(tmp_path)
    elif stack == "go":
        (tmp_path / "go.mod").write_text("module x\n")
    _init(tmp_path, monkeypatch)
    for _ in range(2):
        result = runner.invoke(app, ["upgrade"])
        assert result.exit_code == 0, result.output
        assert "kept your .dk/gates.yaml" not in result.output, result.output


@_pytest.mark.parametrize(
    "files", [{"package.json": "{}", "bun.lockb": ""}, {"go.work": "go 1.22\n"}],
    ids=["bun", "go.work"],
)
def test_bun_and_a_bare_go_work_are_unknown(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    assert detect_stack(tmp_path).name == "unknown"
