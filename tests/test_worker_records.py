"""Swarm lanes' `worker` records decide task state too (#427 re-review round 6).

`latest_task_outcomes` read only `task` rows, and swarm mirrors each lane into the main
ledger as `kind: "worker"`. A lane that ended deferred or blocked was invisible to
`task_view`, so `plan_waves`, `implement run`/`status`/`next`, the conductor and dkd's walk
all dispatched it again. A worker `done` lands only when its work reached the target.
"""
import builtins
import functools
from pathlib import Path
import subprocess

import pytest

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gitops
from tests.test_implement_engine import (  # noqa: F401
    FakeAgent, _gates_committed, project, runner, app,
)
from tests.test_runnable_views import TASKS3, _write_tasks


def _worker(project, task_id: str, outcome: str, commit_sha: str | None = None,
            base_sha: str | None = None) -> str:
    """A swarm lane's record, mirrored the way `run_swarm` mirrors it."""
    now = utc_now()
    run_id = make_run_id("dk-implement", "claude")
    Ledger(project).save(Run(
        run_id=run_id, command="dk-implement", kind="worker", agent="claude",
        feature="001-x", task_id=task_id, outcome=outcome, commit_sha=commit_sha,
        started_at=now, ended_at=now,
        result={"base_sha": base_sha} if base_sha else {},
    ), export=False)
    return run_id


def _unmerged_commit(project) -> str:
    """A lane commit that is NOT in HEAD's history."""
    head = gitops.head_sha(project)
    subprocess.run(["git", "checkout", "-q", "-b", "lane"], cwd=project, check=True)
    (project / "src").mkdir(exist_ok=True)
    (project / "src/a.txt").write_text("lane\n")
    subprocess.run(["git", "add", "-A"], cwd=project, check=True)
    subprocess.run(["git", "commit", "-qm", "lane"], cwd=project, check=True)
    sha = gitops.head_sha(project)
    subprocess.run(["git", "checkout", "-q", "main"], cwd=project, check=True)
    assert gitops.head_sha(project) == head
    return sha


def _views(project):
    from dkify.graph import build_graph, save_graph
    from dkify.mcp.tools import tasks as mcp_tasks
    from dkify.pipeline.implement import task_view
    from dkify.pipeline.interactive import next_pending
    from dkify.pipeline.swarm import plan_waves

    save_graph(project, build_graph(project))
    return {
        "view": task_view(project, "001-x"),
        "next": next_pending(project, "001-x", stage_scoped=False),
        "mcp": [r["id"] for r in mcp_tasks(project, "001-x", pending_only=True)["tasks"]],
        "waves": plan_waves(project, feature="001-x", max_workers=4),
    }


@pytest.mark.parametrize("outcome", ["deferred", "blocked"])
def test_a_held_swarm_lane_is_not_dispatched_again_and_its_dependents_wait(project, outcome):
    from dkify.pipeline.implement import implement_feature

    _write_tasks(project, TASKS3)
    _worker(project, "T001", outcome)
    v = _views(project)
    assert v["view"].runnable_ids == ["T003"]
    assert v["view"].landed == {"T001": outcome}
    assert v["view"].waiting == {"T002": [("T001", outcome)]}
    assert v["next"] == "T003" and v["mcp"] == ["T003"] and v["waves"] == [["T003"]]

    status = runner.invoke(app, ["implement", "status", "--feature", "001-x"],
                           env={"COLUMNS": "200"})
    text = " ".join(status.output.split())
    assert "1 pending task(s)" in text and f"T001 {outcome}" in text

    agent = FakeAgent(writes={"src/c.txt": "c\n"})
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", invoke=agent)
    assert [(o.task_id, o.status) for o in outcomes] == [("T003", "done")]


def test_an_unmerged_done_lane_is_neither_landed_nor_run_again(project):
    from dkify.pipeline.implement import AWAITING_MERGE, landed_task_ids, latest_task_outcomes

    _write_tasks(project, TASKS3)
    _worker(project, "T001", "done", commit_sha=_unmerged_commit(project))
    assert latest_task_outcomes(project, "001-x")["T001"] == AWAITING_MERGE
    assert "T001" not in landed_task_ids(project, "001-x")
    v = _views(project)
    assert v["view"].runnable_ids == ["T003"]
    assert v["view"].waiting == {"T002": [("T001", AWAITING_MERGE)]}
    assert v["waves"] == [["T003"]]
    refused = runner.invoke(app, ["implement", "run", "--agent", "claude", "--feature",
                                  "001-x", "--task", "T001", "--headless"])
    assert refused.exit_code == 2 and "has not merged" in refused.output


