"""T063 — git worktree lifecycle: create, merge, conflict path preserves rejected."""

from __future__ import annotations

import os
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


def test_worktree_has_changes_fails_closed_when_rev_list_cannot_answer(tmp_path: Path) -> None:
    """M1: a bad or missing parent ref must read as "has changes" (preserve), never as
    "no changes" (discard) — a caller must not delete real work just because the check
    itself broke."""
    from dataclasses import replace

    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-badparent")
    broken = replace(wt, parent_branch="no-such-branch-at-all")

    assert worktree_has_changes(broken) is True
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
#
# `create_worktree` now `git worktree lock`s every worktree it makes with this process's
# own pid — so a plain `create_worktree` + `prune_orphan_task_worktrees` in the SAME test
# process no longer reads as an orphan at all (correctly: the "owning" process, this test,
# is still alive). These tests simulate a hard-killed owner by re-locking with a dead pid
# — `_dead_pid()` spawns and waits out a real process, so the pid is genuinely free.


def _dead_pid() -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid  # waited out: this pid has already exited


def _relock(repo: Path, wt, *, pid: int, host: str | None = None, start: str = "") -> None:
    import socket

    host = socket.gethostname() if host is None else host
    subprocess.run(["git", "worktree", "unlock", str(wt.path)], cwd=repo, check=False)
    subprocess.run(
        ["git", "worktree", "lock", str(wt.path), "--reason", f"dkd pid={pid} start={start} host={host}"],
        cwd=repo, check=True,
    )


def test_prune_orphan_task_worktrees_skips_one_locked_by_a_live_pid(tmp_path: Path) -> None:
    """`create_worktree` locked this to `os.getpid()` — this test process — which is
    alive for the whole test: prune must leave it exactly alone."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-live")

    handled = prune_orphan_task_worktrees(repo)

    assert handled == []
    assert wt.path.exists()
    listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout
    assert str(wt.path) in listed
    assert "locked" in listed


def test_prune_orphan_task_worktrees_removes_a_dead_owners_clean_worktree(tmp_path: Path) -> None:
    """A `dkd/wt/*` worktree locked by a pid that is provably dead — no changes, no
    commits, as if the task never even got started before the process was killed — is
    discarded along with its branch."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-orphan-clean")
    _relock(repo, wt, pid=_dead_pid())

    handled = prune_orphan_task_worktrees(repo)

    assert handled == [wt.path]
    assert not wt.path.exists()
    branches = subprocess.run(["git", "branch", "--list", wt.branch], cwd=repo,
                              capture_output=True, text=True, check=True).stdout
    assert branches.strip() == ""
    listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout
    assert str(wt.path) not in listed


