"""dkify#708: HEAD took in the default branch, and no run of every gate has seen the merged tree.

Black-box, in throwaway repos with a bare `origin` and a remote HEAD, `DKIFY_HOME` in a temp dir."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_task_loop import FEATURE, GREEN, TASKS_REL, make_repo, sh  # noqa: F401

TASKS = f"""# Tasks

## Phase 1 — Core

- [ ] T001 First — `a.py`
- [ ] T002 Second — `b.py`
"""


def project(tmp_path: Path, gates: str = GREEN, tasks: str = TASKS):
    """A dkify project on a feature branch `001-demo`, with a bare origin whose HEAD is `main`."""
    repo = make_repo(tmp_path, tasks, config=gates)
    bare = tmp_path / "origin.git"
    sh(tmp_path, "git", "init", "-q", "--bare", str(bare))
    repo.git("remote", "add", "origin", str(bare))
    repo.git("push", "-q", "origin", "main")
    repo.git("fetch", "-q", "origin")
    repo.git("remote", "set-head", "origin", "main")
    repo.git("switch", "-q", "-c", FEATURE)
    return repo


def verify(repo, task: str, rel: str, text: str = "x = 1\n") -> None:
    repo.dk("task", "begin", task, "--feature", FEATURE, expect=0)
    repo.write(rel, text)
    repo.dk("task", "verify", task, "--feature", FEATURE, expect=0)


def commit(repo, rel: str, text: str = "x\n", message: str = "work") -> None:
    repo.write(rel, text)
    repo.commit_all(message)


def advance_main(repo, rel: str = "from_main.txt") -> None:
    """A new commit on origin/main, pushed from the project's own main branch, fetched, and back on the feature."""
    repo.git("switch", "-q", "main")
    commit(repo, rel, "main\n", "main moves")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", FEATURE)
    repo.git("fetch", "-q", "origin")


def tasks_json(repo) -> dict:
    out = repo.dk("--json", "tasks", expect=0)
    return [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")][-1]


def no_alarm(repo) -> None:
    human = repo.dk("tasks", expect=0)
    assert "NOT VERIFIED" not in human.stdout + human.stderr
    assert tasks_json(repo).get("merged_head") is None


def spec_only(repo):
    commit(repo, f".dk/specs/{FEATURE}/notes.md", "a note\n", "spec: notes")


def main_advanced(repo):
    verify(repo, "T001", "a.py")
    verify(repo, "T002", "b.py")
    advance_main(repo)


def sibling_merge(repo):
    verify(repo, "T001", "a.py")
    verify(repo, "T002", "b.py")
    repo.git("switch", "-q", "-c", "sibling")
    commit(repo, "sibling.txt")
    repo.git("switch", "-q", FEATURE)
    repo.git("merge", "-q", "--no-ff", "-m", "merge sibling", "sibling")


def lane_merge(repo):
    verify(repo, "T001", "a.py")
    repo.git("switch", "-q", "-c", "lane")
    verify(repo, "T002", "b.py")
    repo.git("switch", "-q", FEATURE)
    repo.git("merge", "-q", "--no-ff", "-m", "merge a verified lane", "lane")


def fast_forwarded(repo):
    advance_main(repo)
    repo.git("merge", "-q", "--ff-only", "origin/main")


def amended(repo):
    verify(repo, "T001", "a.py")
    verify(repo, "T002", "b.py")
    repo.git("commit", "-q", "--amend", "--no-edit")


SHAPES = [spec_only, main_advanced, sibling_merge, lane_merge, fast_forwarded, amended]


@pytest.mark.parametrize("shape", SHAPES, ids=[s.__name__ for s in SHAPES])
def test_no_false_alarms(tmp_path, shape):
    """Control (SC-003): none of these moves the base of the feature, so none may say NOT VERIFIED.
    Green before the feature and after it."""
    repo = project(tmp_path)
    shape(repo)
    no_alarm(repo)