def test_a_merged_done_lane_is_landed(project):
    from dkify.pipeline.implement import landed_task_ids, latest_task_outcomes

    _write_tasks(project, TASKS3)
    _worker(project, "T001", "done", commit_sha=gitops.head_sha(project))
    assert latest_task_outcomes(project, "001-x")["T001"] == "done"
    assert "T001" in landed_task_ids(project, "001-x")
    v = _views(project)
    assert v["view"].runnable_ids == ["T002", "T003"] and v["view"].waiting == {}


def test_the_latest_row_wins_across_task_and_worker_records(project):
    from dkify.pipeline.implement import latest_task_outcomes, latest_task_run_id
    from tests.test_implement_engine import _task_record

    _write_tasks(project, TASKS3)
    _task_record(project, "T001", "gate_failed")
    worker = _worker(project, "T001", "deferred")
    assert latest_task_outcomes(project, "001-x")["T001"] == "deferred"
    assert latest_task_run_id(project, "001-x", "T001") == worker


def test_the_conductor_reports_a_task_waiting_on_a_deferred_lane(project, monkeypatch):
    from dkify.pipeline import conductor
    from dkify.pipeline.implement import implement_feature

    _write_tasks(project, TASKS3)
    _worker(project, "T001", "deferred")
    monkeypatch.setattr(conductor, "implement_feature", functools.partial(
        implement_feature, invoke=FakeAgent(writes={"src/c.txt": "c\n"})))
    rid, outcome = conductor.run_conductor(project, feature="001-x", agent="claude",
                                           strategy="implement")
    record = Ledger(project).load(rid)
    assert outcome == "done"
    assert record["result"]["remaining_before"] == 1
    assert record["result"]["waiting"] == [
        {"task_id": "T002", "waiting_on": [{"task_id": "T001", "outcome": "deferred"}]}]


@pytest.mark.parametrize("case", ["deferred", "unmerged", "merged"])
def test_dkd_reads_worker_records_the_same_way_standalone(project, monkeypatch, case):
    """dkd's walk plans from `plan_waves` (above); its own standalone reader — no dkify —
    must agree with dkify's on every worker case."""
    dkd_cli = pytest.importorskip("dkd.cli")
    from dkify.pipeline.implement import latest_task_outcomes

    _write_tasks(project, TASKS3)
    sha = {"deferred": None, "unmerged": _unmerged_commit(project) if case == "unmerged" else None,
           "merged": gitops.head_sha(project)}[case]
    _worker(project, "T001", "deferred" if case == "deferred" else "done", commit_sha=sha)
    expected = latest_task_outcomes(project, "001-x")

    real_import = builtins.__import__

    def no_dkify(name, *args, **kwargs):
        if name == "dkify" or name.startswith("dkify."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_dkify)
    assert dkd_cli._latest_task_outcomes(project, "001-x", ticked=set()) == expected


# ---------- #427 round 7: bounded git calls, and awaiting-merge remedies ----------

def _count_git(monkeypatch):
    calls: list[tuple] = []
    real = gitops._git

    def counting(root, *args, **kwargs):
        calls.append(args)
        return real(root, *args, **kwargs)

    monkeypatch.setattr(gitops, "_git", counting)
    return calls


def _many(project, n: int, *, ticked: bool, merged: bool):
    rows = "".join(f"- [{'x' if ticked else ' '}] T{i:03d} Lane {i} — `src/f{i}.txt`\n"
                   for i in range(1, n + 1))
    _write_tasks(project, "## Phase 1 — Core\n\n" + rows)
    sha = gitops.head_sha(project) if merged else _unmerged_commit(project)
    for i in range(1, n + 1):
        _worker(project, f"T{i:03d}", "done", commit_sha=sha)


