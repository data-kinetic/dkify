"""The OMP extension, run under bun when it is installed: shell-write detection, the
`dkify hook` support probe (an old dkify must never read as "block"), and Claude skills
registered as slash commands."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "omp"
FIXTURES = ["shell_targets.test.ts", "hook_support.test.ts", "claude_skills.test.ts"]


# CI sets DKIFY_REQUIRE_BUN=1 and installs a pinned bun: there, a missing bun is a failure,
# never a silent skip (DKOSPLAT-100: these fixtures had never run in CI).
@pytest.mark.skipif(shutil.which("bun") is None and os.environ.get("DKIFY_REQUIRE_BUN") != "1",
                    reason="bun is not installed")
@pytest.mark.parametrize("fixture", FIXTURES)
def test_omp_extension_fixture(fixture):
    out = subprocess.run(["bun", str(FIXTURE_DIR / fixture)], capture_output=True, text=True, timeout=60, cwd=FIXTURE_DIR)
    assert out.returncode == 0 and "ok" in out.stdout and "FAIL" not in out.stdout, out.stdout + out.stderr


@pytest.mark.timing
@pytest.mark.skipif(shutil.which("bun") is None and os.environ.get("DKIFY_REQUIRE_BUN") != "1",
                    reason="bun is not installed")
def test_omp_shell_targets_stay_linear():
    """#673: the TS mirror's adversarial inputs at 240 KB, each in under 250 ms (serial, -m timing)."""
    env = {**os.environ, "DKIFY_TIMING": "1"}
    out = subprocess.run(["bun", str(FIXTURE_DIR / "shell_targets.test.ts")], capture_output=True, text=True,
                         timeout=120, cwd=FIXTURE_DIR, env=env)
    assert out.returncode == 0 and "ok" in out.stdout and "FAIL" not in out.stdout, out.stdout + out.stderr
