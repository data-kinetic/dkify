"""#608: the test run itself refuses a real dkify home (tests/conftest.py), before any test body can touch it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _run(home: Path, **extra: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DKIFY_TEST_HOME_OK"} | {"DKIFY_HOME": str(home), **extra}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:xdist", "tests/test_uv_pin.py"],
                          cwd=REPO, env=env, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("home, said", [(Path.home() / ".dk", "resolves to the real"),
                                        (Path.home() / ".dk-guard-probe-never-made", "is outside the temp dir")],
                         ids=["the real ~/.dk", "a dev home"])
def test_a_run_pointed_at_a_real_dk_home_fails_loudly(home, said):
    out = _run(home)
    assert out.returncode == 2 and said in out.stdout + out.stderr, out.stdout + out.stderr
    assert "passed" not in out.stdout


def test_a_home_outside_temp_runs_only_when_said_to_and_the_real_one_never():
    probe = Path.home() / ".dk-guard-probe-never-made"  # tests/test_uv_pin.py never touches it
    assert _run(probe, DKIFY_TEST_HOME_OK="1").returncode == 0 and not probe.exists()
    assert _run(Path.home() / ".dk", DKIFY_TEST_HOME_OK="1").returncode == 2


def test_this_run_is_not_at_the_real_dk_home():
    from dkify import paths

    assert paths.dk_home().resolve() != (Path.home() / ".dk").resolve()