@pytest.mark.parametrize("ticked, merged", [(True, True), (False, True), (False, False)])
def test_worker_done_rows_cost_a_bounded_number_of_git_calls(project, monkeypatch,
                                                             ticked, merged):
    """300 merged swarm tasks cost 600 `git merge-base` calls (~12 s) per task_view. A
    ticked row now costs no git call at all, and all unticked ones together cost one."""
    from dkify.pipeline.implement import task_view

    n = 30
    _many(project, n, ticked=ticked, merged=merged)
    calls = _count_git(monkeypatch)
    view = task_view(project, "001-x")
    git_calls = [c for c in calls if c and c[0] in ("merge-base", "rev-list")]
    assert len(git_calls) == (0 if ticked else 1), git_calls
    if not ticked:
        expected = "done" if merged else "awaiting_merge"
        assert set(view.landed.values()) == {expected}
        assert view.runnable == []


def test_dkd_standalone_reader_is_bounded_too(project, monkeypatch):
    dkd_cli = pytest.importorskip("dkd.cli")
    import subprocess as sp

    _many(project, 30, ticked=False, merged=True)
    real_run = sp.run
    calls: list = []

    def counting(args, *a, **k):
        if args and args[0] == "git":
            calls.append(args)
        return real_run(args, *a, **k)

    real_import = builtins.__import__

    def no_dkify(name, *args, **kwargs):
        if name == "dkify" or name.startswith("dkify."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(sp, "run", counting)
    monkeypatch.setattr(builtins, "__import__", no_dkify)
    out = dkd_cli._latest_task_outcomes(project, "001-x", ticked=set())
    assert set(out.values()) == {"done"} and len(calls) == 1, calls
    calls.clear()
    out = dkd_cli._latest_task_outcomes(project, "001-x",
                                        ticked={f"T{i:03d}" for i in range(1, 31)})
    assert len(calls) == 0


def test_a_dependency_awaiting_merge_says_merge_or_adopt_not_run(project):
    """Bugbot Low: the remedy for a dependency whose lane waits to merge told the operator
    to run the dependency — exactly the refused command."""
    _write_tasks(project, TASKS3)
    _worker(project, "T001", "done", commit_sha=_unmerged_commit(project))
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--feature",
                                 "001-x", "--task", "T002", "--headless"],
                           env={"COLUMNS": "300"})
    assert result.exit_code == 2
    text = " ".join(result.output.split())
    assert "T002 needs T001 (awaiting_merge)" in text
    assert "--adopt-commit T001" in text
    assert "--task T001" not in text  # never "run the dependency"


def test_dkd_run_refuses_a_lane_awaiting_merge_and_names_the_remedy(project, monkeypatch,
                                                                    capsys):
    """Bugbot Medium: `dkd run T001` for a lane that is done but not merged started a fresh
    attempt from HEAD. It refuses (exit 2), like `implement run --task`; and a task whose
    dependency awaits merge is told to merge or adopt it, not to run it."""
    dkd_cli = pytest.importorskip("dkd.cli")
    import typer
    from dkd.config import DistributorConfig

    _write_tasks(project, TASKS3)
    _worker(project, "T001", "done", commit_sha=_unmerged_commit(project))
    config_path = next(Path(dkd_cli.__file__).resolve().parents[2].glob("tests/fixtures/registry.yaml"))
    config = DistributorConfig.load(config_path)
    tasks_path = project / ".dk/specs/001-x/tasks.md"
    monkeypatch.setattr(dkd_cli, "_repo_root", lambda: project)
    monkeypatch.setattr(dkd_cli, "_load_config_and_env", lambda root: config)
    monkeypatch.setattr(dkd_cli, "_find_tasks_file", lambda root, feature: (tasks_path, "001-x"))
    monkeypatch.setattr(dkd_cli, "resolve_for_project",
                        lambda *a, **k: pytest.fail("a lane awaiting merge was routed"))
    for task_id, needle in (("T001", "has not merged"), ("T002", "--adopt-commit T001")):
        with pytest.raises(typer.Exit) as exc:
            dkd_cli.cmd_run(task_id=task_id, feature="001-x", parallel=1, model_override=None,
                            no_commit=False, allow_dirty=True, allow_self_review=False,
                            dry_run=True, plan_first=False)
        assert exc.value.exit_code == 2
        out = " ".join(capsys.readouterr().out.split())
        assert needle in out, out
        if task_id == "T002":
            assert "dkd run T001" not in out


