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
from dkd.agent.tools import GLOBAL_INSTALL_REFUSAL, SandboxViolation, ToolContext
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
    assert ".dk/.venv" in GLOBAL_INSTALL_REFUSAL
    assert "report" in GLOBAL_INSTALL_REFUSAL


def test_the_implementer_prompt_states_the_toolchain_rule() -> None:
    task = Task(task_id="T1", feature="f", kind="code", phase_label="P", parallelizable=False,
                description="d")
    prompt = system_prompt(task)
    assert ".dk/.venv" in prompt and "$DK_VENV" in prompt
    assert "never install packages or change interpreters outside it" in prompt.lower()
    assert "blocker" in prompt.lower()
