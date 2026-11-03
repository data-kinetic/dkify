"""`dkify ci checkset` — one test per input of a gate run (FR-002, SC-004).

The set is the contract, so a member that stops mattering (or a non-member that silently does) has to fail here rather
than in a cache that lies. The single case with a different shape is the normalisation: a comment must not invalidate a
cache, and a gate must.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import checkset

CONFIG = '''[agents]
list = []

[gates]
preset = "none"
extra = [
  { name = "lint", run = "pnpm run lint", timeout_s = 120 },
  # a comment the normaliser drops
  { name = "test", run = "pnpm run test", timeout_s = 600 },
]

[other]
untouched = true
'''


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", *args], cwd=root,
                   check=True, capture_output=True)


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text(CONFIG)
    (tmp_path / "packages/py/dkify/src").mkdir(parents=True)
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: 9\n")
    (tmp_path / "uv.lock").write_text("version = 1\n")
    (tmp_path / ".python-version").write_text("3.12\n")
    (tmp_path / ".nvmrc").write_text("20\n")
    (tmp_path / "packages/py/dkify/src/app.py").write_text("x = 1\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def test_it_is_one_checkset_over_exactly_six_inputs(project):
    value = checkset.digest(project)
    assert value["schema"] == checkset.SCHEMA
    assert len(value["checkset"]) == 64
    assert list(value["inputs"]) == ["gates", "pnpm-lock.yaml", "uv.lock", ".python-version", ".nvmrc", "dkify"]


def test_the_gate_list_moves_it(project):
    before = checkset.digest(project)["checkset"]
    config = project / ".dk" / "config.toml"
    config.write_text(CONFIG.replace("timeout_s = 120", "timeout_s = 121"))
    assert checkset.digest(project)["checkset"] != before


def test_a_comment_or_whitespace_in_the_gate_list_does_not(project):
    before = checkset.digest(project)["checkset"]
    config = project / ".dk" / "config.toml"
    config.write_text(CONFIG.replace("# a comment the normaliser drops", "\n\n# another").replace('preset = "none"', 'preset = "none"   '))
    assert checkset.digest(project)["checkset"] == before, "a comment cannot invalidate a cache"


def test_a_table_other_than_gates_does_not(project):
    before = checkset.digest(project)["checkset"]
    (project / ".dk" / "config.toml").write_text(CONFIG.replace("untouched = true", "untouched = false"))
    assert checkset.digest(project)["checkset"] == before


@pytest.mark.parametrize("name", checkset.LOCK_INPUTS)
def test_each_lock_and_pin_is_its_own_input(project, name):
    before = checkset.digest(project)
    (project / name).write_text(f"changed-{name}\n")
    after = checkset.digest(project)
    assert after["checkset"] != before["checkset"]
    assert after["inputs"][name] != before["inputs"][name]
    for other in (lock for lock in checkset.LOCK_INPUTS if lock != name):
        assert after["inputs"][other] == before["inputs"][other], f"{other} is not an input of {name}"


def test_the_dkify_tree_is_the_index_not_the_working_copy(project):
    before = checkset.digest(project)["checkset"]
    (project / "packages/py/dkify/src/app.py").write_text("x = 2\n")
    assert checkset.digest(project)["checkset"] == before, "an uncommitted edit is not an input"
    git(project, "add", "-A")
    assert checkset.digest(project)["checkset"] != before, "a staged change is"


def test_an_absent_file_is_the_literal_absent(project):
    present = checkset.digest(project)["checkset"]
    (project / "uv.lock").unlink()
    absent = checkset.digest(project)
    assert absent["checkset"] != present
    assert absent["inputs"]["uv.lock"] == checkset.hashlib.sha256(checkset.ABSENT).hexdigest()


def test_outside_a_repository_it_refuses(project):
    shutil.rmtree(project / ".git")
    with pytest.raises(checkset.ChecksetError, match="git ls-files failed"):
        checkset.digest(project)


def run_cli(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "dkify", *args], cwd=root,
                          env={**os.environ, "DKIFY_HOME": str(root / "home")}, capture_output=True, text=True,
                          timeout=120)


def test_the_cli_prints_one_line_and_the_schema_with_json(project):
    assert run_cli(project, "ci", "checkset").stdout.strip() == checkset.digest(project)["checkset"]
    done = run_cli(project, "--json", "ci", "checkset")
    payload = next(json.loads(line) for line in done.stdout.splitlines() if line.startswith("{"))
    assert payload["schema"] == checkset.SCHEMA
    assert payload["checkset"] == checkset.digest(project)["checkset"]
    assert len(payload["inputs"]) == 6


def test_the_cli_exits_two_outside_a_repository(project):
    shutil.rmtree(project / ".git")
    assert run_cli(project, "ci", "checkset").returncode == 2
