"""dkify#708: HEAD took in the default branch, and no run of every gate has seen the merged tree.

Black-box, in throwaway repos with a bare `origin` and a remote HEAD, `DKIFY_HOME` in a temp dir."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_swarm import LANE_GATES, TWO_WAVES
from test_swarm import make_repo as swarm_repo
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


# --- US2: a clean full run on a committed head is recorded ---

RED_T006 = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T006: gates run records nothing")


def full_lines(repo) -> list[dict]:
    path = repo.root / ".dk" / "runs" / "full-gates.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def head_of(repo) -> str:
    return repo.git("rev-parse", "HEAD").strip()


def run_gates(repo, *args: str, expect: int | None = 0):
    return repo.dk("gates", "run", *args, expect=expect)


@RED_T006
def test_gates_run_records_only_a_clean_full_run(tmp_path):
    repo = project(tmp_path)
    out = run_gates(repo).stdout
    assert len(full_lines(repo)) == 1
    line = full_lines(repo)[0]
    assert line["head"] == head_of(repo) and line["feature"] == FEATURE and line["source"] == "gates run"
    assert line["verdict"] == "pass" and line["failed"] is None and line["run_id"]
    assert f"recorded as the full-gates run on {head_of(repo)[:12]}" in out
    # a subset, a base and an uncommitted change each say why and append nothing
    for args, why in ((("--only", "ok"), "--only"), (("--base", "HEAD"), "--base")):
        text = run_gates(repo, *args).stdout
        assert f"not recorded as HEAD's full run ({why})" in text
    repo.write("junk.txt", "x\n")
    assert "not recorded as HEAD's full run (uncommitted or untracked changes)" in run_gates(repo).stdout
    assert len(full_lines(repo)) == 1
    (repo.root / "junk.txt").unlink()
    # an uncommitted checkpoint under dkify's own paths does not stop the record
    repo.write(f".dk/specs/{FEATURE}/memory/build.json", "{}\n")
    assert "recorded as the full-gates run on" in run_gates(repo).stdout
    assert len(full_lines(repo)) == 2


@RED_T006
def test_a_changed_only_gate_on_a_clean_tree_checks_the_branch_since_the_fork(tmp_path):
    seen = tmp_path / "seen.txt"
    command = f"sh -c 'echo \"$@\" > {seen}' x"
    config = '[gates]\npreset = "none"\nextra = [{ name = "ch", run = %s, changed_only = true }]\n' % json.dumps(command)
    repo = project(tmp_path, gates=config)
    verify(repo, "T001", "a.py")
    seen.unlink()
    run_gates(repo)
    assert seen.is_file() and "a.py" in seen.read_text()  # the branch's files, not an empty diff
    assert len(full_lines(repo)) == 1


@RED_T006
def test_no_gates_configured_on_a_clean_tree_records_a_pass_and_exits_3(tmp_path):
    repo = project(tmp_path, gates='[gates]\npreset = "none"\n')
    run_gates(repo, expect=3)
    assert len(full_lines(repo)) == 1
    assert full_lines(repo)[0]["verdict"] == "pass" and full_lines(repo)[0]["head"] == head_of(repo)


@RED_T006
def test_swarm_merge_records_its_full_run(tmp_path):
    repo = swarm_repo(tmp_path, TWO_WAVES, config=LANE_GATES)  # lane gate `ok` in the lane, then `full` (red) on the merge
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    repo.work(prepared["lanes"][0], prepared["run"], 1, {"a.py": "a = 1\n"})
    repo.result("swarm", "merge", "--run", prepared["run"], expect=1)
    assert len(full_lines(repo)) == 1
    line = full_lines(repo)[0]
    assert line["source"] == "swarm merge" and line["verdict"] == "fail" and line["failed"] == "full"
    assert line["head"] == repo.git("rev-parse", "HEAD").strip() and line["run_id"] == prepared["run"]
