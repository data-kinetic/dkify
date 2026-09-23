"""`setup-runtime.sh` survives an offline pip self-upgrade and installs the project. [NOLOG]

Hermetic: `PYTHON` points at a fake interpreter that logs every call, builds a "venv" that is
a copy of itself, answers `-m pip` from the log instead of the network, and hands everything
else (`-c`, stdin scripts) to the real interpreter running this suite. So these tests read
exactly what the script asked pip to install, and never install anything.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")

SCRIPT = Path(__file__).resolve().parents[1] / "templates" / "scripts" / "setup-runtime.sh"

_FAKE_PYTHON = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_PY_LOG"
if [[ "${1:-}" == "-m" && "${2:-}" == "venv" ]]; then
  mkdir -p "$3/bin"; cp "$0" "$3/bin/python"; chmod +x "$3/bin/python"; exit 0
fi
if [[ "${1:-}" == "-m" && "${2:-}" == "pip" ]]; then
  if [[ -n "${FAKE_PIP_FAIL:-}" && "$*" == *"$FAKE_PIP_FAIL"* ]]; then
    echo "ERROR: network is unreachable" >&2; exit 1
  fi
  exit 0
fi
if [[ "${1:-}" == "--version" ]]; then echo "Python 3.12.0"; exit 0; fi
exec "$REAL_PYTHON" "$@"
"""


def _project(tmp_path: Path, pyproject: str | None = None) -> Path:
    root = tmp_path / "proj"
    scripts = root / ".dk" / "scripts" / "bash"
    scripts.mkdir(parents=True)
    shutil.copy2(SCRIPT, scripts / "setup-runtime.sh")
    if pyproject is not None:
        (root / "pyproject.toml").write_text(pyproject)
    return root


def _run(tmp_path: Path, root: Path, **env: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    fake = tmp_path / "fake-python"
    fake.write_text(_FAKE_PYTHON)
    fake.chmod(0o755)
    log = tmp_path / "py.log"
    proc = subprocess.run(
        ["bash", str(root / ".dk" / "scripts" / "bash" / "setup-runtime.sh")],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHON": str(fake), "REAL_PYTHON": sys.executable,
             "FAKE_PY_LOG": str(log), **env},
        timeout=60,
    )
    lines = log.read_text().splitlines() if log.exists() else []
    return proc, [line for line in lines if line.startswith("-m pip install")]


_WITH_DEV = '[project]\nname = "demo"\nversion = "0"\n[project.optional-dependencies]\ndev = ["pytest"]\n'
_NO_DEV = '[project]\nname = "demo"\nversion = "0"\n'
_BUILD_ONLY = '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'
_TOOL_ONLY = '[tool.ruff]\nline-length = 100\n'


def test_an_offline_pip_self_upgrade_does_not_stop_the_build(tmp_path):
    root = _project(tmp_path)
    proc, installs = _run(tmp_path, root, FAKE_PIP_FAIL="--upgrade pip")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert any("ruff mypy pytest" in line for line in installs)


def test_gate_tools_that_cannot_install_fail_with_a_sentence_naming_them(tmp_path):
    root = _project(tmp_path)
    proc, _ = _run(tmp_path, root, FAKE_PIP_FAIL="ruff mypy pytest")

    # Pinned to exactly 1 (not merely non-zero): `dkify init`'s runtime_setup maps this
    # script's exit codes to a message, per the header's documented interface, and a test
    # that only asserted != 0 would not notice the mapping slip to the wrong code.
    assert proc.returncode == 1
    assert "gate tools" in proc.stderr
    assert "setup-runtime.sh" in proc.stderr


@pytest.mark.parametrize(
    "pyproject,suffix",
    [(_WITH_DEV, "[dev]"), (_NO_DEV, ""), (_BUILD_ONLY, "")],
    ids=["dev-extra", "no-extra", "build-system-only"],
)
def test_an_installable_project_is_installed_editable_into_the_venv(tmp_path, pyproject, suffix):
    """#261: the pytest gate imports the code under test, so the project must be in the venv."""
    root = _project(tmp_path, pyproject)
    proc, installs = _run(tmp_path, root)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"-m pip install --quiet -e {root}{suffix}" in installs
    tools = next(i for i, line in enumerate(installs) if "ruff mypy pytest" in line)
    project = installs.index(f"-m pip install --quiet -e {root}{suffix}")
    assert tools < project, "the gate tools go in first, so a failed project install leaves them"


@pytest.mark.parametrize("pyproject", [None, _TOOL_ONLY], ids=["no-pyproject", "tool-config-only"])
def test_a_repo_with_nothing_to_install_installs_nothing_of_its_own(tmp_path, pyproject):
    root = _project(tmp_path, pyproject)
    proc, installs = _run(tmp_path, root)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not any(line.endswith(str(root)) or f"{root}[" in line for line in installs)


def test_the_project_install_can_be_declined(tmp_path):
    root = _project(tmp_path, _WITH_DEV)
    proc, installs = _run(tmp_path, root, DK_SKIP_PROJECT_INSTALL="1")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not any(str(root) + "[dev]" in line for line in installs)


def test_a_project_that_will_not_install_says_so_and_keeps_the_gate_tools(tmp_path):
    root = _project(tmp_path, _WITH_DEV)
    proc, installs = _run(tmp_path, root, FAKE_PIP_FAIL=f"-e {root}")

    # Pinned to exactly 3 — see the note above test_gate_tools_that_cannot_install_...
    assert proc.returncode == 3
    assert "could not install this project" in proc.stderr
    assert "DK_SKIP_PROJECT_INSTALL" in proc.stderr
    assert any("ruff mypy pytest" in line for line in installs)


def test_an_unparseable_pyproject_is_reported_and_skipped(tmp_path):
    root = _project(tmp_path, "[project\nname = \n")
    proc, installs = _run(tmp_path, root)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "pyproject.toml" in proc.stderr
    assert not any(f"-e {root}" in line for line in installs)


def test_dk_venv_selects_the_venv_and_a_relative_one_resolves_against_the_repo(tmp_path):
    """Final review M3. The gates, `make` and `dkify check` all honour DK_VENV; the script
    that BUILDS the venv ignored it and always built `.dk/.venv`, so an operator who set it
    got a venv in one place and gates looking in another. A relative DK_VENV means the same
    thing to every reader: relative to the repo root, whatever directory the script ran from."""
    root = _project(tmp_path)
    elsewhere = tmp_path / "cwd"
    elsewhere.mkdir()
    fake = tmp_path / "fake-python"
    fake.write_text(_FAKE_PYTHON)
    fake.chmod(0o755)
    log = tmp_path / "py.log"
    proc = subprocess.run(
        ["bash", str(root / ".dk" / "scripts" / "bash" / "setup-runtime.sh")],
        capture_output=True, text=True, cwd=elsewhere, timeout=60,
        env={**os.environ, "PYTHON": str(fake), "REAL_PYTHON": sys.executable,
             "FAKE_PY_LOG": str(log), "DK_VENV": "custom/venv"},
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (root / "custom" / "venv" / "bin" / "python").is_file()
    assert not (root / ".dk" / ".venv").exists()
    assert not (elsewhere / "custom").exists()


def test_an_absolute_dk_venv_is_used_as_is(tmp_path):
    root = _project(tmp_path)
    target = tmp_path / "abs-venv"
    proc, _ = _run(tmp_path, root, DK_VENV=str(target))

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (target / "bin" / "python").is_file()
    assert not (root / ".dk" / ".venv").exists()
