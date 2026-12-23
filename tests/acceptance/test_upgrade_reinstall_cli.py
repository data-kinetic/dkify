"""`dkify upgrade` through the CLI, with `uv` and `git` stubbed at the process boundary.

The two children are the whole contract: `--check` must reach neither of them for an install, and an apply must run
`uv tool install` and then the *new* binary's `setup --sync-all`. Nothing here installs a tool or contacts a remote.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SHA = "c" * 40


def executable(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def stage(tmp_path):
    """A stub `uv`, a stub `git`, and a stub installed `dkify`; every call appends its argv to `calls`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    home = tmp_path / "home"
    home.mkdir()
    executable(bin_dir / "uv", f'''echo "uv $*" >> "{calls}"
if [ "$1" = tool ] && [ "$2" = dir ]; then echo "{bin_dir}"; fi
if [ "$1" = tool ] && [ "$2" = install ]; then echo "installed the requested build" >&2; fi
''')
    executable(bin_dir / "git", f'''echo "git $*" >> "{calls}"
case "$*" in *rev-parse*) echo {SHA};; *ls-remote*) echo "";; esac
''')
    executable(bin_dir / "dkify", f'''echo "dkify $*" >> "{calls}"
case "$1" in --version) echo "dkify 3.20.1 ({SHA[:12]})";; esac
''')
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "DKIFY_HOME": str(home)}
    for key in ("GIT_DIR", "GIT_WORK_TREE", "DKIFY_SOURCE"):
        env.pop(key, None)

    def run(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "dkify", "upgrade", *argv], cwd=tmp_path, env=env,
                              capture_output=True, text=True, timeout=120)

    return run, calls, tmp_path


def lines(calls: Path) -> list[str]:
    return calls.read_text().splitlines() if calls.exists() else []


def source(tmp_path: Path) -> Path:
    root = tmp_path / "hub/packages/py/dkify"
    (root / "src/dkify").mkdir(parents=True)
    (root / "pyproject.toml").write_text('[project]\nname = "dkify"\nversion = "3.20.1"\n')
    return root


def test_apply_reinstalls_and_lets_the_new_binary_publish_the_share(stage):
    run, calls, tmp_path = stage
    tree = source(tmp_path)
    done = run("--path", str(tree))
    assert done.returncode == 0, done.stderr
    ran = lines(calls)
    install = next(line for line in ran if line.startswith("uv tool install"))
    assert install.startswith("uv tool install --force --quiet --python 3.14 ")
    assert install.endswith("/checkout"), "a reinstall comes from a stamped checkout, not from the source tree"
    assert "dkify setup --sync-all" in ran, "the share is published by the new binary, never by the old process"
    assert ran.index(install) < ran.index("dkify setup --sync-all")


def test_check_reports_the_difference_and_installs_nothing(stage):
    run, calls, tmp_path = stage
    tree = source(tmp_path)
    done = run("--check", "--path", str(tree))
    assert done.returncode == 1, done.stdout + done.stderr
    assert "would run: uv tool install" in done.stdout
    assert not [line for line in lines(calls) if line.startswith("uv tool install")]


def test_an_unstamped_installation_refuses_to_guess(stage):
    run, calls, tmp_path = stage
    done = run("--check")
    assert done.returncode == 2
    assert "no install stamp" in done.stdout
    assert lines(calls) == [], "a refusal must not start a child at all"


def test_the_removed_flags_are_not_accepted(stage):
    run, _, _ = stage
    done = run("--check", "--plan", "/tmp/plan.json")
    assert done.returncode == 2
    assert "unrecognized arguments: --plan" in done.stderr
