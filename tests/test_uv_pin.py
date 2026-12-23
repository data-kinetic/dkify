"""Every setup-uv and setup-bun step installs its pinned version, and the check can fail.

Before DKOSPLAT-96 every `astral-sh/setup-uv` step ran with no version, so every run
installed the newest uv: one commit could build with different uvs on different days, and
a uv release could change what `uv lock --check` or `uv sync --locked` decides.
`.github/uv-version.toml` is now the one uv pin; DKOSPLAT-100 added `oven-sh/setup-bun`
and its pin, `.github/.bun-version`. `.github/scripts/check-uv-pinned.py` (run in ci.yml)
refuses a step that does not read its pin. These tests run that script on this repository
and on planted trees, so it is shown to FAIL, not just to exist. Only main carries this
file, the script and the uv pin; release/3.0's twin (#539) was closed unmerged. [NOLOG]
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "scripts" / "check-uv-pinned.py"
PIN = 'required-version = "==0.12.23"\n'


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root)],
                          capture_output=True, text=True, check=False)


def _tree(tmp_path: Path, step: str, *, pin: str | None = PIN, where: str = "workflows/ci.yml") -> Path:
    path = tmp_path / ".github" / where
    path.parent.mkdir(parents=True, exist_ok=True)
    body = textwrap.indent(textwrap.dedent(step).strip("\n"), " " * 6)
    path.write_text("on: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"
                    "      - uses: actions/checkout@v4\n" + body + "\n")
    if pin is not None:
        (tmp_path / ".github" / "uv-version.toml").write_text(pin)
    return tmp_path


def test_this_repository_pins_uv_in_every_setup_uv_step():
    result = _run(ROOT)
    assert result.returncode == 0, result.stderr
    assert "read .github/uv-version.toml (uv " in result.stdout


def test_a_pinned_step_passes(tmp_path):
    result = _run(_tree(tmp_path, """
        - uses: astral-sh/setup-uv@v6
          with:
            version-file: .github/uv-version.toml
            python-version: "3.12"
    """))
    assert result.returncode == 0, result.stderr
    assert "1 setup-uv step(s)" in result.stdout and "(uv 0.12.23)" in result.stdout


@pytest.mark.parametrize(("step", "says"), [
    ("- uses: astral-sh/setup-uv@v6", "installs the newest uv"),
    ("- uses: astral-sh/setup-uv@v6\n  with:\n    python-version: '3.12'", "installs the newest uv"),
    ("- uses: Astral-SH/setup-uv@abc123\n  name: uv", "installs the newest uv"),
    ("- uses: astral-sh/setup-uv@v6\n  with:\n    version: 0.12.23", "sets `version:` inline"),
    ("- uses: astral-sh/setup-uv@v6\n  with:\n    version: latest\n"
     "    version-file: .github/uv-version.toml", "sets `version:` inline"),
    ("- uses: astral-sh/setup-uv@v6\n  with:\n    version-file: pyproject.toml", "the pin is"),
])
def test_an_unpinned_step_fails_and_names_its_line(tmp_path, step, says):
    result = _run(_tree(tmp_path, step))
    assert result.returncode == 1
    assert ".github/workflows/ci.yml:7: " in result.stderr
    assert says in result.stderr


@pytest.mark.parametrize(("pin", "says"), [
    (None, "missing"),
    ('required-version = ">=0.12.23"\n', "must be an exact"),
    ('required-version = "0.12.23"\n', "must be an exact"),
    ('required-version = "==0.12"\n', "must be an exact"),
    ("version = '0.12.23'\n", "must be an exact"),
    ("required-version = \n", "unreadable"),
])
def test_a_missing_or_loose_pin_fails(tmp_path, pin, says):
    result = _run(_tree(tmp_path, """
        - uses: astral-sh/setup-uv@v6
          with:
            version-file: .github/uv-version.toml
    """, pin=pin))
    assert result.returncode == 1
    assert result.stderr.startswith(".github/uv-version.toml: ")
    assert says in result.stderr


def test_a_composite_action_is_scanned_too(tmp_path):
    _tree(tmp_path, "- run: true")
    action = tmp_path / ".github" / "actions" / "uv" / "action.yml"
    action.parent.mkdir(parents=True)
    action.write_text("runs:\n  using: composite\n  steps:\n    - uses: astral-sh/setup-uv@v6\n")
    result = _run(tmp_path)
    assert result.returncode == 1
    assert ".github/actions/uv/action.yml:4: " in result.stderr


def test_a_tree_with_no_workflows_is_refused(tmp_path):
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "uv-version.toml").write_text(PIN)
    result = _run(tmp_path)
    assert result.returncode == 1
    assert "no workflow files" in result.stderr


BUN_STEP = """
    - uses: oven-sh/setup-bun@v2
      with:
        bun-version-file: .github/.bun-version
"""


def _bun_tree(tmp_path: Path, step: str = BUN_STEP, *, pin: str | None = "1.3.14\n") -> Path:
    _tree(tmp_path, step)
    if pin is not None:
        (tmp_path / ".github" / ".bun-version").write_text(pin)
    return tmp_path


def test_a_pinned_bun_step_passes(tmp_path):
    result = _run(_bun_tree(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "bun pinned: 1 setup-bun step(s) read .github/.bun-version (bun 1.3.14)" in result.stdout


@pytest.mark.parametrize(("step", "says"), [
    ("- uses: oven-sh/setup-bun@v2", "so setup-bun installs the newest bun"),
    ("- uses: oven-sh/setup-bun@v2\n  with:\n    bun-version: latest", "sets `bun-version:` inline"),
    ("- uses: oven-sh/setup-bun@v2\n  with:\n    bun-version-file: package.json", "the pin is .github/.bun-version"),
])
def test_an_unpinned_bun_step_fails_and_names_its_line(tmp_path, step, says):
    result = _run(_bun_tree(tmp_path, step))
    assert result.returncode == 1
    assert ".github/workflows/ci.yml:7: " in result.stderr
    assert says in result.stderr


@pytest.mark.parametrize("pin", [None, "", "latest\n", "1.3\n", "^1.3.14\n", "1.3.14 # OMP's floor\n"])
def test_a_missing_or_loose_bun_pin_fails(tmp_path, pin):
    result = _run(_bun_tree(tmp_path, pin=pin))
    assert result.returncode == 1
    assert result.stderr.startswith(".github/.bun-version: ")
    assert ("missing" if pin is None else "one exact X.Y.Z") in result.stderr


def test_a_loose_bun_pin_fails_even_before_a_step_reads_it(tmp_path):
    _tree(tmp_path, "- run: true")
    (tmp_path / ".github" / ".bun-version").write_text("latest\n")
    result = _run(tmp_path)
    assert result.returncode == 1 and ".github/.bun-version: holds 'latest'" in result.stderr


def test_no_bun_step_and_no_bun_pin_needs_no_bun_pin(tmp_path):
    result = _run(_tree(tmp_path, "- uses: astral-sh/setup-uv@v6\n  with:\n    version-file: .github/uv-version.toml"))
    assert result.returncode == 0, result.stderr
    assert "bun" not in result.stdout