def test_prune_orphan_task_worktrees_preserves_a_dead_owners_committed_worktree(
    tmp_path: Path,
) -> None:
    """A `dkd/wt/*` worktree locked by a dead pid that already committed — as if the task
    finished and was killed before merge-back — is preserved as a valid worktree."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-orphan-committed")
    (wt.path / "work.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "wt commit"], cwd=wt.path, check=True)
    _relock(repo, wt, pid=_dead_pid())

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


def test_prune_orphan_task_worktrees_leaves_an_already_preserved_worktree_untouched(
    tmp_path: Path,
) -> None:
    """#312 round 3's regression: an earlier version swept EVERY `dkd/wt/*` worktree —
    including ones `preserve_rejected` had already moved to `.dk/telemetry/runs/<id>/
    rejected/`, which still carry a `dkd/wt/*` branch — and re-triaged them using the
    directory name `rejected` as the run-id, colliding every preserved worktree onto the
    same `runs/rejected/rejected` path and force-removing whichever got there first. A
    live `dkd/wt/*` worktree (the genuine orphan here) must be pruned; an already-
    preserved one under `runs/*/rejected` must not be touched at all, regardless of its
    branch."""
    repo = _init_repo(tmp_path)
    already = create_worktree(repo, run_id="rid-already-preserved")
    (already.path / "old-work.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=already.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "old work"], cwd=already.path, check=True)
    preserved_target = preserve_rejected(repo, already, "rid-already-preserved")
    assert preserved_target == repo / ".dk" / "telemetry" / "runs" / "rid-already-preserved" / "rejected"
    before_log = subprocess.run(["git", "-C", str(preserved_target), "log", "--format=%H"],
                                capture_output=True, text=True, check=True).stdout

    orphan = create_worktree(repo, run_id="rid-genuine-orphan")
    (orphan.path / "new-work.py").write_text("y = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=orphan.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "new work"], cwd=orphan.path, check=True)
    _relock(repo, orphan, pid=_dead_pid())

    handled = prune_orphan_task_worktrees(repo)

    assert handled == [orphan.path]  # only the genuine orphan, never the preserved one
    assert preserved_target.exists()
    after_log = subprocess.run(["git", "-C", str(preserved_target), "log", "--format=%H"],
                               capture_output=True, text=True, check=True).stdout
    assert after_log == before_log  # untouched, not re-preserved, not overwritten
    assert (preserved_target / "old-work.py").exists()
    new_target = repo / ".dk" / "telemetry" / "runs" / "rid-genuine-orphan" / "rejected"
    assert new_target.exists()
    assert (new_target / "new-work.py").exists()


def test_prune_orphan_task_worktrees_two_stale_ones_do_not_collide(tmp_path: Path) -> None:
    """Round-3 regression check from the other direction: two DIFFERENT dead-owner
    worktrees, each with their own commit, must land at their OWN `runs/<run_id>/
    rejected/`, not stomp on each other via a shared directory-name-derived id."""
    repo = _init_repo(tmp_path)
    a = create_worktree(repo, run_id="rid-stale-a")
    (a.path / "a.py").write_text("a = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=a.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "a"], cwd=a.path, check=True)
    _relock(repo, a, pid=_dead_pid())

    b = create_worktree(repo, run_id="rid-stale-b")
    (b.path / "b.py").write_text("b = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=b.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "b"], cwd=b.path, check=True)
    _relock(repo, b, pid=_dead_pid())

    handled = prune_orphan_task_worktrees(repo)

    assert set(handled) == {a.path, b.path}
    target_a = repo / ".dk" / "telemetry" / "runs" / "rid-stale-a" / "rejected"
    target_b = repo / ".dk" / "telemetry" / "runs" / "rid-stale-b" / "rejected"
    assert target_a.exists() and target_b.exists()
    assert (target_a / "a.py").exists() and not (target_a / "b.py").exists()
    assert (target_b / "b.py").exists() and not (target_b / "a.py").exists()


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


# --- round 4: the liveness check must never misjudge a LIVE owner as dead (#312) -----------
#
# `ps -o lstart=` prints the start time in the CALLER's TZ and locale. Round 3 captured it
# in the owner's environment and compared it in the walk's, so a live concurrent walk
# started under a different TZ or LC_ALL read as "pid reused" — and its in-progress
# worktree was pruned out from under it (the reviewer's `xproc.py`). These use real,
# separately-launched owner processes, each in its own TZ/locale.

_OWNER = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from dkd.git.worktree import create_worktree\n"
    "wt = create_worktree(Path(sys.argv[1]), run_id=sys.argv[2])\n"
    "(wt.path / 'wip.py').write_text('w = 1\\n')\n"
    "print('ready', flush=True)\n"
    "time.sleep(60)\n"
)


def _spawn_owner(repo: Path, run_id: str, extra_env: dict[str, str]):
    import os
    import sys

    proc = subprocess.Popen([sys.executable, "-c", _OWNER, str(repo), run_id],
                            env={**os.environ, **extra_env}, stdout=subprocess.PIPE, text=True)
    assert proc.stdout is not None
    assert proc.stdout.readline().strip() == "ready"
    return proc


def test_prune_skips_live_owners_whose_tz_and_locale_differ_from_the_walk(
    tmp_path: Path, monkeypatch
) -> None:
    repo = _init_repo(tmp_path)
    owners = [
        _spawn_owner(repo, "owner-tz", {"TZ": "America/Los_Angeles"}),
        _spawn_owner(repo, "owner-lc", {"LC_ALL": "fr_FR.ISO8859-1", "LANG": "fr_FR.ISO8859-1",
                                        "TZ": "Asia/Kolkata"}),
    ]
    try:
        # And the walk itself runs in yet another zone and locale.
        monkeypatch.setenv("TZ", "Pacific/Auckland")
        monkeypatch.setenv("LC_ALL", "de_DE.ISO8859-1")

        handled = prune_orphan_task_worktrees(repo)

        assert handled == []
        for rid in ("owner-tz", "owner-lc"):
            live = repo / ".dk" / "telemetry" / "worktrees" / rid
            assert (live / "wip.py").exists()
            assert not (repo / ".dk" / "telemetry" / "runs" / rid).exists()
    finally:
        for p in owners:
            p.kill()
            p.wait()


def test_process_start_time_does_not_depend_on_the_callers_tz_or_locale(monkeypatch) -> None:
    import os

    from dkd.git.worktree import _process_start_time

    monkeypatch.setenv("TZ", "America/Los_Angeles")
    a = _process_start_time(os.getpid())
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    monkeypatch.setenv("LC_ALL", "fr_FR.ISO8859-1")
    b = _process_start_time(os.getpid())
    assert a and a == b


def test_a_lock_from_a_different_host_counts_as_alive(tmp_path: Path) -> None:
    """A lock naming another machine's pid can't be checked from here — the safe answer
    is "alive", never "orphan", even when that pid happens to be dead HERE."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-foreign")
    (wt.path / "wip.py").write_text("w = 1\n", encoding="utf-8")
    _relock(repo, wt, pid=_dead_pid(), host="some-other-box")

    handled = prune_orphan_task_worktrees(repo)

    assert handled == []
    assert (wt.path / "wip.py").exists()


