"""A run that inherits GIT_DIR (git sets it for hooks in a linked worktree) must not let a test's `git init` and
`git config` reach the caller's repository, and a gate must not inherit it either."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import gates, gitsrc

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"
FIXTURE_STYLE = '''
import subprocess

def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()

def test_fixture_style(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
'''


def sentinel(root: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    return root / ".git"


def run_inner(tmp_path: Path, **leak: str) -> subprocess.CompletedProcess:
    inner = tmp_path / "inner"
    inner.mkdir()
    shutil.copy(CONFTEST, inner / "conftest.py")
    (inner / "test_inner.py").write_text(FIXTURE_STYLE)
    env = {k: v for k, v in os.environ.items() if k not in gitsrc.LOCAL_ENV}
    env.update(leak)
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(inner),
                           str(inner / "test_inner.py")], cwd=inner, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("var", ["GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"])
def test_inherited_git_location_never_reaches_a_fixtures_git(tmp_path: Path, var: str) -> None:
    git_dir = sentinel(tmp_path / "sentinel")
    value = {"GIT_DIR": str(git_dir), "GIT_INDEX_FILE": str(git_dir / "index"),
             "GIT_WORK_TREE": str(tmp_path / "sentinel")}[var]
    got = run_inner(tmp_path, **{var: value}, **({"GIT_DIR": str(git_dir)} if var != "GIT_DIR" else {}))
    assert got.returncode == 0, got.stdout + got.stderr
    assert "[user]" not in (git_dir / "config").read_text()


def test_gate_does_not_hand_the_callers_repository_to_the_project(tmp_path: Path) -> None:
    leaked = {"PATH": "/usr/bin:/bin", "GIT_DIR": "/x/.git", "GIT_INDEX_FILE": "/x/.git/index",
              "GIT_WORK_TREE": "/x", "GIT_AUTHOR_NAME": "kept", "GIT_CONFIG_COUNT": "1"}
    env = gates.gate_env(tmp_path, {"DK_TASK_ID": "T001"}, leaked)
    assert not set(gitsrc.LOCATING_ENV) & set(env)
    assert env["GIT_AUTHOR_NAME"] == "kept" and env["GIT_CONFIG_COUNT"] == "1" and env["DK_TASK_ID"] == "T001"


def test_gate_runs_git_init_in_its_own_repository(tmp_path: Path) -> None:
    git_dir = sentinel(tmp_path / "sentinel")
    project = tmp_path / "project"
    project.mkdir()
    gate = gates.Gate("g", "git init -q . && git config user.name t")
    env = gates.gate_env(project, {}, {**os.environ, "GIT_DIR": str(git_dir)})
    got = gates.run_one(project, gate, run_id="r1", changed=[], env=env, cfg={})
    assert got.outcome == "pass", got
    assert "[user]" not in (git_dir / "config").read_text() and (project / ".git").is_dir()
