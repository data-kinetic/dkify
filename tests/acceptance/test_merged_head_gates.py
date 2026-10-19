"""dkify#708: HEAD took in the default branch, and no run of every gate has seen the merged tree.

Black-box, in throwaway repos with a bare `origin` and a remote HEAD, `DKIFY_HOME` in a temp dir."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_swarm import LANE_GATES, STAGE, TWO_WAVES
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


def json_result(repo, *argv: str) -> dict:
    out = repo.dk("--json", *argv, expect=0)
    return [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")][-1]


def tasks_json(repo) -> dict:
    return json_result(repo, "tasks")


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

def full_lines(repo) -> list[dict]:
    path = repo.root / ".dk" / "runs" / "full-gates.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def head_of(repo) -> str:
    return repo.git("rev-parse", "HEAD").strip()


def run_gates(repo, *args: str, expect: int | None = 0):
    return repo.dk("gates", "run", *args, expect=expect)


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


def test_no_gates_configured_on_a_clean_tree_records_a_pass_and_exits_3(tmp_path):
    repo = project(tmp_path, gates='[gates]\npreset = "none"\n')
    run_gates(repo, expect=3)
    assert len(full_lines(repo)) == 1
    assert full_lines(repo)[0]["verdict"] == "pass" and full_lines(repo)[0]["head"] == head_of(repo)


def test_swarm_merge_records_its_full_run(tmp_path):
    repo = swarm_repo(tmp_path, TWO_WAVES, config=LANE_GATES)  # lane gate `ok` in the lane, then `full` (red) on the merge
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    repo.work(prepared["lanes"][0], prepared["run"], 1, {"a.py": "a = 1\n"})
    repo.result("swarm", "merge", "--run", prepared["run"], expect=1)
    assert len(full_lines(repo)) == 1
    line = full_lines(repo)[0]
    assert line["source"] == "swarm merge" and line["verdict"] == "fail" and line["failed"] == "full"
    manifest = json.loads((repo.root / ".dk" / "runs" / prepared["run"] / "swarm.json").read_text())
    assert line["head"] == manifest["full_gates"]["head"] and line["run_id"] == prepared["run"]


# --- US1: every surface says NOT VERIFIED until a green full run on the merged head ---

RED_T008 = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T008: dkify tasks and stage close ignore the merged head")
RED_T009 = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T009: the dashboard and the PR digest ignore the merged head")
# #708: a gate that fails only when both sides' files exist, a semantic conflict no textual merge can see
BOTH = '[gates]\npreset = "none"\nextra = [{ name = "both", run = %s }]\n' % json.dumps(
    "sh -c '! { test -f from_main.txt && test -f from_feature.txt; }'")
TASKS_FF = TASKS.replace("`a.py`", "`from_feature.txt`")
THREE = TASKS_FF + "- [ ] T003 Third — `c.py`\n"


def took_in_main(tmp_path: Path, gates: str = BOTH, tasks: str = TASKS_FF, how: str = "merge"):
    """A feature with two verified tasks, one of them creating from_feature.txt, then origin/main (which holds
    from_main.txt) merged in or rebased onto. Returns (repo, the first 12 of origin/main)."""
    repo = project(tmp_path, gates=gates, tasks=tasks)
    repo.write(f".dk/specs/{FEATURE}/stage-status.md", STAGE)
    repo.commit_all("stage status")
    verify(repo, "T001", "from_feature.txt")
    verify(repo, "T002", "b.py")
    advance_main(repo, "from_main.txt")
    if how == "merge":
        repo.git("merge", "-q", "--no-edit", "origin/main")
    else:
        repo.git("rebase", "-q", "origin/main")
    return repo, repo.git("rev-parse", "origin/main").strip()[:12]


def said(repo, *argv: str, expect: int | None = None) -> str:
    out = repo.dk(*argv, expect=expect)
    return out.stdout + out.stderr


@RED_T008
def test_merge_of_main_is_not_verified_until_a_green_full_run(tmp_path):
    repo, fork = took_in_main(tmp_path)
    line = f"NOT VERIFIED: HEAD took in origin/main at {fork} (a merge or a rebase) after the last run of every gate"
    assert line in said(repo, "tasks", expect=0)
    assert (tasks_json(repo).get("merged_head") or "").startswith(line)
    closing = said(repo, "stage", "close", "--feature", FEATURE, "--next-action", "x", "--no-evidence", expect=2)
    assert "Stage 1 cannot close: NOT VERIFIED" in closing
    said(repo, "gates", "run", expect=1)  # the semantic conflict: both files exist now
    head = head_of(repo)[:12]
    assert f"NOT VERIFIED: gate both failed on {head} (both: exit 1); fix it, commit, then `dkify gates run`" in said(repo, "tasks")
    repo.git("rm", "-q", "from_feature.txt")
    repo.git("commit", "-qm", "fix the conflict")
    said(repo, "gates", "run", expect=0)
    assert "NOT VERIFIED" not in said(repo, "tasks") and tasks_json(repo).get("merged_head", "absent") is None
    assert "cannot close: NOT VERIFIED" not in said(repo, "stage", "close", "--feature", FEATURE, "--next-action", "x", "--no-evidence")


@RED_T008
def test_rebase_onto_main_is_not_verified(tmp_path):
    repo, fork = took_in_main(tmp_path, how="rebase")
    assert f"NOT VERIFIED: HEAD took in origin/main at {fork}" in said(repo, "tasks", expect=0)
    assert (tasks_json(repo).get("merged_head") or "").startswith("NOT VERIFIED: HEAD took in origin/main")


@RED_T008
def test_a_red_full_run_names_the_gate_and_the_newest_run_decides(tmp_path):
    repo, _ = took_in_main(tmp_path)
    said(repo, "gates", "run", expect=1)
    assert f"NOT VERIFIED: gate both failed on {head_of(repo)[:12]}" in said(repo, "tasks")
    repo.git("rm", "-q", "from_feature.txt")
    repo.git("commit", "-qm", "fix")
    said(repo, "gates", "run", expect=0)
    assert tasks_json(repo).get("merged_head", "absent") is None  # pass
    repo.write("from_feature.txt", "again\n")
    repo.commit_all("break it again")
    said(repo, "gates", "run", expect=1)
    assert f"NOT VERIFIED: gate both failed on {head_of(repo)[:12]}" in said(repo, "tasks")  # red on a later covering head
    repo.git("rm", "-q", "from_feature.txt")
    repo.git("commit", "-qm", "fix again")
    said(repo, "gates", "run", expect=0)
    assert tasks_json(repo).get("merged_head", "absent") is None


@RED_T008
def test_a_full_task_verify_after_the_merge_clears_it(tmp_path):
    repo, fork = took_in_main(tmp_path, gates=GREEN, tasks=THREE)
    assert f"NOT VERIFIED: HEAD took in origin/main at {fork}" in said(repo, "tasks")
    verify(repo, "T003", "c.py")  # a task verified on the merged tree runs every gate: that is a full run
    assert "NOT VERIFIED" not in said(repo, "tasks") and tasks_json(repo).get("merged_head", "absent") is None


@RED_T008
def test_a_swarm_full_run_counts_and_a_red_one_is_reported_once(tmp_path):
    repo = swarm_repo(tmp_path, TWO_WAVES, config=LANE_GATES)
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    repo.work(prepared["lanes"][0], prepared["run"], 1, {"a.py": "a = 1\n"})
    repo.result("swarm", "merge", "--run", prepared["run"], expect=1)  # red full gates, recorded as a swarm run
    out = repo.dk("tasks", expect=0).stdout
    assert sum("NOT VERIFIED" in line for line in out.splitlines()) == 1  # #666's line, not a second one
    assert json_result(repo, "tasks").get("merged_head", "absent") is None


@RED_T009
def test_dashboard_and_pr_digest_carry_the_line(tmp_path):
    repo, fork = took_in_main(tmp_path)
    line = f"NOT VERIFIED: HEAD took in origin/main at {fork}"
    repo.dk("dashboard", "--feature", FEATURE, expect=0)
    data = json.loads((repo.root / ".dk" / "runs" / "dashboard" / "data.json").read_text())
    assert (data.get("merged_head") or "").startswith(line)
    assert "NOT VERIFIED" in (repo.root / ".dk" / "runs" / "dashboard" / "index.html").read_text()
    assert (json_result(repo, "report", "log", "--feature", FEATURE).get("merged_head") or "").startswith(line)
    assert f"**NOT VERIFIED**: HEAD took in origin/main at {fork}" in said(repo, "report", "log", "--feature", FEATURE, "--md", expect=0)
