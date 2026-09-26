"""T047 — gate runner: ordering, exit codes, timeout; the env dkd's children run in."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dkd.agent.tools import ToolContext
from dkd.config import CommitIdentity, GateSpec, Sandbox
from dkd.git.commit import commit
from dkd.verify.gates import gates_passed, run_all_gates


def test_passing_gate(tmp_path: Path) -> None:
    g = GateSpec(name="ok", command="true", must_exit=0)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == 0
    assert gates_passed(results, [g])


def test_failing_gate_marks_unpassed(tmp_path: Path) -> None:
    g = GateSpec(name="fail", command="false", must_exit=0)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == 1
    assert not gates_passed(results, [g])


def test_gate_timeout(tmp_path: Path) -> None:
    g = GateSpec(name="slow", command="sleep 5", must_exit=0, timeout_s=1)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == -1
    assert "TIMEOUT" in results[0].stderr_tail
    assert not gates_passed(results, [g])


def test_must_exit_nonzero_treated_as_pass(tmp_path: Path) -> None:
    g = GateSpec(name="expect-1", command="exit 1", must_exit=1)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == 1
    assert gates_passed(results, [g])


# ---------- dkd's children never inherit the dkify engine's import paths ----------
#
# `dkify distributor run` launches dkd with the engine's `sys.path` on `PYTHONPATH` and lists
# it in `DKIFY_ENGINE_PATHS`. A gate, an agent's `run_bash` and git's hooks used to inherit it,
# so a project venv on another Python died with `SRE module mismatch` (dkify #294).


@pytest.fixture
def poisoned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An engine path that shadows stdlib `json`, live on PYTHONPATH as dkd would see it."""
    poison = tmp_path / "engine-site"
    poison.mkdir()
    (poison / "json.py").write_text("raise RuntimeError('engine path leaked')\n")
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", json.dumps([str(poison)]))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(poison), "/user-lib"]))
    leaked = subprocess.run([sys.executable, "-c", "import json"], capture_output=True, text=True)
    assert leaked.returncode != 0 and "leaked" in leaked.stderr
    return poison


PROBE = (
    f"'{sys.executable}' -c \"import json, os; "
    "assert os.environ['PYTHONPATH'] == '/user-lib', os.environ.get('PYTHONPATH')\""
)


def test_a_gate_does_not_see_the_engine_paths(poisoned: Path, tmp_path: Path) -> None:
    g = GateSpec(name="imports", command=PROBE)
    results = run_all_gates([g], tmp_path)
    assert gates_passed(results, [g]), results[0].stderr_tail


def test_the_agent_shell_does_not_see_the_engine_paths(poisoned: Path, tmp_path: Path) -> None:
    ctx = ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=()))
    assert ctx.run_bash(PROBE).startswith("EXIT 0"), ctx.run_bash(PROBE)


def test_a_commit_hook_does_not_see_the_engine_paths(poisoned: Path, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\nexec {PROBE}\n")
    hook.chmod(0o755)
    (repo / "f.txt").write_text("x\n")
    identity = CommitIdentity(author="Dkify by Data Kinetic <dkify@datakinetic.com>", trailer_lines=())
    assert commit(identity=identity, message="c", repo_root=repo, add_paths=["f.txt"])


def test_only_listed_entries_go_and_the_rest_stay(tmp_path: Path) -> None:
    from dkd import project_env

    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    link = tmp_path / "link"
    link.symlink_to(a)
    base = {
        "DKIFY_ENGINE_PATHS": json.dumps([str(a), str(b)]),
        "PYTHONPATH": os.pathsep.join([str(link), "/keep", str(b)]),
        "MYPYPATH": str(b),
        "PYTHONHOME": "/engine-home",
    }
    env = project_env(base)
    assert env["PYTHONPATH"] == "/keep"
    assert "MYPYPATH" not in env and "PYTHONHOME" not in env
    assert env["DKIFY_ENGINE_PATHS"] == base["DKIFY_ENGINE_PATHS"]


def test_without_an_engine_list_nothing_changes() -> None:
    from dkd import project_env

    base = {"PYTHONPATH": "/a:/b", "PYTHONHOME": "/h"}
    assert project_env(base) == base
    assert project_env({**base, "DKIFY_ENGINE_PATHS": "not json"})["PYTHONPATH"] == "/a:/b"
