"""Every setup-uv step installs the one pinned uv, and the check that says so can fail.

Before DKOSPLAT-96 every `astral-sh/setup-uv` step ran with no version, so every run
installed the newest uv: one commit could build with different uvs on different days, and
a uv release could change what `uv lock --check` or `uv sync --locked` decides.
`.github/uv-version.toml` is now the one pin, and `.github/scripts/check-uv-pinned.py`
(run in ci.yml) refuses a step that does not read it. These tests run that script on this
repository and on planted trees, so it is shown to FAIL, not just to exist. release/3.0
and main carry this file, the script and the pin byte for byte. [NOLOG]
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