def test_the_host_comparison_is_case_insensitive(tmp_path: Path) -> None:
    """macOS reports the same machine's name with different casing depending on where it
    came from; a dead owner on THIS host must still read as dead."""
    import socket

    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-case")
    _relock(repo, wt, pid=_dead_pid(), host=socket.gethostname().swapcase())

    assert prune_orphan_task_worktrees(repo) == [wt.path]


def test_prune_resolves_a_symlinked_repo_root(tmp_path: Path) -> None:
    """git reports worktree paths fully resolved; a caller's root through a symlink
    (macOS's /tmp → /private/tmp) must still find its orphans."""
    real = tmp_path / "real"
    real.mkdir()
    repo = _init_repo(real)
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    wt = create_worktree(repo, run_id="rid-alias")
    _relock(repo, wt, pid=_dead_pid())

    assert prune_orphan_task_worktrees(alias) == [wt.path]
    assert not wt.path.exists()


# --- round 4: lock state comes from git's admin dir; add and lock are one step (#312) ------


def test_prune_reads_the_lock_from_the_admin_dir_not_porcelain(tmp_path: Path, monkeypatch) -> None:
    """git before ~2.31 doesn't print `locked` in `worktree list --porcelain`. Relying on
    it there would read every live lock as "unlocked" and prune a live walk's worktree.
    `<git-common-dir>/worktrees/<id>/locked` exists in every git that has `worktree lock`."""
    from dkd.git import worktree as W

    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-oldgit")  # locked by this live process
    real_run = W._run

    def old_git_run(args, cwd):
        proc = real_run(args, cwd)
        if args[:3] == ["git", "worktree", "list"]:
            kept = [ln for ln in proc.stdout.splitlines() if not ln.startswith("locked")]
            proc = subprocess.CompletedProcess(args, proc.returncode, "\n".join(kept) + "\n", proc.stderr)
        return proc

    monkeypatch.setattr(W, "_run", old_git_run)

    assert prune_orphan_task_worktrees(repo) == []
    assert wt.path.exists()


def _add_and_lock_calls(monkeypatch):
    from dkd.git import worktree as W

    calls: list[list[str]] = []
    real_run = W._run

    def spy(args, cwd):
        if args[:3] in (["git", "worktree", "add"], ["git", "worktree", "lock"]):
            calls.append(list(args))
        return real_run(args, cwd)

    monkeypatch.setattr(W, "_run", spy)
    return calls


def _locked_reason(repo: Path, wt) -> str | None:
    common = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=repo,
                            capture_output=True, text=True, check=True).stdout.strip()
    for admin in (repo / common / "worktrees").iterdir():
        if Path((admin / "gitdir").read_text().strip()).parent.resolve() == wt.path.resolve():
            locked = admin / "locked"
            return locked.read_text() if locked.exists() else None
    raise AssertionError("no admin dir")


def test_create_worktree_locks_in_the_same_git_call_that_adds_it(tmp_path: Path, monkeypatch) -> None:
    """No window between add and lock in which a concurrent prune could see it unlocked."""
    from dkd.git import worktree as W

    if not W._add_supports_lock_reason():
        pytest.skip("this git has no `worktree add --lock --reason`")
    repo = _init_repo(tmp_path)
    calls = _add_and_lock_calls(monkeypatch)

    wt = create_worktree(repo, run_id="rid-atomic")

    assert len(calls) == 1
    assert "--lock" in calls[0] and "--reason" in calls[0]
    assert (_locked_reason(repo, wt) or "").startswith("dkd pid=")


def test_create_worktree_falls_back_to_add_then_lock_on_an_older_git(tmp_path: Path, monkeypatch) -> None:
    from dkd.git import worktree as W

    monkeypatch.setattr(W, "_add_supports_lock_reason", lambda: False)
    repo = _init_repo(tmp_path)
    calls = _add_and_lock_calls(monkeypatch)

    wt = create_worktree(repo, run_id="rid-fallback")

    assert [c[2] for c in calls] == ["add", "lock"]
    assert "--lock" not in calls[0]
    assert (_locked_reason(repo, wt) or "").startswith("dkd pid=")


# --- round 4, Minor 1: a worktree carries the REAL ledger run id (#312) ---------------------
#
# The branch is named after a placeholder (`make_run_id(task_id, "wt")`), made before the
# executor exists; the ledger knows only the executor's own run id. Passing the placeholder
# to `record_retained` found no row, so `dkify implement recover` never saw an orphan.


