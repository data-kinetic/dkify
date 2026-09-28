"""The OMP extension's shell-write detection, run under bun when it is installed."""

import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parents[1] / "fixtures" / "omp" / "shell_targets.test.ts"


@pytest.mark.skipif(shutil.which("bun") is None, reason="bun is not installed")
def test_shell_targets_cases():
    out = subprocess.run(["bun", str(FIXTURE)], capture_output=True, text=True, timeout=60, cwd=FIXTURE.parent)
    assert out.returncode == 0 and "ok" in out.stdout and "FAIL" not in out.stdout, out.stdout + out.stderr