# ---------- #427 round 8: exact ancestry, no date filters ----------

def _git(project, *args, env=None):
    import os
    return subprocess.run(["git", *args], cwd=project, check=True, capture_output=True,
                          text=True, env={**os.environ, **(env or {})}).stdout.strip()


def _merged_lanes(project, n: int, *, lane_date: str | None = None, first: int = 1):
    """`n` real lane commits, each on its own branch from one base and merged into main,
    as swarm does. Returns `(base, [lane shas])`."""
    base = gitops.head_sha(project)
    shas = []
    for i in range(first, first + n):
        _git(project, "checkout", "-q", "-b", f"lane{i}", base)
        (project / "src").mkdir(exist_ok=True)
        (project / f"src/f{i}.txt").write_text(f"{i}\n")
        _git(project, "add", "-A")
        env = {"GIT_COMMITTER_DATE": lane_date, "GIT_AUTHOR_DATE": lane_date} if lane_date else None
        _git(project, "commit", "-qm", f"lane {i}", env=env)
        shas.append(gitops.head_sha(project))
        _git(project, "checkout", "-q", "main")
        _git(project, "merge", "-q", "--no-ff", "-m", f"merge lane {i}", f"lane{i}")
    return base, shas


def _old_commit_on_top(project, days: int = 5):
    import datetime as dt
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat()
    (project / "skewed.txt").write_text("clock was wrong\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "skewed", env={"GIT_COMMITTER_DATE": old})


def _rows(project, shas, base):
    rows = "".join(f"- [ ] T{i:03d} Lane {i} — `src/f{i}.txt`\n" for i in range(1, len(shas) + 1))
    _write_tasks(project, "## Phase 1 — Core\n\n" + rows)
    for i, sha in enumerate(shas, 1):
        _worker(project, f"T{i:03d}", "done", commit_sha=sha, base_sha=base)


@pytest.mark.parametrize("record_base", [True, False])
def test_a_skewed_old_commit_on_top_does_not_hide_merged_lanes(project, record_base):
    """Reviewer repro: 5 merged, unticked worker `done` rows plus ONE commit whose committer
    date is 5 days old on top of HEAD. `rev-list --since` stopped at it, so all five read
    `awaiting_merge`, `--task` exited 2, and `recover --adopt-commit` refused them as
    already landed. Exact now, with or without the lane's recorded base."""
    from dkify.implement_cli import _already_merged
    from dkify.pipeline.implement import latest_task_outcomes

    base, shas = _merged_lanes(project, 5)
    _rows(project, shas, base if record_base else None)
    _old_commit_on_top(project)  # the newest commit on HEAD is dated 5 days ago
    out = latest_task_outcomes(project, "001-x")
    assert set(out.values()) == {"done"}, out
    # Consistency guard: what task_view says agrees with what `recover` checks.
    ledger = Ledger(project)
    for row in ledger.index():
        if row.get("kind") == "worker":
            record = ledger.load(row["run_id"])
            assert _already_merged(project, record) == (out[row["task_id"]] == "done")
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--feature",
                                 "001-x", "--task", "T001", "--headless"])
    assert "has not merged" not in result.output


def test_a_lane_commit_dated_before_its_run_start_is_found(project):
    """A lane commit dated 3 days before its run started (a rebased or skewed clock) was
    outside the `--since` window and read as unmerged."""
    from dkify.pipeline.implement import latest_task_outcomes
    import datetime as dt

    early = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).isoformat()
    base, shas = _merged_lanes(project, 5, lane_date=early)
    _rows(project, shas, base)
    assert set(latest_task_outcomes(project, "001-x").values()) == {"done"}


@pytest.mark.parametrize("record_base", [True, False])
def test_exact_ancestry_still_costs_one_git_call(project, monkeypatch, record_base):
    from dkify.pipeline.implement import task_view

    base, shas = _merged_lanes(project, 6)
    unmerged = _unmerged_commit(project)
    _rows(project, [*shas, unmerged], base if record_base else None)
    calls = _count_git(monkeypatch)
    view = task_view(project, "001-x")
    git_calls = [c for c in calls if c and c[0] in ("merge-base", "rev-list")]
    # With bases: `merge-base --octopus` + one `rev-list` (round 9); without: one `rev-list`.
    assert len(git_calls) == (2 if record_base else 1), git_calls
    assert view.landed == {**{f"T{i:03d}": "done" for i in range(1, 7)}, "T007": "awaiting_merge"}