def _capture_record_retained(monkeypatch) -> list[tuple]:
    import dkd.agent.executor as executor

    calls: list[tuple] = []
    monkeypatch.setattr(executor, "record_retained",
                        lambda root, rid, *, worktree, branch, task_id=None:
                        calls.append((rid, Path(worktree), branch, task_id)))
    return calls


def _commit_in(wt, name: str) -> None:
    (wt.path / name).write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=wt.path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", name], cwd=wt.path, check=True)


def test_the_real_run_id_and_task_id_round_trip_through_the_admin_dir(tmp_path: Path) -> None:
    from dkd.git.worktree import record_worktree_run_id, worktree_run_id, worktree_task_id

    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="placeholder-1", task_id="T020")
    assert worktree_task_id(wt.path) == "T020"
    assert worktree_run_id(wt.path) is None
    record_worktree_run_id(wt.path, "2026-09-24T10-00-00Z-dk-implement-abc")
    assert worktree_run_id(wt.path) == "2026-09-24T10-00-00Z-dk-implement-abc"
    # Never inside the working tree, so it can't be committed or read as task work.
    assert worktree_has_changes(wt) is False
    # And it survives `preserve_rejected`'s `worktree move`.
    _commit_in(wt, "a.py")
    kept = preserve_rejected(repo, wt, "placeholder-1")
    assert worktree_run_id(kept) == "2026-09-24T10-00-00Z-dk-implement-abc"


def test_prune_records_an_orphan_under_its_real_run_id(tmp_path: Path, monkeypatch) -> None:
    from dkd.git.worktree import record_worktree_run_id

    calls = _capture_record_retained(monkeypatch)
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="placeholder-2", task_id="T020")
    record_worktree_run_id(wt.path, "REAL-RUN-2")
    _commit_in(wt, "a.py")
    _relock(repo, wt, pid=_dead_pid())

    assert prune_orphan_task_worktrees(repo) == [wt.path]

    target = repo / ".dk" / "telemetry" / "runs" / "REAL-RUN-2" / "rejected"
    assert calls == [("REAL-RUN-2", target, wt.branch, "T020")]
    assert (target / "a.py").exists()


def test_prune_records_an_orphan_under_its_task_id_when_no_run_ever_started(
    tmp_path: Path, monkeypatch
) -> None:
    """A crash before the executor made its run: the task id is all there is, and it is
    what `dkify implement recover <task id>` can then find. The preserved directory keeps
    the (unique) placeholder, so two such orphans of one task never collide on disk."""
    calls = _capture_record_retained(monkeypatch)
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="placeholder-3", task_id="T021")
    _commit_in(wt, "b.py")
    _relock(repo, wt, pid=_dead_pid())

    assert prune_orphan_task_worktrees(repo) == [wt.path]

    target = repo / ".dk" / "telemetry" / "runs" / "placeholder-3" / "rejected"
    assert calls == [("T021", target, wt.branch, "T021")]


def test_prune_recovers_the_task_id_from_a_legacy_placeholder_branch(
    tmp_path: Path, monkeypatch
) -> None:
    """A worktree made before `.dk-task-id` existed: its branch is still named after
    `make_run_id(task_id, "wt")`, which spells the task id out."""
    from dkd.telemetry.schema import make_run_id

    calls = _capture_record_retained(monkeypatch)
    repo = _init_repo(tmp_path)
    placeholder = make_run_id("T022", "wt")
    wt = create_worktree(repo, run_id=placeholder)
    _commit_in(wt, "c.py")
    _relock(repo, wt, pid=_dead_pid())

    prune_orphan_task_worktrees(repo)

    assert [(c[0], c[3]) for c in calls] == [("T022", "T022")]


# --- a malformed or unreadable lock is a doubt, and every doubt resolves to alive (#312) ---


def test_an_out_of_range_pid_in_a_lock_counts_as_alive_and_does_not_raise(tmp_path: Path) -> None:
    """`os.kill` raises OverflowError, not OSError, for a pid past the platform's range. A
    hand-edited or corrupt lock must not stop every walk from starting."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-overflow")
    _relock(repo, wt, pid=99999999999999999999)

    assert prune_orphan_task_worktrees(repo) == []
    assert wt.path.is_dir()


def test_an_unreadable_lock_counts_as_alive(tmp_path: Path) -> None:
    """A lock that exists but can't be read is a doubt about its owner, not proof of death."""
    repo = _init_repo(tmp_path)
    wt = create_worktree(repo, run_id="rid-unreadable")
    (wt.path / "wip.py").write_text("w = 1\n", encoding="utf-8")
    common = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()
    locked = next((repo / common / "worktrees").glob("*/locked"))
    locked.chmod(0o000)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("running as a user who can read a mode-000 file")
        assert prune_orphan_task_worktrees(repo) == []
        assert (wt.path / "wip.py").exists()
    finally:
        locked.chmod(0o644)
