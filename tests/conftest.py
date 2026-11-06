"""Every test runs with DKIFY_HOME in a temp dir (#608): a test that reached the real ~/.dk registered its
throwaway repos there, and `setup --sync-all` then walked every one. Unset, it is pointed at a temp dir. Set
to the real ~/.dk, the run stops; set anywhere else outside the temp dir (a developer's DKIFY_HOME=~/.dk-dev),
it stops too, unless DKIFY_TEST_HOME_OK=1 says that home is meant for tests. A test that moves it there fails."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

REAL = (Path.home() / ".dk").resolve()
TEMP = Path(tempfile.gettempdir()).resolve()
if not os.environ.get("DKIFY_HOME"):
    os.environ["DKIFY_HOME"] = tempfile.mkdtemp(prefix="dkify-test-home-")
    atexit.register(shutil.rmtree, os.environ["DKIFY_HOME"], True)


def _refused() -> str | None:
    from dkify import paths

    home = paths.dk_home().resolve()
    if home == REAL:
        return f"DKIFY_HOME resolves to the real {REAL}: tests must never touch it"
    if not (home.is_relative_to(TEMP) or any(p.startswith("pytest-of-") for p in home.parts)) \
            and os.environ.get("DKIFY_TEST_HOME_OK") != "1":
        return (f"DKIFY_HOME={home} is outside the temp dir ({TEMP}): unset it, or set DKIFY_TEST_HOME_OK=1 "
                "if that home is meant for tests")
    return None


@pytest.fixture(autouse=True, scope="session")
def never_a_real_dk_home():
    if why := _refused():
        pytest.exit(why, returncode=2)
    yield


@pytest.fixture(autouse=True)
def never_in_the_callers_repository(monkeypatch):
    """git exports GIT_DIR, GIT_INDEX_FILE and friends to its hooks (always in a linked worktree), and a test run
    started from one inherits them: a fixture's `git init` + `git config user.name t` then wrote its fake identity
    into the developer's real .git/config. No test locates a repository through the environment but its own."""
    from dkify import gitsrc

    for key in gitsrc.LOCAL_ENV:
        monkeypatch.delenv(key, raising=False)
    yield


@pytest.fixture(autouse=True)
def never_the_machines_git_config(monkeypatch):
    """A CI runner has no global or system git config, and the suite passes there; a developer's machine may sign
    everything (`tag.gpgsign true` turned `git tag v0-fixture` into a signed tag with no message, exit 128, in three
    tests on 2026-11-05). Every git a test runs reads only the repository it made. Identity stays unset on purpose:
    GIT_AUTHOR_* would outrank the `-c user.*` the attribution tests pass."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    yield


@pytest.fixture(autouse=True)
def never_in_this_checkout(tmp_path_factory, monkeypatch):
    """A test starts outside any dkify project: run from the checkout, `cli.main` found this repo and its events
    (clean.legacy, tag.add, setup.* of temp homes) landed in the real .dk/runs/events.jsonl. Emit forgets the
    project an earlier test configured."""
    from dkify import emit, hooks, paths

    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
    monkeypatch.setattr(emit, "_project", None)
    monkeypatch.setattr(emit, "JSON", False)  # an earlier `cli.main(["--json", …])` in this worker must not leak
    monkeypatch.setattr(hooks, "AGENT", None)  # an earlier in-process Codex/OMP hook must not label this test's session
    monkeypatch.setattr(paths, "_CENTRAL_OK", {})  # each test's DKIFY_HOME is read afresh
    yield


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    if why := _refused():
        pytest.fail(f"{item.nodeid}: {why}", pytrace=False)
    out = yield
    if why := _refused():
        pytest.fail(f"{item.nodeid}: during the test, {why}", pytrace=False)
    return out
