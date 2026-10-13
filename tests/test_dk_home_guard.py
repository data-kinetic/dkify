"""#608: the test run itself refuses the real ~/.dk (tests/conftest.py), before any test body can touch it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def test_a_run_pointed_at_the_real_dk_home_fails_loudly():
    env = {**os.environ, "DKIFY_HOME": str(Path.home() / ".dk")}
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:xdist", "tests/test_uv_pin.py"], cwd=REPO, env=env, capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 2 and "resolves to the real" in out.stdout + out.stderr, out.stdout + out.stderr
    assert "passed" not in out.stdout


def test_this_run_is_not_at_the_real_dk_home():
    from dkify import paths

    assert paths.dk_home().resolve() != (Path.home() / ".dk").resolve()
