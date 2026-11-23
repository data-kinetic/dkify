"""#941: a row whose commit the default branch contains but whose checkbox is empty is reconciled by `task tick` — and
only when the record proves it, never by hand."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

FEATURE = "001-demo"
TASKS = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Add calc — `calc.py`\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> Path:
    for key, value in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
                       ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
        monkeypatch.setenv(key, value)  # `task tick` commits with its own git call: CI has no global identity
    root = tmp_path / "proj"
    (root / ".dk" / "specs" / FEATURE).mkdir(parents=True)
    (root / ".dk" / "specs" / FEATURE / "tasks.md").write_text(TASKS)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "setup")
    (root / "calc.py").write_text("x = 1\n")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "T001: Add calc")
    return root


def attempt(root: Path, sha: str, outcome: str = "done") -> None:
    runs = root / ".dk" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    line = {"task": "T001", "feature": FEATURE, "run_id": "r1", "attempt": 1, "outcome": outcome, "commit": sha}
    (runs / "tasks.jsonl").write_text(json.dumps(line) + "\n")


def test_tick_reconciles_a_row_the_default_branch_proves(repo: Path, monkeypatch) -> None:
    from dkify import state, tags, taskrun

    sha = git(repo, "rev-parse", "HEAD").strip()
    attempt(repo, sha)
    monkeypatch.setattr(tags, "default_branch", lambda p: "main")
    monkeypatch.setattr(state, "commits_in", lambda p, ref, shas: set(shas))
    assert taskrun.tick(repo, "T001", FEATURE) == 0
    assert "- [x] T001" in (repo / ".dk" / "specs" / FEATURE / "tasks.md").read_text()
    assert "T001: reconciled" in git(repo, "log", "-1", "--format=%s")


def test_a_row_no_branch_contains_is_not_ticked(repo: Path, monkeypatch) -> None:
    from dkify import state, tags, taskrun

    attempt(repo, "0" * 40)
    monkeypatch.setattr(tags, "default_branch", lambda p: "main")
    monkeypatch.setattr(state, "commits_in", lambda p, ref, shas: set())
    with pytest.raises(taskrun.TaskError, match="is not in origin/main"):
        taskrun.tick(repo, "T001", FEATURE)


def test_a_row_with_no_verified_attempt_is_not_ticked(repo: Path, monkeypatch) -> None:
    from dkify import taskrun

    with pytest.raises(taskrun.TaskError, match="no attempt records a done or merged commit"):
        taskrun.tick(repo, "T001", FEATURE)
