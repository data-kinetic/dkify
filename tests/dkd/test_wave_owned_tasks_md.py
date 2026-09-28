"""dkify #391 — a dkd worktree wave whose lane AGENTS tick or edit the feature's tasks.md.

dkd ticks rows itself, on the target, after the wave (`_commit_wave_bookkeeping`); its
lanes never tick. But the agent in a lane can still edit or commit tasks.md, and every lane
of a wave branches from the same tip, so the second lane's rebase conflicted on it — the
#384 shape, fixed for swarm in #389. `merge_back(owned=...)` now drops a lane's changes to
tasks.md before the rebase. Real git in tmp repos; no model call is made.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import dkd.cli as cli_mod
from dkd.agent.scheduler import Wave
from dkd.git.worktree import create_worktree, merge_back, remove_worktree
from tests.dkd._roster import roster
from tests.dkd.test_sigint_bookkeeping import _escalation, _result, _task

pytest.importorskip("dkify.pipeline.implement")

FEATURE = "x"
TASKS = f".dk/specs/{FEATURE}/tasks.md"
CONTEXT = f".dk/specs/{FEATURE}/memory/context.md"
IDS = ("T001", "T002", "T003")


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout


def _init_repo(root: Path) -> Path:
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@e")
    _git(root, "config", "user.name", "T")
    (root / ".gitattributes").write_text(
        ".dk/specs/*/memory/context.md merge=union\n", encoding="utf-8")
    (root / ".gitignore").write_text(
        ".dk/*\n!.dk/specs/\n.dk-worktrees/\n", encoding="utf-8")
    tasks = root / TASKS
    tasks.parent.mkdir(parents=True)
    tasks.write_text("# Tasks\n\n" + "".join(f"- [ ] {t} [P] do {t}\n" for t in IDS),
                     encoding="utf-8")
    context = root / CONTEXT
    context.parent.mkdir(parents=True)
    context.write_text("# Context\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "shared.txt").write_text("base\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _agent_commits(wt: Path, task_id: str, *, shared: str | None = None) -> str:
    """What a lane's agent does: its work, a tick of its own row, a note — one commit."""
    (wt / "src" / f"{task_id}.txt").write_text(f"{task_id}\n", encoding="utf-8")
    tasks = wt / TASKS
    tasks.write_text(tasks.read_text().replace(f"- [ ] {task_id}", f"- [x] {task_id}"),
                     encoding="utf-8")
    with (wt / CONTEXT).open("a", encoding="utf-8") as fh:
        fh.write(f"- note from {task_id}\n")
    if shared is not None:
        (wt / "src" / "shared.txt").write_text(shared, encoding="utf-8")
    _git(wt, "add", "-A", "src", ".dk/specs")
    _git(wt, "commit", "-q", "-m", f"{task_id}: work")
    return _git(wt, "rev-parse", "HEAD").strip()


def _run_wave(repo: Path, monkeypatch, shared: dict[str, str] | None = None):
    shared = shared or {}

    def fake_escalation(**kw):
        tid = kw["task"].task_id
        sha = _agent_commits(kw["repo_root"], tid, shared=shared.get(tid))
        return _escalation(_result(tid, outcome="done", commit_sha=sha))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_escalation)
    wave = Wave(phase_label="Phase 1", tasks=tuple(_task(t) for t in IDS), parallel=True)
    return cli_mod._run_wave_parallel(
        wave, repo_root=repo, config=roster(), feature=FEATURE,
        runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
        allow_self_review=False, no_commit=False, budget=None,
    )


def test_a_three_lane_wave_whose_agents_tick_their_rows_lands_every_lane(
    tmp_path, monkeypatch,
):
    repo = _init_repo(tmp_path)

    results = _run_wave(repo, monkeypatch)

    assert sorted(r.outcome for r in results) == ["done"] * 3
    assert _git(repo, "log", "--merges", "--format=%H") == ""  # linear
    for tid in IDS:
        assert (repo / "src" / f"{tid}.txt").exists()
    tasks = (repo / TASKS).read_text()
    for tid in IDS:
        assert tasks.count(f"- [x] {tid} ") == 1 and f"- [ ] {tid} " not in tasks
    context = (repo / CONTEXT).read_text()
    for tid in IDS:
        assert context.count(f"- note from {tid}") == 1
    # The ticks are the bookkeeping commit's, not any lane's: no landed lane commit
    # changes tasks.md.
    touching = _git(repo, "log", "--format=%s", "--", TASKS).splitlines()
    assert [s for s in touching if s != "init"] == [
        s for s in touching if s.startswith("dkd: x wave bookkeeping")]
    assert _git(repo, "status", "--porcelain", "--", ".dk/specs", "src").strip() == ""


def test_a_real_conflict_still_fails_that_lane_and_its_row_stays_unticked(
    tmp_path, monkeypatch,
):
    repo = _init_repo(tmp_path)

    results = _run_wave(repo, monkeypatch, shared={"T001": "one\n", "T002": "two\n"})

    outcomes = {r.run.task_id: r.outcome for r in results}
    assert outcomes["T003"] == "done"
    assert sorted(outcomes[t] for t in ("T001", "T002")) == ["conflict", "done"]
    loser = next(t for t in ("T001", "T002") if outcomes[t] == "conflict")
    winner = "T002" if loser == "T001" else "T001"
    tasks = (repo / TASKS).read_text()
    assert f"- [ ] {loser} " in tasks
    for tid in (winner, "T003"):
        assert tasks.count(f"- [x] {tid} ") == 1
    assert not (repo / "src" / f"{loser}.txt").exists()
    assert _git(repo, "log", "--merges", "--format=%H") == ""
    assert _git(repo, "status", "--porcelain", "--", ".dk/specs", "src").strip() == ""