def test_dkd_standalone_agrees_on_the_skewed_repro(project, monkeypatch):
    dkd_cli = pytest.importorskip("dkd.cli")
    from dkify.pipeline.implement import latest_task_outcomes

    base, shas = _merged_lanes(project, 5)
    _rows(project, shas, base)
    _old_commit_on_top(project)
    expected = latest_task_outcomes(project, "001-x")
    real_import = builtins.__import__

    def no_dkify(name, *args, **kwargs):
        if name == "dkify" or name.startswith("dkify."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_dkify)
    assert dkd_cli._latest_task_outcomes(project, "001-x", ticked=set()) == expected
    assert set(expected.values()) == {"done"}


def test_the_engine_records_the_base_a_lane_started_from(project):
    from dkify.pipeline.implement import implement_feature

    _gates_committed(project, "true")
    base = gitops.head_sha(project)
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                     invoke=FakeAgent(writes={"src/a.txt": "a\n"}))
    record = Ledger(project).load(outcomes[0].run_id)
    assert record["result"]["base_sha"] == base


def test_mixed_naive_and_aware_start_times_never_crash(project):
    """Bugbot: `min()` over parsed `started_at` stamps raised TypeError on mixed naive and
    aware values, taking down status, run, next and the conductor. No dates are parsed."""
    import datetime as dt
    from dkify.pipeline.implement import latest_task_outcomes

    base, shas = _merged_lanes(project, 5)
    rows = "".join(f"- [ ] T{i:03d} Lane {i} — `src/f{i}.txt`\n" for i in range(1, 6))
    _write_tasks(project, "## Phase 1 — Core\n\n" + rows)
    for i, sha in enumerate(shas, 1):
        started = dt.datetime.now() if i % 2 else utc_now()  # naive, aware, naive, …
        Ledger(project).save(Run(
            run_id=make_run_id("dk-implement", "claude"), command="dk-implement",
            kind="worker", agent="claude", feature="001-x", task_id=f"T{i:03d}",
            outcome="done", commit_sha=sha, started_at=started, ended_at=utc_now(),
        ), export=False)
    assert set(latest_task_outcomes(project, "001-x").values()) == {"done"}


def test_a_failed_batch_check_falls_back_to_exact_per_row_checks(project, monkeypatch):
    """Bugbot: a failed `rev-list` read as "nothing merged", while `recover` (exact) said
    landed — a deadlock. It falls back to per-row `merge-base --is-ancestor`."""
    from dkify.pipeline.implement import latest_task_outcomes, merged_commits

    base, shas = _merged_lanes(project, 5)
    _rows(project, shas, base)
    real = gitops._git

    def broken_rev_list(root, *args, **kwargs):
        if args and args[0] == "rev-list":
            return subprocess.CompletedProcess(["git", *args], 128, "", "fatal: bad object")
        return real(root, *args, **kwargs)

    monkeypatch.setattr(gitops, "_git", broken_rev_list)
    assert set(latest_task_outcomes(project, "001-x").values()) == {"done"}
    assert merged_commits(project, {sha: base for sha in shas}) == set(shas)


def test_when_git_cannot_answer_at_all_the_error_names_it(project, monkeypatch):
    from dkify.pipeline.implement import merged_commits

    base, shas = _merged_lanes(project, 5)

    def broken(root, *args, **kwargs):
        return subprocess.CompletedProcess(["git", *args], 128, "", "fatal: not a git repository")

    monkeypatch.setattr(gitops, "_git", broken)
    with pytest.raises(gitops.GitError, match="not a git repository"):
        merged_commits(project, {sha: base for sha in shas})


PHASE_HELD = """## Phase 1 — Core

- [ ] ⏸ T001 (deferred — hardware) Held — `src/a.txt`
- [ ] T002 Same phase — `src/b.txt`

## Phase 2 — Later

- [ ] T003 Later phase — `src/c.txt`
- [ ] T004 Later phase too — `src/d.txt`
"""


