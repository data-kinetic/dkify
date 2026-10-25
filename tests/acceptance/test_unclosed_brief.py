"""The SessionStart brief names a stage whose tasks all landed but is not closed (830, FR-005, FR-006).

Black box: the installed `dkify hook brief` against the stage fixture of test_tasks_graph_stage.py.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_tasks_graph_stage import DKIFY, FEATURE, project  # noqa: E402,F401


def _brief(repo: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([str(DKIFY), "hook", "brief"], cwd=repo, capture_output=True, text=True, timeout=30,
                          env=env, input=json.dumps({"cwd": str(repo)}))


def _context(out: subprocess.CompletedProcess) -> str:
    assert out.returncode == 0, (out.returncode, out.stdout, out.stderr)
    return json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="red until T005: the brief does not yet name an unclosed stage (#824)")
def test_the_session_brief_names_an_unclosed_stage(project) -> None:
    # Stage 1's tasks (T001 ticked, T002 landed) are done; the pointer has moved on to Stage 2.
    path = project.feature / "stage-status.md"
    text = path.read_text().replace("**Current stage pointer**: Stage 1", "**Current stage pointer**: Stage 2")
    path.write_text(text.replace("Run `/dk-implement` for Stage 1.", "Run `/dk-swarm` for Stage 2."))
    subprocess.run(["git", "switch", "-q", "-c", FEATURE], cwd=project.repo, check=True)
    context = _context(_brief(project.repo))
    assert "Stage 1" in context, context
    assert "dkify stage status" in context, context


def test_the_brief_reads_no_task_state_without_a_candidate(project, tmp_path) -> None:
    # Unlike the red test, T001 is unticked: with the fixture exactly as is, Stage 1 (T001, T002) has every row
    # landed and would itself be a candidate, so an unlanded Stage 1 row is what makes this the control.
    tasks = project.feature / "tasks.md"
    tasks.write_text(tasks.read_text().replace("- [x] T001", "- [ ] T001"))
    subprocess.run(["git", "switch", "-q", "-c", FEATURE], cwd=project.repo, check=True)
    real_git = subprocess.run(["which", "git"], capture_output=True, text=True, check=True).stdout.strip()
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    log = tmp_path / "git-calls.log"
    shim = shim_dir / "git"
    shim.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\nexec "{real_git}" "$@"\n')
    shim.chmod(0o755)

    env = {**os.environ, "PATH": f"{shim_dir}{os.pathsep}{os.environ['PATH']}"}
    subprocess.run(["git", "--version"], env=env, check=True, capture_output=True)  # the shim logs on this PATH
    assert log.read_text().strip() == "--version"
    log.write_text("")

    plain = _brief(project.repo)
    shimmed = _brief(project.repo, env)

    assert _context(shimmed) == _context(plain)
    assert "not closed" not in _context(shimmed)
    calls = log.read_text().splitlines()
    assert not any("rev-list" in call for call in calls), calls
