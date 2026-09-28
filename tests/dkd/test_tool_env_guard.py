"""The agent's shell may not "fix" its environment globally.

Live DK-OS-v3 transcripts: when gates failed for environmental reasons, the implementer's
`run_bash` ran `pip install -e .` through a pyenv shim, `pyenv local 3.12.12` (writing
.python-version into the repo), and `python3.12 -m pip install ruff mypy` into Homebrew's
PEP 668 interpreter — the one the dkify engine itself runs on. Seven packages landed there.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from dkd.agent.prompts import system_prompt
from dkd.agent.tools import (
    GLOBAL_INSTALL_REFUSAL,
    WORKTREE_INSTALL_REFUSAL,
    SandboxViolation,
    ToolContext,
)
from dkd.config import Sandbox
from dkd.envscrub import agent_tool_env
from dkd.tasks import Task


def _ctx(root: Path) -> ToolContext:
    return ToolContext(repo_root=root, sandbox=Sandbox(denylist_patterns=()))


def test_tool_env_requires_a_virtualenv_and_drops_global_install_switches(tmp_path: Path) -> None:
    env = agent_tool_env(tmp_path, {"PATH": "/usr/bin", "PIP_BREAK_SYSTEM_PACKAGES": "1",
                                    "PIP_USER": "1"})
    assert env["PIP_REQUIRE_VIRTUALENV"] == "1"
    assert "PIP_BREAK_SYSTEM_PACKAGES" not in env
    assert "PIP_USER" not in env
    # No gate venv: PATH untouched, no VIRTUAL_ENV invented.
    assert env["PATH"] == "/usr/bin"
    assert "VIRTUAL_ENV" not in env


def test_tool_env_puts_the_gate_venv_first(tmp_path: Path) -> None:
    venv = tmp_path / ".dk" / ".venv"
    (venv / "bin").mkdir(parents=True)
    env = agent_tool_env(tmp_path, {"PATH": "/usr/bin:/opt/homebrew/bin",
                                    "VIRTUAL_ENV": "/elsewhere"})
    assert env["VIRTUAL_ENV"] == str(venv)
    assert env["PATH"].split(os.pathsep)[0] == str(venv / "bin")
    assert env["PATH"].split(os.pathsep)[1:] == ["/usr/bin", "/opt/homebrew/bin"]


def test_tool_env_honours_dk_venv_like_the_gates(tmp_path: Path) -> None:
    (tmp_path / "custom" / "bin").mkdir(parents=True)
    env = agent_tool_env(tmp_path, {"PATH": "/usr/bin", "DK_VENV": "custom"})
    assert env["VIRTUAL_ENV"] == str(tmp_path / "custom")
    assert env["PATH"].startswith(str(tmp_path / "custom" / "bin") + os.pathsep)


def test_tool_env_still_scrubs_the_engine_paths(tmp_path: Path) -> None:
    import json
    env = agent_tool_env(tmp_path, {"DKIFY_ENGINE_PATHS": json.dumps(["/engine"]),
                                    "PYTHONPATH": f"/engine{os.pathsep}/user"})
    assert env["PYTHONPATH"] == "/user"


def test_run_bash_runs_with_the_tool_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".dk" / ".venv" / "bin").mkdir(parents=True)
    monkeypatch.setenv("PIP_BREAK_SYSTEM_PACKAGES", "1")
    seen: dict = {}

    def fake_run(*args, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr("dkd.agent.tools.subprocess.run", fake_run)
    _ctx(tmp_path).run_bash("pytest -q")
    assert seen["env"]["PIP_REQUIRE_VIRTUALENV"] == "1"
    assert "PIP_BREAK_SYSTEM_PACKAGES" not in seen["env"]
    assert seen["env"]["PATH"].startswith(str(tmp_path / ".dk" / ".venv" / "bin"))


REFUSED = [
    "pip install --break-system-packages ruff",
    "python3.12 -m pip install ruff --break-system-packages",
    "pip install --user mypy",
    "pip install -U --user mypy",
    "pip3 install --upgrade --user ruff",
    "pyenv local 3.12.12",
    "pyenv global 3.12",
    "cd x && pyenv install 3.13",
    "brew install ruff",
    "brew upgrade python@3.12",
    "brew uninstall mypy",
    "uv tool install ruff",
    "npm -g install typescript",
    "npm --global install typescript",
    "npm install -g typescript",
    "npm install --global typescript",
    "pipx install ruff",
    "sudo pip install ruff",
    "ls && sudo make install",
    "echo x; sudo -n true",
    # N4: newline-separated, path- and wrapper-prefixed privilege escalation.
    "ls\nsudo make install",
    "/usr/bin/sudo true",
    "env sudo pip install ruff",
    "command sudo true",
    "exec sudo true",
    "nohup sudo true",
    "time sudo true",
    "echo a | xargs sudo rm",
    "doas pip install ruff",
    "su -c 'pip install ruff'",
    # Env tampering that would undo the tool env's pip guard.
    "PIP_REQUIRE_VIRTUALENV=0 pip install ruff",
    "export PIP_BREAK_SYSTEM_PACKAGES=1",
    "PIP_USER = 1 pip install ruff",
    "unset PIP_REQUIRE_VIRTUALENV",
    "env -u PIP_REQUIRE_VIRTUALENV pip install ruff",
    "pip install --isolated ruff",
    "uv pip install --system ruff",
    # The npm family, globally.
    "npm i -g typescript",
    "npm add --global typescript",
    "npm -g i typescript",
    "npm --global add typescript",
    "pnpm add -g typescript",
    "bun add --global typescript",
    "yarn global add typescript",
]

ALLOWED = [
    "pytest -q",
    ".dk/.venv/bin/python -m pip install -e .",
    "pip install -e '.[dev]'",
    "npm install",
    "npm install --save-dev typescript",
    "pyenv versions",
    "brew list",
    "uv run pytest",
    "grep -rn pseudo src/",
    "cat tests/test_sudo_helpers.py",
    "pip install mypy-user-plugin",
    "npm i",
    "pnpm add typescript",
    "yarn add typescript",
    "python sudoku.py",
    "echo $PIP_INDEX_URL",
    "timeout 60 pytest -q",
]


@pytest.mark.parametrize("cmd", REFUSED)
def test_global_installs_and_interpreter_changes_are_refused(
    cmd: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*a, **k):  # pragma: no cover — must not be reached
        raise AssertionError(f"{cmd!r} was executed")

    monkeypatch.setattr("dkd.agent.tools.subprocess.run", never)
    with pytest.raises(SandboxViolation) as info:
        _ctx(tmp_path).run_bash(cmd)
    assert GLOBAL_INSTALL_REFUSAL in str(info.value)


@pytest.mark.parametrize("cmd", ALLOWED)
def test_ordinary_commands_are_allowed(
    cmd: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dkd.agent.tools.subprocess.run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    assert _ctx(tmp_path).run_bash(cmd).startswith("EXIT 0")


def test_refusal_message_says_what_to_do_instead() -> None:
    assert "the venv on your PATH (.dk/.venv or $DK_VENV)" in GLOBAL_INSTALL_REFUSAL
    assert "report" in GLOBAL_INSTALL_REFUSAL
    # The match is textual: a pattern inside a quoted string or a grep is caught too, and
    # the agent must not be told it attempted a global install when it did not.
    assert "grep/read_file" in GLOBAL_INSTALL_REFUSAL


def test_the_implementer_prompt_states_the_toolchain_rule() -> None:
    task = Task(task_id="T1", feature="f", kind="code", phase_label="P", parallelizable=False,
                description="d")
    prompt = system_prompt(task)
    assert "the venv on your PATH (.dk/.venv or $DK_VENV)" in prompt
    assert "never install packages or change interpreters outside it" in prompt.lower()
    assert "blocker" in prompt.lower()


# --- Worktree tasks (`--parallel`): the shell borrows the MAIN checkout's venv, like gates ---


def _main_and_worktree(tmp_path: Path) -> tuple[Path, Path]:
    main, wt = tmp_path / "main", tmp_path / "wt"
    (main / ".dk" / ".venv" / "bin").mkdir(parents=True)
    (wt / "src").mkdir(parents=True)
    return main, wt


def test_a_worktree_tool_env_borrows_the_main_venv_and_prepends_the_worktree(
    tmp_path: Path,
) -> None:
    main, wt = _main_and_worktree(tmp_path)
    env = agent_tool_env(wt, {"PATH": "/usr/bin", "PYTHONPATH": "/user"}, gate_root=main)
    venv = main / ".dk" / ".venv"
    assert env["VIRTUAL_ENV"] == str(venv)
    assert env["PATH"].split(os.pathsep)[0] == str(venv / "bin")
    # C1, as in gate_environment: main's venv has the project installed editable pointing at
    # MAIN, so the worktree's own code goes first for an ad-hoc `pytest` in the worktree.
    assert env["PYTHONPATH"].split(os.pathsep) == [str((wt / "src").resolve()), str(wt.resolve()),
                                                   "/user"]


def test_a_worktree_tool_env_resolves_dk_venv_against_the_main_root(tmp_path: Path) -> None:
    main, wt = _main_and_worktree(tmp_path)
    (main / "custom" / "bin").mkdir(parents=True)
    env = agent_tool_env(wt, {"PATH": "/usr/bin", "DK_VENV": "custom"}, gate_root=main)
    assert env["VIRTUAL_ENV"] == str(main / "custom")


def test_no_worktree_prepend_when_the_venv_is_the_tasks_own(tmp_path: Path) -> None:
    (tmp_path / ".dk" / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / "src").mkdir()
    for gate_root in (None, tmp_path):
        env = agent_tool_env(tmp_path, {"PATH": "/usr/bin"}, gate_root=gate_root)
        assert "PYTHONPATH" not in env


def test_a_worktree_task_run_bash_gets_the_main_venv_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """execute_task(repo_root=wt, gate_root=main) — what `_per_task` does — down to run_bash."""
    pytest.importorskip("dkify")
    import json
    from types import SimpleNamespace

    from dkd.agent.executor import execute_task
    from dkd.budget import Budget
    from tests.dkd._mock_openai import MockClient, text_chunk, tool_call_chunk, usage_chunk
    from tests.dkd._roster import roster

    main, wt = _main_and_worktree(tmp_path)
    streams = [
        [tool_call_chunk(index=0, id="t0", name="run_bash", args=json.dumps({"cmd": "pytest -q"})),
         usage_chunk(prompt=1, completion=1)],
        [text_chunk("done\n<<DKD_COMPLETE>>", finish="stop"), usage_chunk(prompt=1, completion=1)],
    ]
    client = MockClient(streams)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda config, provider: client)
    seen: list[dict] = []
    real_run = subprocess.run

    def spy(*args, **kwargs):
        if kwargs.get("shell"):
            seen.append(kwargs["env"])
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        return real_run(*args, **kwargs)

    monkeypatch.setattr("dkd.agent.tools.subprocess.run", spy)

    def fake_implement_task(repo_root, *, invoke, agent, gate_root, **_):
        assert gate_root == main
        completed = invoke(agent, "dk-implement", project_root=repo_root, body="Do it.",
                           run_id="2026-09-23T00-00-00Z-dk-implement-abcdef")
        return SimpleNamespace(run_id=completed.run.run_id, status="done", cause=None)

    monkeypatch.setattr("dkify.pipeline.implement.implement_task", fake_implement_task)
    task = Task(task_id="T1", feature="x", kind="code", phase_label="P", parallelizable=True,
                description="d")
    execute_task(task=task, config=roster(), repo_root=wt, runs_dir=tmp_path / "runs",
                 feature="x", budget=Budget(limit=None, prices={}), gate_root=main)
    assert seen, "run_bash never ran"
    env = seen[0]
    venv = main / ".dk" / ".venv"
    assert env["VIRTUAL_ENV"] == str(venv)
    assert env["PATH"].startswith(str(venv / "bin") + os.pathsep)
    first = [str((wt / "src").resolve()), str(wt.resolve())]
    assert env["PYTHONPATH"].split(os.pathsep)[:2] == first



# --- N1: a worktree task shares MAIN's venv, so it may not install into it at all ---------

BORROWED_REFUSED = [
    "pip install -e .",
    "pip3 install httpx",
    "python -m pip install httpx",
    ".dk/.venv/bin/python -m pip install -e '.[dev]'",
    "uv pip install httpx",
    "uv sync",
    "uv add httpx",
    "cd sub && pip install -r requirements.txt",
]


@pytest.mark.parametrize("cmd", BORROWED_REFUSED)
def test_a_borrowed_venv_refuses_every_install(
    cmd: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`pip install -e .` in a worktree repointed MAIN's editable install at a directory
    `remove_worktree` then deleted; parallel tasks could also pip into it at once."""
    main, wt = _main_and_worktree(tmp_path)

    def never(*a, **k):  # pragma: no cover — must not be reached
        raise AssertionError(f"{cmd!r} was executed")

    monkeypatch.setattr("dkd.agent.tools.subprocess.run", never)
    ctx = ToolContext(repo_root=wt, sandbox=Sandbox(denylist_patterns=()), gate_root=main)
    with pytest.raises(SandboxViolation) as info:
        ctx.run_bash(cmd)
    assert WORKTREE_INSTALL_REFUSAL in str(info.value)


@pytest.mark.parametrize("cmd", ["pytest -q", "pip list", "uv run pytest", "pip show httpx"])
def test_a_borrowed_venv_still_runs_ordinary_commands(
    cmd: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main, wt = _main_and_worktree(tmp_path)
    monkeypatch.setattr("dkd.agent.tools.subprocess.run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    ctx = ToolContext(repo_root=wt, sandbox=Sandbox(denylist_patterns=()), gate_root=main)
    assert ctx.run_bash(cmd).startswith("EXIT 0")


@pytest.mark.parametrize("cmd", BORROWED_REFUSED)
def test_an_own_venv_still_allows_installs(
    cmd: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".dk" / ".venv" / "bin").mkdir(parents=True)
    monkeypatch.setattr("dkd.agent.tools.subprocess.run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    for gate_root in (None, tmp_path):
        ctx = ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=()),
                          gate_root=gate_root)
        assert ctx.run_bash(cmd).startswith("EXIT 0")


def test_worktree_refusal_says_why_and_what_to_do() -> None:
    assert "shares the main checkout's venv" in WORKTREE_INSTALL_REFUSAL
    assert "report it as a blocker" in WORKTREE_INSTALL_REFUSAL
