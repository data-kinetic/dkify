"""Black-box: a rename that would lose work, mix in other changes or collide is refused with exit 2, names its
remedy and changes nothing (US5); the exit 1 cases put everything back."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from test_feature_rename_records import NEW, OLD, TASKS, feature_repo
from test_task_loop import Repo, sh

RED = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T009: the refusals do not exist yet")
NOTES = f"See `.dk/specs/{OLD}/plan.md` for the plan.\n"
OTHER_TASKS = "# Tasks\n\n- [ ] T001 Other — `y.py`\n"


def committed_repo(tmp_path: Path) -> Repo:
    repo = feature_repo(tmp_path)
    repo.write("docs/notes.md", NOTES)  # a tracked file the rename would rewrite
    repo.commit_all("notes")
    return repo


def snapshot(repo: Repo) -> dict:
    """Every file outside .git by content hash, the index, HEAD and the status: what a refusal must leave as it was."""
    files = {}
    for root, dirs, names in os.walk(repo.root):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for name in names:
            path = Path(root) / name
            files[str(path.relative_to(repo.root))] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "link"
    git = (lambda *a: repo.git(*a)) if (repo.root / ".git").exists() else (lambda *a: "")
    return {"files": files, "index": git("ls-files", "-s"), "head": git("rev-parse", "HEAD") if (repo.root / ".git").exists() else "",
            "status": git("status", "--porcelain")}


def folder_exists(repo: Repo) -> None:
    repo.write(f".dk/specs/{NEW}/tasks.md", OTHER_TASKS)
    repo.commit_all("a folder under the new name")


def number_taken(repo: Repo) -> None:
    repo.git("switch", "-q", "-c", "topic/x", "main")
    repo.write(".dk/specs/004-elsewhere/spec.md", "# Spec\n")
    repo.commit_all("a spec on another branch")
    repo.git("push", "-q", "origin", "topic/x")
    repo.git("fetch", "-q", "origin")
    repo.git("switch", "-q", OLD)


def dirty_tracked(repo: Repo) -> None:
    repo.write("docs/notes.md", NOTES + "my edit\n")


def open_task_elsewhere(repo: Repo) -> None:
    repo.write(".dk/specs/002-y/tasks.md", OTHER_TASKS)
    repo.commit_all("another feature")
    repo.dk("task", "begin", "T001", "--feature", "002-y", expect=0)


def prepared_swarm(repo: Repo) -> None:
    run = repo.root / ".dk/runs/swarm-p"
    run.mkdir(parents=True)
    (run / "swarm.json").write_text(json.dumps(
        {"run": "swarm-p", "feature": OLD, "status": "prepared", "wave": 1, "lead_branch": OLD, "created": 1}))


def moved_but_uncommitted(repo: Repo) -> None:
    repo.git("mv", f".dk/specs/{OLD}", f".dk/specs/{NEW}")


def nothing(repo: Repo) -> None:
    pass


# (id, setup, the arguments after `rename`, the remedy text as a regular expression)
CASES: list[tuple[str, Callable[[Repo], None], tuple[str, ...], str]] = [
    ("folder-exists", folder_exists, (OLD, NEW), re.escape(f"{NEW} is taken: its folder exists here")),
    ("number-taken", number_taken, (OLD, "004"),
     re.escape("number 004 is taken (a branch, the specs on a branch, or another worktree use it); the next free number is 005: "
               f"dkify feature rename {OLD} 005")),
    ("bad-name", nothing, (OLD, "Bad_Name"),
     re.escape("'Bad_Name' is not a new feature name: give NNN-slug, or a number that keeps the slug")),
    ("same-name", nothing, (OLD, OLD), re.escape(f"'{OLD}' is not a new feature name")),
    ("dirty-tracked-file", dirty_tracked, (OLD, NEW), r"1 tracked file\(s\) have uncommitted changes; commit or stash them, then rename"),
    ("open-task", open_task_elsewhere, (OLD, NEW),
     re.escape("T001 is open in this checkout (feature 002-y): finish it with dkify task verify T001 or dkify task abandon T001 first")),
    ("prepared-swarm", prepared_swarm, (OLD, NEW),
     re.escape("swarm run swarm-p of 003-x is still out (wave 1): dkify swarm merge --run swarm-p or dkify swarm abort --run swarm-p first")),
    ("already-moved-with-a-dirty-tree", moved_but_uncommitted, (OLD, NEW),
     r"\d+ tracked file\(s\) have uncommitted changes; commit or stash them, then rename"),
]


@RED
@pytest.mark.parametrize(("setup", "args", "remedy"), [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_each_refusal_changes_nothing(tmp_path: Path, setup, args, remedy) -> None:
    repo = committed_repo(tmp_path)
    setup(repo)
    before = snapshot(repo)
    out = repo.dk("feature", "rename", *args, expect=2)
    assert re.search(remedy, out.stdout + out.stderr), out.stdout + out.stderr
    assert snapshot(repo) == before


@RED
def test_a_directory_without_git_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    repo = Repo(root, tmp_path / "home")
    repo.dk("init", ".", "--agents", "claude", expect=0)
    repo.write(f".dk/specs/{OLD}/tasks.md", TASKS)
    before = snapshot(repo)
    out = repo.dk("feature", "rename", OLD, NEW, expect=2)
    assert "feature rename needs git: it moves the folder with git mv and commits the rename" in out.stdout + out.stderr
    assert snapshot(repo) == before


@RED
def test_ambiguous_old_exits_1_and_a_failed_commit_puts_everything_back(tmp_path: Path) -> None:
    repo = committed_repo(tmp_path)
    repo.write(".dk/specs/003-z/tasks.md", OTHER_TASKS)
    repo.commit_all("a second 003")
    before = snapshot(repo)
    out = repo.dk("feature", "rename", "003", expect=1)
    assert "003-x" in out.stdout + out.stderr and "003-z" in out.stdout + out.stderr
    assert snapshot(repo) == before
    # a pre-commit hook that fails: the folder, the rewritten files, the index and the records are as they were
    hook = repo.root / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho 'hook says no' >&2\nexit 1\n")
    hook.chmod(0o755)
    before = snapshot(repo)
    out = repo.dk("feature", "rename", OLD, NEW, expect=1)
    assert "the rename's commit failed" in out.stdout + out.stderr and "hook says no" in out.stdout + out.stderr
    assert snapshot(repo) == before
    sh(repo.root, "git", "diff", "--quiet")