def test_phase_held_rows_are_reported_as_waiting(project, monkeypatch):
    """Bugbot: rows withheld behind a held ⏸ row by PHASE order vanished from `waiting`, so
    status, next, the run and the conductor said nothing and the feature looked done."""
    from dkify.pipeline import conductor
    from dkify.pipeline.implement import implement_feature, task_view

    _write_tasks(project, PHASE_HELD)
    view = task_view(project, "001-x")
    assert view.runnable_ids == ["T002"]
    assert view.waiting == {"T003": [("T001", "held ⏸ deferred, earlier phase")],
                            "T004": [("T001", "held ⏸ deferred, earlier phase")]}

    status = runner.invoke(app, ["implement", "status", "--feature", "001-x"],
                           env={"COLUMNS": "200"})
    text = " ".join(status.output.split())
    assert "T003 needs T001 (held ⏸ deferred, earlier phase)" in text

    monkeypatch.setattr(conductor, "implement_feature", functools.partial(
        implement_feature, invoke=FakeAgent(writes={"src/b.txt": "b\n"})))
    rid, _outcome = conductor.run_conductor(project, feature="001-x", agent="claude",
                                            strategy="implement")
    waiting = Ledger(project).load(rid)["result"]["waiting"]
    assert [w["task_id"] for w in waiting] == ["T003", "T004"]
    assert waiting[0]["waiting_on"] == [{"task_id": "T001",
                                         "outcome": "held ⏸ deferred, earlier phase"}]


# ---------- #427 round 9: a later wave's base contains the earlier waves' lanes ----------

def _waves(project, sizes: list[int]) -> dict[str, tuple[str, str]]:
    """Consecutive swarm waves, each branching from HEAD after the last merged; every
    lane merged, no row ticked (the crash `_reconcile_landed` exists for)."""
    lanes: dict[str, tuple[str, str]] = {}
    first = 1
    for size in sizes:
        base, shas = _merged_lanes(project, size, first=first)
        for offset, sha in enumerate(shas):
            lanes[f"T{first + offset:03d}"] = (sha, base)
        first += size
    rows = "".join(f"- [ ] {tid} Lane — `src/f{int(tid[1:])}.txt`\n" for tid in lanes)
    _write_tasks(project, "## Phase 1 — Core\n\n" + rows)
    for tid, (sha, base) in lanes.items():
        _worker(project, tid, "done", commit_sha=sha, base_sha=base)
    return lanes


@pytest.mark.parametrize("sizes", [[4, 2], [3, 2, 2]], ids=["two-waves", "three-waves"])
def test_earlier_waves_are_not_hidden_by_a_later_waves_base(project, monkeypatch, sizes):
    """Reviewer repro: wave 1 (T001–T004, base B1) merged but unticked, wave 2 (T005–T006)
    based on B2 = HEAD after wave 1. `rev-list HEAD --not B1 B2` excluded wave 1's lanes,
    which B2 contains: they read `awaiting_merge`, `--task` exited 2, and recover said
    "already landed". Only the bases' common ancestor is excluded now. dkd standalone
    agrees, and so does `recover`'s exact check."""
    from dkify.implement_cli import _already_merged
    from dkify.pipeline.implement import latest_task_outcomes

    lanes = _waves(project, sizes)
    out = latest_task_outcomes(project, "001-x")
    assert out == {tid: "done" for tid in lanes}, out
    ledger = Ledger(project)
    for row in ledger.index():
        if row.get("kind") == "worker":
            assert _already_merged(project, ledger.load(row["run_id"]))


@pytest.mark.parametrize("sizes", [[4, 2], [3, 2, 2]], ids=["two-waves", "three-waves"])
def test_dkd_standalone_does_not_hide_earlier_waves_either(project, monkeypatch, sizes):
    dkd_cli = pytest.importorskip("dkd.cli")
    lanes = _waves(project, sizes)
    out = {tid: "done" for tid in lanes}
    real_import = builtins.__import__

    def no_dkify(name, *args, **kwargs):
        if name == "dkify" or name.startswith("dkify."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_dkify)
    assert dkd_cli._latest_task_outcomes(project, "001-x", ticked=set()) == out
