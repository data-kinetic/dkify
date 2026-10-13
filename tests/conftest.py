"""Every test runs with DKIFY_HOME in a temp dir (#608): a test that reached the real ~/.dk registered its
throwaway repos there, and `setup --sync-all` then walked every one. Unset, it is pointed at a temp dir;
pointed at the real ~/.dk, by the environment or by a test, the run fails loudly."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

REAL = (Path.home() / ".dk").resolve()
if not os.environ.get("DKIFY_HOME"):
    os.environ["DKIFY_HOME"] = tempfile.mkdtemp(prefix="dkify-test-home-")
    atexit.register(shutil.rmtree, os.environ["DKIFY_HOME"], True)


def _at_real_home() -> bool:
    from dkify import paths

    return paths.dk_home().resolve() == REAL


@pytest.fixture(autouse=True, scope="session")
def never_the_real_dk_home():
    if _at_real_home():
        pytest.exit(f"DKIFY_HOME resolves to the real {REAL}: tests must never touch it", returncode=2)
    yield


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    if _at_real_home():
        pytest.fail(f"{item.nodeid}: dk_home() is the real {REAL} (a test must never touch it)", pytrace=False)
    out = yield
    if _at_real_home():
        pytest.fail(f"{item.nodeid}: dk_home() became the real {REAL} during the test", pytrace=False)
    return out