# --- merge_back(owned=...) directly --------------------------------------------------------


def _lane(repo: Path, run_id: str):
    return create_worktree(repo, run_id=run_id)


def test_a_lane_deleting_tasks_md_leaves_the_targets_copy(tmp_path):
    repo = _init_repo(tmp_path)
    before = (repo / TASKS).read_text()
    wt = _lane(repo, "rid-del")
    (wt.path / "src" / "work.txt").write_text("work\n", encoding="utf-8")
    _git(wt.path, "rm", "-q", TASKS)
    _git(wt.path, "add", "-A", "src")
    _git(wt.path, "commit", "-q", "-m", "work, and tasks.md gone")

    merge_back(repo, wt, owned=(TASKS,))

    assert (repo / TASKS).read_text() == before
    assert (repo / "src" / "work.txt").exists()
    assert _git(repo, "log", "-1", "--format=%s") == "work, and tasks.md gone\n"
    remove_worktree(repo, wt, force=True)


def test_a_lane_renaming_tasks_md_leaves_the_targets_copy(tmp_path):
    repo = _init_repo(tmp_path)
    before = (repo / TASKS).read_text()
    wt = _lane(repo, "rid-mv")
    _git(wt.path, "mv", TASKS, TASKS + ".bak")
    _git(wt.path, "commit", "-q", "-m", "rename")

    merge_back(repo, wt, owned=(TASKS,))

    assert (repo / TASKS).read_text() == before
    remove_worktree(repo, wt, force=True)


def test_dropping_keeps_every_commit_its_message_and_author(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _lane(repo, "rid-keep")
    _agent_commits(wt.path, "T001")
    (wt.path / "src" / "more.txt").write_text("more\n", encoding="utf-8")
    _git(wt.path, "add", "-A", "src")
    _git(wt.path, "-c", "user.name=Someone", "-c", "user.email=s@e", "commit", "-q",
         "-m", "second\n\nbody line")
    (repo / "src" / "main.txt").write_text("moved\n", encoding="utf-8")  # the parent moves
    _git(repo, "add", "-A", "src")
    _git(repo, "commit", "-q", "-m", "parent moved")

    merge_back(repo, wt, owned=(TASKS,))

    log = _git(repo, "log", "--format=%an|%B%x00", "-3").split("\0")
    assert log[0].strip() == "Someone|second\n\nbody line"
    assert log[1].strip() == "T|T001: work"
    assert log[2].strip() == "T|parent moved"
    assert "- [ ] T001 " in (repo / TASKS).read_text()
    assert _git(repo, "diff", "HEAD~2", "HEAD", "--name-only").split() == [
        CONTEXT, "src/T001.txt", "src/more.txt"]
    remove_worktree(repo, wt, force=True)


def test_a_conflict_elsewhere_restores_the_lanes_own_commits(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _lane(repo, "rid-conflict")
    orig = _agent_commits(wt.path, "T001", shared="lane\n")
    (repo / "src" / "shared.txt").write_text("parent\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "parent edits shared")
    target = _git(repo, "rev-parse", "HEAD").strip()

    with pytest.raises(RuntimeError, match="conflicted"):
        merge_back(repo, wt, owned=(TASKS,))

    assert _git(wt.path, "rev-parse", "HEAD").strip() == orig  # lane exactly as it was
    assert _git(wt.path, "status", "--porcelain").strip() == ""
    assert _git(repo, "rev-parse", "HEAD").strip() == target
    assert _git(repo, "status", "--porcelain", "--", ".dk/specs", "src").strip() == ""
    remove_worktree(repo, wt, force=True)


def test_a_lane_that_never_touched_tasks_md_is_not_rewritten(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _lane(repo, "rid-plain")
    (wt.path / "src" / "a.txt").write_text("a\n", encoding="utf-8")
    _git(wt.path, "add", "-A", "src")
    _git(wt.path, "commit", "-q", "-m", "a")
    sha = _git(wt.path, "rev-parse", "HEAD").strip()

    assert merge_back(repo, wt, owned=(TASKS,)) == sha  # a pure fast-forward
    remove_worktree(repo, wt, force=True)


def test_an_approved_lane_with_nothing_to_commit_is_ticked(tmp_path, monkeypatch):
    """dkify #310 in dkd lanes (#427 review): a lane whose approved `done` had nothing to
    commit (a row already satisfied, an `[intent:verify]` row) was preserved as
    uncommitted work and never ticked. It lands: ticked with the wave, worktree removed."""
    repo = _init_repo(tmp_path)

    def fake_escalation(**kw):
        return _escalation(_result(kw["task"].task_id, outcome="done", commit_sha=None))

    monkeypatch.setattr("dkd.escalation.run_with_escalation", fake_escalation)
    from tests.dkd._roster import roster_raw
    raw = roster_raw()
    raw["policy"]["auto_commit"] = True  # the engine commits; there was just nothing to
    wave = Wave(phase_label="Phase 1", tasks=tuple(_task(t) for t in IDS), parallel=True)
    results = cli_mod._run_wave_parallel(
        wave, repo_root=repo, config=roster(raw), feature=FEATURE,
        runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
        allow_self_review=False, no_commit=False, budget=None,
    )
    assert sorted(r.outcome for r in results) == ["done"] * 3
    tasks = (repo / TASKS).read_text()
    for tid in IDS:
        assert tasks.count(f"- [x] {tid} ") == 1, tasks
    listed = _git(repo, "worktree", "list", "--porcelain").count("worktree ")
    assert listed == 1, "an empty lane's worktree was left behind"
