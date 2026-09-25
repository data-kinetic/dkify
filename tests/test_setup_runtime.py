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
        # DK_UV="" pins the pip path these tests read; the uv path has its own tests below.
        env={**os.environ, "PYTHON": str(fake), "REAL_PYTHON": sys.executable,
             "FAKE_PY_LOG": str(log), "DK_UV": "", **env},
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
             "FAKE_PY_LOG": str(log), "DK_VENV": "custom/venv", "DK_UV": ""},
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


# ---------- #273: the interpreter and the venv come from uv when it is there ----------

_FAKE_UV = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_UV_LOG"
case "$1 $2" in
  "python find")
    if [[ -f "$FAKE_UV_STATE/installed" || -n "${FAKE_UV_HAS:-}" ]]; then
      echo "$FAKE_UV_PYTHON"; exit 0
    fi
    exit 2 ;;
  "python install") touch "$FAKE_UV_STATE/installed"; exit 0 ;;
esac
if [[ "$1" == "venv" ]]; then
  dir="${@: -1}"; mkdir -p "$dir/bin"; cp "$FAKE_UV_PYTHON" "$dir/bin/python"; exit 0
fi
if [[ "$1" == "pip" ]]; then exit 0; fi
exit 9
"""

# `python3` on the simulated PATH is a 3.10: the stock Ubuntu 22.04 interpreter.
_PY310 = "#!/usr/bin/env bash\nif [[ \"$1\" == --version ]]; then echo 'Python 3.10.12'; exit 0; fi\nexit 1\n"


def _only_py310_and_uv(tmp_path: Path, *, uv_has_312: bool):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("python3", "python3.10"):
        (bindir / name).write_text(_PY310)
        (bindir / name).chmod(0o755)
    fake_py = tmp_path / "uv-python3.12"
    fake_py.write_text(_FAKE_PYTHON)
    fake_py.chmod(0o755)
    uv = bindir / "uv"
    uv.write_text(_FAKE_UV)
    uv.chmod(0o755)
    state = tmp_path / "uv-state"
    state.mkdir()
    # Only the fake interpreters and the shell's basics: no python3.11+, anywhere.
    basics = tmp_path / "basics"
    basics.mkdir()
    for tool in ("bash", "cat", "cp", "mkdir", "touch", "dirname", "basename", "env", "chmod", "printf"):
        found = shutil.which(tool)
        if found:
            (basics / tool).symlink_to(found)
    env = {
        "PATH": f"{bindir}:{basics}",
        "HOME": str(tmp_path),
        "REAL_PYTHON": sys.executable,
        "FAKE_PY_LOG": str(tmp_path / "py.log"),
        "FAKE_UV_LOG": str(tmp_path / "uv.log"),
        "FAKE_UV_STATE": str(state),
        "FAKE_UV_PYTHON": str(fake_py),
    }
    if uv_has_312:
        env["FAKE_UV_HAS"] = "1"
    return env


@pytest.mark.parametrize("uv_has_312", [True, False], ids=["uv-finds-3.12", "uv-installs-3.12"])
def test_a_machine_with_only_python_3_10_builds_the_runtime_through_uv(tmp_path, uv_has_312):
    """#273. Ubuntu 22.04: python3 is 3.10, install.sh put a 3.12 under uv. The script used
    to stop at "no Python >= 3.11 found"; it asks uv first now, and builds with it."""
    root = _project(tmp_path)
    env = _only_py310_and_uv(tmp_path, uv_has_312=uv_has_312)
    proc = subprocess.run(
        [shutil.which("bash"), str(root / ".dk" / "scripts" / "bash" / "setup-runtime.sh")],
        capture_output=True, text=True, env=env, timeout=60,
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "no Python >= 3.11" not in proc.stderr
    uv_calls = (tmp_path / "uv.log").read_text().splitlines()
    assert uv_calls[0] == "python find 3.12"
    assert ("python install 3.12" in uv_calls) is (not uv_has_312)
    assert any(c.startswith("venv ") and "--python" in c for c in uv_calls), uv_calls
    assert any(c.startswith("pip install") and "ruff mypy pytest" in c for c in uv_calls), uv_calls
    assert (root / ".dk" / ".venv" / "bin" / "python").is_file()
    # uv did the installing; pip was never asked to.
    py_calls = (tmp_path / "py.log").read_text().splitlines() if (tmp_path / "py.log").exists() else []
    assert not any(c.startswith("-m pip") for c in py_calls), py_calls


def test_without_uv_a_python_3_10_machine_says_how_to_get_one(tmp_path):
    root = _project(tmp_path)
    env = _only_py310_and_uv(tmp_path, uv_has_312=False)
    (tmp_path / "bin" / "uv").unlink()
    proc = subprocess.run(
        [shutil.which("bash"), str(root / ".dk" / "scripts" / "bash" / "setup-runtime.sh")],
        capture_output=True, text=True, env=env, timeout=60,
    )

    assert proc.returncode == 1
    assert "no Python >= 3.11 found" in proc.stderr
    assert "uv is not on PATH" in proc.stderr


def test_uv_does_not_download_a_python_when_path_has_a_usable_one(tmp_path):
    """Fix round 1: `uv python install` is the last resort, not the first reflex."""
    root = _project(tmp_path)
    env = _only_py310_and_uv(tmp_path, uv_has_312=False)
    (tmp_path / "bin" / "python3.12").symlink_to(sys.executable)
    proc = subprocess.run(
        [shutil.which("bash"), str(root / ".dk" / "scripts" / "bash" / "setup-runtime.sh")],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    uv_calls = (tmp_path / "uv.log").read_text().splitlines()
    assert "python install 3.12" not in uv_calls, uv_calls
    assert any(c.startswith("venv ") and "python3.12" in c for c in uv_calls), uv_calls


def test_an_invalid_dk_uv_exits_1_not_127(tmp_path):
    root = _project(tmp_path)
    proc, _ = _run(tmp_path, root, DK_UV=str(tmp_path / "no-such-uv"))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "DK_UV" in proc.stderr
