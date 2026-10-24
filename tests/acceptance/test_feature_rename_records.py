"""Black-box: after `dkify feature rename` the work goes on under the new name with nothing to repair (US3).

v3.9's rename moves the folder and leaves `.dk/runs/tasks.jsonl` under the old name, so a renamed folder loses a hold, a
wait for a merge and the attempt count. 739 appends each task's latest attempt under the new name (`renamed_from`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_task_loop import Repo, make_repo, sh

OLD, NEW, OTHER = "003-x", "004-x", "002-y"
TASKS = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 One — `a.py`\n- [ ] T002 Two — `b.py`\n- [ ] T003 Three — `c.py`\n- [ ] T004 Four — `d.py`\n"
GATES = '[gates]\npreset = "none"\nextra = [{ name = "g", run = "sh -c \'test ! -f bad.txt\'" }]\n'
COMMIT = ["git", "commit", "-qm", f"docs({NEW}): rename feature {OLD} to {NEW}", "--", f".dk/specs/{OLD}", f".dk/specs/{NEW}"]


def attempt_line(feature: str, task: str, outcome: str, **more: object) -> str:
    fields = {"schema": "dk.task-attempt.v1", "ts": "2026-10-19T10:00:00+0000", "feature": feature, "task": task,
              "attempt": 1, "run_id": f"planted-{feature}-{task}", "outcome": outcome, "commit": None, **more}
    return json.dumps(fields)


def plant(repo: Repo, rel: str, text: str) -> None:
    path = repo.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        out.write(text)


def feature_repo(tmp_path: Path) -> Repo:
    """A feature `003-x` on its own branch, with a bare origin whose HEAD is main."""
    repo = make_repo(tmp_path, TASKS, config=GATES)
    repo.git("mv", ".dk/specs/001-demo", f".dk/specs/{OLD}")
    repo.write(f".dk/specs/{OLD}/spec.md", f"# Feature specification: x\n\n**Feature**: `{OLD}`   **Branch**: `{OLD}`\n")
    repo.commit_all("name the feature")
    bare = tmp_path / "origin.git"
    sh(tmp_path, "git", "init", "-q", "--bare", str(bare))
    repo.git("remote", "add", "origin", str(bare))
    repo.git("push", "-q", "origin", "main")
    repo.git("fetch", "-q", "origin")
    repo.git("remote", "set-head", "origin", "main")
    repo.git("switch", "-q", "-c", OLD)
    return repo


def verify(repo: Repo, task: str, rel: str, *, expect: int = 0, feature: str | None = None) -> None:
    flags = ["--feature", feature] if feature else []
    repo.dk("task", "begin", task, *flags, expect=0)
    repo.write(rel, "x = 1\n")
    repo.dk("task", "verify", task, expect=expect)


def json_result(repo: Repo, *argv: str) -> dict:
    out = repo.dk("--json", *argv, expect=0).stdout
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")][-1]


def tasks_json(repo: Repo) -> dict:
    return json_result(repo, "tasks")


def states(repo: Repo) -> dict[str, str]:
    return {t["id"]: t["state"] for t in tasks_json(repo)["tasks"]}


def lines(repo: Repo, rel: str = ".dk/runs/tasks.jsonl") -> list[str]:
    path = repo.root / rel
    return path.read_text().splitlines() if path.is_file() else []


def test_done_when_task_verify_works_under_the_new_name(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    verify(repo, "T001", "a.py", feature=OLD)
    repo.dk("task", "begin", "T002", "--feature", OLD, expect=0)
    repo.write("b.py", "x = 0\n")
    repo.write("bad.txt", "red\n")
    repo.dk("task", "verify", "T002", expect=1)  # a red gate: attempt 1 is recorded, the tree is rolled back
    repo.dk("task", "abandon", "T002", expect=0)  # the rename refuses while a task of the feature is open
    (repo.root / "bad.txt").unlink()  # undeclared, so verify left it alone (#754)
    before = max(json.loads(line)["attempt"] for line in lines(repo) if '"T002"' in line)
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    repo.git(*COMMIT[1:])  # the commit the rename leaves staged
    # nothing else runs between the commit and these: no --feature, no `feature use`
    view = tasks_json(repo)
    assert view["feature"] == NEW and states(repo)["T001"] == "landed"
    repo.dk("task", "begin", "T002", expect=0)
    repo.write("b.py", "x = 1\n")
    repo.dk("task", "verify", "T002", expect=0)
    last = [json.loads(line) for line in lines(repo)][-1]
    assert last["feature"] == NEW and last["task"] == "T002" and last["outcome"] == "done" and last["attempt"] == before + 1


def test_held_and_awaiting_merge_survive_and_history_stays(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    verify(repo, "T001", "a.py", feature=OLD)
    plant(repo, ".dk/runs/tasks.jsonl", attempt_line(OLD, "T003", "blocked", blockers=["no access"]) + "\n")
    plant(repo, ".dk/runs/tasks.jsonl", attempt_line(OLD, "T004", "done", commit="1" * 40) + "\n")  # a commit that is not in HEAD
    plant(repo, ".dk/runs/tasks.jsonl", attempt_line(OTHER, "T001", "done", commit="abc123") + "\n")
    assert states(repo)["T003"] == "held" and states(repo)["T004"] == "awaiting_merge"
    before = lines(repo)
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    repo.git(*COMMIT[1:])
    shown = json_result(repo, "tasks", "--feature", NEW)
    by_id = {t["id"]: t["state"] for t in shown["tasks"]}
    assert by_id["T001"] == "landed" and by_id["T003"] == "held" and by_id["T004"] == "awaiting_merge"
    after = lines(repo)
    assert after[: len(before)] == before  # history is kept byte for byte, in order
    appended = [json.loads(line) for line in after[len(before):]]
    assert appended and all(a["feature"] == NEW and a["renamed_from"] == OLD for a in appended)
    repo.dk("feature", "rename", OLD, NEW, expect=0)  # already moved: it carries what is missing, and there is nothing
    assert lines(repo) == after
    from dkify import report

    assert [a for a in report.attempt_lines([json.loads(line) for line in after]) if a.get("renamed_from")] == []


def test_a_second_checkout_moves_only_its_records(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    second = Repo(tmp_path / "second", tmp_path / "home")
    repo.git("worktree", "add", "-q", "-b", "second", str(second.root), OLD)
    plant(second, ".dk/runs/tasks.jsonl", attempt_line(OLD, "T001", "gate_failed") + "\n")
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    repo.git(*COMMIT[1:])
    second.git("merge", "-q", "--ff-only", OLD)  # takes the committed rename
    head = second.head()
    out = second.dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert f"feature {OLD} was already moved to {NEW} here; carried 1 task record(s)" in out
    assert second.head() == head and second.git("status", "--porcelain", "--untracked-files=no").strip() == ""
    t1 = next(t for t in json_result(second, "tasks", "--feature", NEW)["tasks"] if t["id"] == "T001")
    assert t1["attempt"] is not None


@pytest.mark.parametrize("busy", ["task", "swarm"])
def test_an_already_moved_checkout_refuses_open_work(tmp_path: Path, busy: str) -> None:
    repo = feature_repo(tmp_path)
    second = Repo(tmp_path / "second", tmp_path / "home")
    repo.git("worktree", "add", "-q", "-b", "second", str(second.root), OLD)
    plant(second, ".dk/runs/tasks.jsonl", attempt_line(OLD, "T004", "gate_failed") + "\n")
    if busy == "task":
        second.dk("task", "begin", "T001", "--feature", OLD, expect=0)
    else:
        plant(second, ".dk/runs/review-busy/swarm.json", json.dumps({"run": "review-busy", "feature": OLD,
                                                                 "status": "prepared"}))
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    repo.git(*COMMIT[1:])
    second.git("merge", "-q", "--ff-only", OLD)
    head, before = second.head(), lines(second)
    out = second.dk("feature", "rename", OLD, NEW, expect=1)
    assert "open on" in out.stdout + out.stderr
    assert second.head() == head and lines(second) == before
