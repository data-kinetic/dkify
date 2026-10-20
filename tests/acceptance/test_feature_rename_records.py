"""Black-box: after `dkify feature rename` the work goes on under the new name with nothing to repair (US3).

dkify's per-checkout records (attempts, full-gates runs, swarm manifests, the active feature) key on the feature's
name, so a folder renamed by hand loses a hold, an attempt count and the NOT VERIFIED flags of #708 and #666."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_task_loop import Repo, make_repo, sh

OLD, NEW, OTHER = "003-x", "004-x", "002-y"
TASKS = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 One — `a.py`\n- [ ] T002 Two — `b.py`\n- [ ] T003 Three — `c.py`\n"
GATES = '[gates]\npreset = "none"\nextra = [{ name = "g", run = "sh -c \'test ! -f bad.txt\'" }]\n'
RED = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T008: the records do not follow a rename yet")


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
    repo.git("commit", "-qm", "name the feature")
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


def tasks_json(repo: Repo) -> dict:
    out = repo.dk("--json", "tasks", expect=0).stdout
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")][-1]


def states(repo: Repo) -> dict[str, str]:
    return {t["id"]: t["state"] for t in tasks_json(repo)["tasks"]}


def lines(repo: Repo, rel: str = ".dk/runs/tasks.jsonl") -> list[str]:
    path = repo.root / rel
    return path.read_text().splitlines() if path.is_file() else []


@RED
def test_done_when_task_verify_works_under_the_new_name(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    verify(repo, "T001", "a.py", feature=OLD)
    repo.dk("task", "begin", "T002", "--feature", OLD, expect=0)
    repo.write("bad.txt", "red\n")
    repo.dk("task", "verify", "T002", expect=1)  # a red gate: attempt 1 is recorded, the tree is rolled back
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    # nothing else runs between the rename and these
    view = tasks_json(repo)
    assert view["feature"] == NEW and states(repo)["T001"] == "landed"
    repo.dk("task", "begin", "T002", expect=0)
    repo.write("b.py", "x = 1\n")
    repo.dk("task", "verify", "T002", expect=0)
    last = [json.loads(line) for line in lines(repo)][-1]
    assert last["feature"] == NEW and last["task"] == "T002" and last["attempt"] == 2 and last["outcome"] == "done"


@RED
def test_records_follow_and_others_stay(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    verify(repo, "T001", "a.py", feature=OLD)
    plant(repo, ".dk/runs/tasks.jsonl", attempt_line(OLD, "T003", "blocked", blockers=["no access"]) + "\n")
    other = attempt_line(OTHER, "T001", "done", commit="abc123") + "\n"
    plant(repo, ".dk/runs/tasks.jsonl", other)
    plant(repo, ".dk/runs/full-gates.jsonl", json.dumps({"ts": "2026-10-19T10:00:00+0000", "feature": OLD, "head": "a" * 40,
                                                         "verdict": "pass", "source": "gates run"}) + "\n")
    plant(repo, ".dk/runs/swarm-merged/swarm.json", json.dumps(
        {"run": "swarm-merged", "feature": OLD, "status": "merged", "created": 1, "lead_branch": OLD}))
    held_before = states(repo)["T003"]
    assert held_before == "held"
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    moved = [json.loads(line) for line in lines(repo) if f'"{OTHER}"' not in line]
    assert moved and all(m["feature"] == NEW and m["renamed_from"] == OLD for m in moved)
    assert [line for line in lines(repo) if f'"{OTHER}"' in line] == [other.rstrip("\n")]
    assert states(repo)["T003"] == "held" and states(repo)["T001"] == "landed"
    [gates_line] = [json.loads(line) for line in lines(repo, ".dk/runs/full-gates.jsonl")]
    assert gates_line["feature"] == NEW and gates_line["renamed_from"] == OLD
    manifest = json.loads((repo.root / ".dk/runs/swarm-merged/swarm.json").read_text())
    assert manifest["feature"] == NEW and manifest["status"] == "merged"
    assert (repo.root / ".dk/runs/active-feature").read_text().strip() == NEW


@RED
def test_merged_head_and_unverified_swarm_flags_follow(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    verify(repo, "T001", "a.py", feature=OLD)
    verify(repo, "T002", "b.py")
    plant(repo, ".dk/runs/swarm-red/swarm.json", json.dumps(
        {"run": "swarm-red", "feature": OLD, "status": "unverified", "created": 2, "lead_branch": OLD,
         "full_gates": {"verdict": "fail", "failed": "full", "reason": "full (exit 1)", "exit": 1}}))
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    out = repo.dk("tasks", expect=0)
    assert "NOT VERIFIED: the full gates on the merged head: full (exit 1)" in out.stdout + out.stderr  # #666
    assert [u["run"] for u in tasks_json(repo)["unverified"]] == ["swarm-red"]
    (repo.root / ".dk/runs/swarm-red/swarm.json").unlink()
    repo.git("switch", "-q", "main")
    repo.write("from_main.txt", "main\n")
    repo.commit_all("main moves")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", OLD)
    repo.git("fetch", "-q", "origin")
    repo.git("merge", "-q", "--no-edit", "origin/main")
    text = repo.dk("tasks", expect=0)
    assert "NOT VERIFIED: HEAD took in origin/main" in text.stdout + text.stderr  # #708
    assert (tasks_json(repo).get("merged_head") or "").startswith("NOT VERIFIED: HEAD took in origin/main")


@RED
def test_a_second_checkout_moves_only_its_records(tmp_path: Path) -> None:
    repo = feature_repo(tmp_path)
    second = Repo(tmp_path / "second", tmp_path / "home")
    repo.git("worktree", "add", "-q", "-b", "second", str(second.root), OLD)
    plant(second, ".dk/runs/tasks.jsonl", attempt_line(OLD, "T001", "gate_failed") + "\n")
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    second.git("merge", "-q", "--ff-only", OLD)  # takes the rename commit
    head = second.head()
    out = second.dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert f"feature {OLD} was already moved to {NEW} here; nothing to commit" in out
    assert second.head() == head and second.git("status", "--porcelain").strip() == ""
    [line] = [json.loads(line) for line in lines(second)]
    assert line["feature"] == NEW and line["renamed_from"] == OLD and line["task"] == "T001"
