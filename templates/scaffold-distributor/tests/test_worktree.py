"""T063 — git worktree lifecycle: create, merge, conflict path preserves rejected."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from dkd.git.worktree import (
    create_worktree,
    discard_worktree,
    merge_back,
    preserve_rejected,
    prune_orphan_task_worktrees,
    remove_worktree,
    worktree_has_changes,
)


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def test_create_and_remove_worktree(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-001")
    assert wt.path.is_dir()
    assert wt.parent_branch == "main"
    assert (wt.path / "README.md").exists()
    remove_worktree(repo, wt, force=True)
    assert not wt.path.exists()


def test_merge_back_fast_forward(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-002")
    # Add a commit inside the worktree.
    (wt.path / "new.txt").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)
    new_sha = merge_back(repo, wt)
    assert new_sha
    # The parent branch should now contain new.txt.
    assert (repo / "new.txt").exists()
    remove_worktree(repo, wt, force=True)


def test_preserve_rejected_moves_path(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-003")
    target = preserve_rejected(repo, wt, "rid-003")
    assert target.exists()
    assert target.name == "rejected"
    assert "rid-003" in str(target)


def test_merge_back_conflict_raises(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    # Branch the worktree first, then move main forward independently so the
    # worktree branch can no longer fast-forward into main.
    wt = create_worktree(repo, run_id="rid-004")
    (wt.path / "shared.txt").write_text("worktree\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)

    (repo / "shared.txt").write_text("parent\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "parent commit"], cwd=repo, check=True)

    with pytest.raises(RuntimeError):
        merge_back(repo, wt)  # ff-only fails because branches have diverged

    remove_worktree(repo, wt, force=True)


def test_preserve_rejected_leaves_a_valid_worktree_with_the_work_committed(
    tmp_path: Path,
) -> None:
    """DK-OS-v3: `shutil.move` + `prune` left a `.git` file pointing at a pruned admin
    dir, and the branch had no commits — the only copy of the work was loose files."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-005")
    (wt.path / "work.py").write_text("print('the attempt')\n", encoding="utf-8")
    (wt.path / "README.md").write_text("edited\n", encoding="utf-8")
    (wt.path / ".dk" / "runs" / "r1").mkdir(parents=True)
    (wt.path / ".dk" / "runs" / "r1" / "result.json").write_text("{}", encoding="utf-8")

    target = preserve_rejected(repo, wt, "rid-005")

    status = subprocess.run(["git", "-C", str(target), "status", "--porcelain"],
                            capture_output=True, text=True)
    assert status.returncode == 0, status.stderr
    log = subprocess.run(
        ["git", "-C", str(target), "log", "-1", "--format=%an <%ae>|%cn|%B", wt.branch],
        capture_output=True, text=True, check=True).stdout
    assert log.startswith("Dkify by Data Kinetic <dkify@datakinetic.com>|Dkify by Data Kinetic|")
    assert "Run-Id: rid-005" in log
    assert "Buy the ticket. Take the ride." in log
    names = subprocess.run(["git", "-C", str(target), "show", "--name-only", "--format=",
                            wt.branch], capture_output=True, text=True, check=True).stdout
    assert set(names.split()) == {"README.md", "work.py"}  # pipeline paths left out
    listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout
    assert str(target.resolve()) in listed or str(target) in listed


