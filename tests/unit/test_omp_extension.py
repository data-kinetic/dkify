"""The OMP extension, run under bun when it is installed: shell-write detection, the
`dkify hook` support probe (an old dkify must never read as "block"), and Claude skills
registered as slash commands."""

import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "omp"
FIXTURES = ["shell_targets.test.ts", "hook_support.test.ts", "claude_skills.test.ts"]


@pytest.mark.skipif(shutil.which("bun") is None, reason="bun is not installed")
@pytest.mark.parametrize("fixture", FIXTURES)
def test_omp_extension_fixture(fixture):
    out = subprocess.run(["bun", str(FIXTURE_DIR / fixture)], capture_output=True, text=True, timeout=60, cwd=FIXTURE_DIR)
    assert out.returncode == 0 and "ok" in out.stdout and "FAIL" not in out.stdout, out.stdout + out.stderr
