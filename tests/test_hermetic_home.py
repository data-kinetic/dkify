"""The suite's per-test HOME (`_hermetic_home` in conftest) really isolates the machine.

Before it, a dkd runtime bootstrapped under the developer's real ~/.dk changed doctor
goldens and remedies, and each reader was stubbed by hand. These pin the fixture's
contract so that a regression shows up here rather than as a golden that only fails on
one person's laptop. [NOLOG]
"""
from __future__ import annotations

import os
import pwd
import subprocess
import sys
from pathlib import Path

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)


#: Home redirects and credentials a developer may export; none may reach a test. [NOLOG]
MACHINE_VARIABLES = (
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
    "GIT_CONFIG_GLOBAL", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "DK_SERVICES_DIR",
    "DK_MESH_DIR", "DK_MESH_QUEUE", "DK_CREDENTIALS", "DK_SESSIONS_LEDGER", "DK_NAMESPACE",
    "DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_PROFILE", "DK_CREDENTIAL_STORE",
    "DK_SUBJECT", "DK_EVENTS_TOKEN", "DK_EVENTS_URL", "DK_RESULT_URL", "DKIFY_MCP_TOKEN",
)


def test_home_is_a_fresh_directory_that_is_not_the_users(_hermetic_home):
    assert Path.home() == _hermetic_home != REAL_HOME
    assert Path(os.path.expanduser("~")) == _hermetic_home
    assert sorted(p.name for p in _hermetic_home.iterdir()) == [".gitconfig"]
    for var in MACHINE_VARIABLES:
        assert var not in os.environ, var


def test_exported_machine_variables_never_reach_a_test(tmp_path):
    """The fixture strips them even when the developer's shell exports them: run the test
    above in a child pytest whose environment exports every one. [NOLOG]"""
    env = dict(os.environ, **{var: str(tmp_path / "exported") for var in MACHINE_VARIABLES})
    env.pop("PYTEST_XDIST_WORKER", None)
    node = f"{__file__}::test_home_is_a_fresh_directory_that_is_not_the_users"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist", node],
        cwd=Path(__file__).parents[1], env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:]
    assert "1 passed" in result.stdout


def test_the_mesh_default_follows_the_per_test_home():
    """The default used to be computed at import, during collection, before any fixture,
    so it pinned the developer's real ~/.dk-mesh for the whole run."""
    from dkify.mesh import mesh_root

    assert mesh_root() == Path.home() / ".dk-mesh"
    assert not mesh_root().is_relative_to(REAL_HOME)


def test_machine_state_under_dot_dk_is_invisible():
    from dkify import dkd_runtime

    assert dkd_runtime.runtime_dir().is_relative_to(Path.home())
    assert dkd_runtime.ready() is None
    assert dkd_runtime.retained() == []


def test_git_can_commit_without_signing(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "f").write_text("x\n")
    subprocess.run(["git", "add", "f"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "hermetic"], cwd=tmp_path, check=True)
    author = subprocess.run(["git", "log", "-1", "--format=%an <%ae>"], cwd=tmp_path,
                            check=True, capture_output=True, text=True).stdout.strip()
    assert author == "dkify tests <tests@dkify.invalid>"


def test_a_test_that_moves_home_loses_the_global_identity(tmp_path, monkeypatch):
    """Tests that prove "no global identity" (e.g. implement's pre-flight) swap HOME; the
    fixture's identity must go with it rather than follow through GIT_CONFIG_GLOBAL."""
    monkeypatch.setenv("HOME", str(tmp_path))
    found = subprocess.run(["git", "config", "--global", "--get", "user.email"],
                           capture_output=True, text=True, check=False)
    assert found.returncode != 0 and not found.stdout


def test_uv_caches_stay_on_the_real_machine():
    cache = os.environ.get("UV_CACHE_DIR")
    if cache:
        assert not Path(cache).is_relative_to(Path.home())