def test_preserve_rejected_with_nothing_to_commit_still_moves_validly(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-006")
    target = preserve_rejected(repo, wt, "rid-006")
    assert subprocess.run(["git", "-C", str(target), "status"],
                          capture_output=True).returncode == 0


def test_merge_back_merges_when_the_parent_moved_without_conflict(tmp_path: Path) -> None:
    """The pipeline commits bookkeeping (blockers.md) in main while a worktree task runs;
    a clean divergence must still merge rather than read as a conflict."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-007")
    (wt.path / "task.txt").write_text("task\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "task"], cwd=wt.path, check=True)
    (repo / "blockers.md").write_text("- B001\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "bookkeeping"], cwd=repo, check=True)
    landed = merge_back(repo, wt)
    assert (repo / "task.txt").exists() and (repo / "blockers.md").exists()
    # Rebased in the worktree, fast-forwarded in main: linear, no merge commit.
    merges = subprocess.run(["git", "log", "--merges", "--format=%H"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout
    assert merges == ""
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo,
                          capture_output=True, text=True, check=True).stdout.strip()
    assert landed == head
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout
    assert status.strip() == "" or all(".dk/" in line for line in status.splitlines())
    remove_worktree(repo, wt, force=True)


# --- concurrent worktree admin (the #305 wave flake) ----------------------------------------


def test_a_parallel_waves_worktree_adds_never_overlap(tmp_path: Path, monkeypatch) -> None:
    """`--parallel` creates every task's worktree at once, one per thread. Two overlapping
    `git worktree add`s race: the second lists the first's half-built admin dir and dies
    with "failed to read .git/worktrees/<id>/commondir". CI hit it twice after #305.
    Deterministic: each worktree command is slowed so unserialized calls WOULD overlap."""
    import threading
    import time

    import dkd.git.worktree as worktree

    repo = _init_repo(tmp_path)
    real = worktree._run
    guard = threading.Lock()
    state = {"in_flight": 0, "max": 0}

    def slow_run(args, cwd):
        if args[1] != "worktree":
            return real(args, cwd)
        with guard:
            state["in_flight"] += 1
            state["max"] = max(state["max"], state["in_flight"])
        try:
            time.sleep(0.05)
            return real(args, cwd)
        finally:
            with guard:
                state["in_flight"] -= 1

    monkeypatch.setattr(worktree, "_run", slow_run)
    start = threading.Barrier(4)
    made, errors = [], []

    def add(i: int) -> None:
        start.wait()
        try:
            made.append(create_worktree(repo, run_id=f"rid-par-{i}"))
        except RuntimeError as exc:
            errors.append(exc)

    threads = [threading.Thread(target=add, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(made) == 4 and all(wt.path.is_dir() for wt in made)
    assert state["max"] == 1


def test_a_failed_worktree_add_carries_gits_whole_answer(tmp_path: Path) -> None:
    """git prints "Preparing worktree (new branch …)" on stderr BEFORE the fatal line, and
    a one-line summary (pytest's, a log's) showed only that. The first line now carries the
    fatal line; everything git said follows. The branch already exists here."""
    repo = _init_repo(tmp_path)
    subprocess.run(["git", "branch", "dkd/wt/rid-dup"], cwd=repo, check=True)
    with pytest.raises(RuntimeError) as info:
        create_worktree(repo, run_id="rid-dup")
    head, _, rest = str(info.value).partition("\n")
    assert re.match(r"git worktree add failed \(exit \d+\): fatal: ", head)
    assert "already exists" in head
    assert "Preparing worktree (new branch 'dkd/wt/rid-dup')" in rest


# --- in-flight worktree cleanup after an interrupted wave (#312) ----------------------------


def test_worktree_has_changes_is_false_for_a_pristine_worktree(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-008")
    assert worktree_has_changes(wt) is False
    remove_worktree(repo, wt, force=True)


def test_worktree_has_changes_is_true_for_uncommitted_work(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-009")
    (wt.path / "work.py").write_text("x = 1\n", encoding="utf-8")
    assert worktree_has_changes(wt) is True
    remove_worktree(repo, wt, force=True)


def test_worktree_has_changes_is_true_for_a_committed_task_branch(tmp_path: Path) -> None:
    """Round-2 fix: a task that committed and was then interrupted before merge-back has
    a perfectly clean working tree — nothing left to stage — but real work sitting only
    on its branch. Reading that as "no changes" would let a caller `branch -D` it away."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-010")
    (wt.path / "work.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=wt.path,
                            capture_output=True, text=True, check=True).stdout
    assert status.strip() == ""  # working tree really is clean; only the commit counts
    assert worktree_has_changes(wt) is True
    remove_worktree(repo, wt, force=True)


def test_worktree_has_changes_ignores_pipeline_owned_paths(tmp_path: Path) -> None:
    """A worktree that only carries dkd's own `.dk/runs/` telemetry — no task work —
    must not read as having changes worth preserving."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-011")
    (wt.path / ".dk" / "runs" / "r1").mkdir(parents=True)
    (wt.path / ".dk" / "runs" / "r1" / "result.json").write_text("{}", encoding="utf-8")
    assert worktree_has_changes(wt) is False
    remove_worktree(repo, wt, force=True)


def test_discard_worktree_removes_directory_and_branch(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-012")
    discard_worktree(repo, wt)
    assert not wt.path.exists()
    branches = subprocess.run(["git", "branch", "--list", wt.branch], cwd=repo,
                              capture_output=True, text=True, check=True).stdout
    assert branches.strip() == ""


# --- orphan `dkd/wt/*` worktrees swept at walk start, after a hard kill (#312) --------------


def test_prune_orphan_task_worktrees_removes_a_clean_one(tmp_path: Path) -> None:
    """A `dkd/wt/*` worktree with no changes and no commits — as if the task never even
    got started before the process was killed — is discarded along with its branch."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-orphan-clean")

    handled = prune_orphan_task_worktrees(repo)

    assert handled == [wt.path]
    assert not wt.path.exists()
    branches = subprocess.run(["git", "branch", "--list", wt.branch], cwd=repo,
                              capture_output=True, text=True, check=True).stdout
    assert branches.strip() == ""
    listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout
    assert str(wt.path) not in listed


def test_prune_orphan_task_worktrees_preserves_one_with_commits(tmp_path: Path) -> None:
    """A `dkd/wt/*` worktree that already committed — as if the task finished and was
    killed before merge-back — is preserved as a valid worktree, not discarded."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-orphan-committed")
    (wt.path / "work.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)

    handled = prune_orphan_task_worktrees(repo)

    assert handled == [wt.path]
    target = repo / ".dk" / "telemetry" / "runs" / "rid-orphan-committed" / "rejected"
    assert target.exists()
    status = subprocess.run(["git", "-C", str(target), "status", "--porcelain"],
                            capture_output=True, text=True)
    assert status.returncode == 0, status.stderr  # still a VALID worktree
    names = subprocess.run(["git", "-C", str(target), "show", "--name-only", "--format=",
                            wt.branch], capture_output=True, text=True, check=True).stdout
    assert "work.py" in names.split()


def test_prune_orphan_task_worktrees_leaves_the_main_worktree_and_other_branches_alone(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)
    subprocess.run(["git", "branch", "feature/not-dkd"], cwd=repo, check=True)

    handled = prune_orphan_task_worktrees(repo)

    assert handled == []
    assert (repo / "README.md").exists()  # the main worktree itself untouched
    branches = subprocess.run(["git", "branch", "--list"], cwd=repo,
                              capture_output=True, text=True, check=True).stdout
    assert "feature/not-dkd" in branches


def test_prune_orphan_task_worktrees_is_a_no_op_with_nothing_to_prune(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    assert prune_orphan_task_worktrees(repo) == []
