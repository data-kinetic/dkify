"""dkd's children that run PROJECT code must not inherit the engine's import paths.

`dkify distributor run` gives dkd `PYTHONPATH` = the engine package plus the engine's whole
`sys.path`, listed again in `DKIFY_ENGINE_PATHS`. dkd needs it (it imports the engine
in-process); an agent's `run_bash` — which runs the project's pytest/mypy — does not, and a
3.13 project venv loading the engine's 3.12 stdlib dies with `SRE module mismatch`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from dkd.agent.tools import ToolContext
from dkify.runtime.agent_process import AgentExit
from dkd.config import Sandbox
from dkd.envscrub import project_env


def _engine(*paths: Path | str) -> str:
    return json.dumps([str(p) for p in paths])


def test_removes_exactly_the_engine_entries_and_keeps_the_users(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    env = project_env({"DKIFY_ENGINE_PATHS": _engine(a, b),
                       "PYTHONPATH": os.pathsep.join([str(a), "/user", str(b)]), "HOME": "/h"})
    assert env["PYTHONPATH"] == "/user"
    assert env["HOME"] == "/h"
    assert env["DKIFY_ENGINE_PATHS"] == _engine(a, b)  # kept: a descendant may rebuild from it


def test_matches_by_resolved_path(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    env = project_env({"DKIFY_ENGINE_PATHS": _engine(real),
                       "PYTHONPATH": f"{tmp_path / 'link'}{os.pathsep}/keep"})
    assert env["PYTHONPATH"] == "/keep"


def test_all_engine_entries_leaves_no_pythonpath_and_drops_pythonhome(tmp_path: Path) -> None:
    env = project_env({"DKIFY_ENGINE_PATHS": _engine(tmp_path / "a"),
                       "PYTHONPATH": str(tmp_path / "a"), "PYTHONHOME": "/engine"})
    assert "PYTHONPATH" not in env
    assert "PYTHONHOME" not in env


@pytest.mark.parametrize("raw", [None, "", "not json", '{"a": 1}'])
def test_without_a_usable_engine_list_nothing_changes(raw: str | None) -> None:
    base = {"PYTHONPATH": "/a", "PYTHONHOME": "/h"}
    if raw is not None:
        base["DKIFY_ENGINE_PATHS"] = raw
    assert project_env(base) == base


def test_defaults_to_os_environ(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(tmp_path / "a"))
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path / 'a'}{os.pathsep}/user")
    assert project_env()["PYTHONPATH"] == "/user"


def test_run_bash_runs_with_the_scrubbed_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(tmp_path / "engine"))
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path / 'engine'}{os.pathsep}/user")
    seen: dict = {}

    def fake_run(argv, **kwargs):
        seen.update(kwargs)
        return AgentExit("ok", "", 0)

    # DKOSPLAT-102: run_bash runs the command through the engine's owned child.
    monkeypatch.setattr("dkify.runtime.agent_process.run", fake_run)
    ctx = ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=()))
    assert ctx.run_bash("pytest -q").startswith("EXIT 0")
    assert seen["env"] is not None
    assert seen["env"]["PYTHONPATH"] == "/user"


def test_run_bash_really_does_not_see_a_shadowing_engine_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    poison = tmp_path / "poison"
    poison.mkdir()
    (poison / "json.py").write_text("raise RuntimeError('engine path leaked')\n")
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(poison))
    monkeypatch.setenv("PYTHONPATH", str(poison))
    ctx = ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=()))
    assert ctx.run_bash(f"'{sys.executable}' -c 'import json'").startswith("EXIT 0")


def test_every_dkd_subprocess_call_passes_an_env() -> None:
    """No project-side child may silently inherit dkd's env: each `subprocess.run` names one,
    and so does each command `run_bash` hands to the engine's `agent_process.run`."""
    import ast

    src = Path(__file__).resolve().parents[2] / "templates" / "scaffold-distributor" / "src" / "dkd"
    missing = []
    for path in src.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("run", "Popen", "call", "check_call", "check_output")
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in ("subprocess", "agent_process")
                    and not any(k.arg == "env" for k in node.keywords)):
                missing.append(f"{path.relative_to(src)}:{node.lineno}")
    assert not missing, missing


def test_an_unresolvable_entry_does_not_crash_the_scrub() -> None:
    """An embedded NUL makes Path.resolve() raise ValueError; compare such entries verbatim."""
    env = project_env({"DKIFY_ENGINE_PATHS": json.dumps(["/a\0b", "/engine"]),
                       "PYTHONPATH": os.pathsep.join(["/a\0b", "/engine", "/keep"])})
    assert env["PYTHONPATH"] == "/keep"
