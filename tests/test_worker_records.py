"""Swarm lanes' `worker` records decide task state too (#427 re-review round 6).

`latest_task_outcomes` read only `task` rows, and swarm mirrors each lane into the main
ledger as `kind: "worker"`. A lane that ended deferred or blocked was invisible to
`task_view`, so `plan_waves`, `implement run`/`status`/`next`, the conductor and dkd's walk
all dispatched it again. A worker `done` lands only when its work reached the target.
"""
import builtins
import functools
import subprocess

import pytest

from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gitops
from tests.test_implement_engine import (  # noqa: F401
    FakeAgent, _gates_committed, project, runner, app,
)
from tests.test_runnable_views import TASKS3, _write_tasks


def _worker(project, task_id: str, outcome: str, commit_sha: str | None = None) -> str:
    """A swarm lane's record, mirrored the way `run_swarm` mirrors it."""
    now = utc_now()
    run_id = make_run_id("dk-implement", "claude")
    Ledger(project).save(Run(
        run_id=run_id, command="dk-implement", kind="worker", agent="claude",
        feature="001-x", task_id=task_id, outcome=outcome, commit_sha=commit_sha,
        started_at=now, ended_at=now,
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
