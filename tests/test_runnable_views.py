"""One reading of "runnable" (#427 review, item 1).

T001 is deferred, T002 needs T001, T003 is independent. A plain resume used to record T002
as `dependency_unmet` and STOP, so T003 never ran and the conductor ended `stuck_loop`; and
status, next, MCP `pending_only` and the wave planner each answered differently. They all
read `implement.task_view` now.
"""
import functools
import subprocess

from dkify.ledger import Ledger
from tests.test_implement_engine import (  # noqa: F401
    FakeAgent, _gates_committed, _task_record, project, runner, app,
)

TASKS3 = """## Phase 1 — Setup

- [ ] T001 First thing — `src/a.txt`
- [ ] T002 [needs:T001] Second thing — `src/b.txt`
- [ ] T003 Independent — `src/c.txt`
"""


def _write_tasks(project, text=TASKS3):
    (project / ".dk/specs/001-x/tasks.md").write_text(text)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "tasks"], cwd=project, capture_output=True)
    _gates_committed(project, "true")


def test_every_view_agrees_on_what_is_runnable(project):
    from dkify.graph import build_graph, save_graph
    from dkify.mcp.tools import tasks as mcp_tasks
    from dkify.pipeline.implement import task_view
    from dkify.pipeline.interactive import next_pending
    from dkify.pipeline.swarm import plan_waves

    _write_tasks(project)
    _task_record(project, "T001", "deferred")
    save_graph(project, build_graph(project))

    view = task_view(project, "001-x")
    assert view.runnable_ids == ["T003"]
    assert view.waiting == {"T002": [("T001", "deferred")]}
    assert view.landed == {"T001": "deferred"}
    assert next_pending(project, "001-x", stage_scoped=False) == "T003"
    assert [r["id"] for r in mcp_tasks(project, "001-x", pending_only=True)["tasks"]] == ["T003"]
    # Swarm and dkd's walk plan from this: a deferred task is never re-run.
    assert plan_waves(project, feature="001-x", max_workers=4) == [["T003"]]

    status = runner.invoke(app, ["implement", "status", "--feature", "001-x"],
                           env={"COLUMNS": "200"})
    text = " ".join(status.output.split())
    assert "1 pending task(s)" in text and "T002 needs T001 (deferred)" in text


def test_a_plain_resume_skips_the_waiting_task_and_runs_the_independent_one(project):
    """T002 waits on the deferred T001: not attempted, no ledger row, not a failure. T003,
    independent, runs."""
    from dkify.pipeline.implement import implement_feature

    _write_tasks(project)
    _task_record(project, "T001", "deferred")
    agent = FakeAgent(writes={"src/c.txt": "c\n"})
    waiting: dict = {}
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", invoke=agent,
                                       waiting=waiting)
    assert [(o.task_id, o.status) for o in outcomes] == [("T003", "done")]
    assert waiting == {"T002": [("T001", "deferred")]}
    assert len(agent.calls) == 1 and " T003" in agent.calls[0]


def _unmet_rows(project):
    return [r for r in Ledger(project).index() if r.get("outcome") == "dependency_unmet"]


def test_two_plain_resumes_write_no_dependency_unmet_rows_and_exit_zero(project, monkeypatch):
    """#427 re-review. Every plain resume wrote a new `dependency_unmet` row for T002,
    exited 1 with "1 task(s) did not land" and suggested --keep-going, while `status` and
    the conductor said nothing was pending."""
    from dkify.pipeline.implement import implement_feature

    _write_tasks(project)
    _task_record(project, "T001", "deferred")
    monkeypatch.setattr("dkify.implement_cli.implement_feature", functools.partial(
        implement_feature, invoke=FakeAgent(writes={"src/c.txt": "c\n"})))
    for _ in range(2):
        result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--feature",
                                     "001-x", "--headless"], env={"COLUMNS": "200"})
        assert result.exit_code == 0, result.output
        assert "waiting: T002 needs T001 (deferred)" in result.output
        assert "did not land" not in result.output and "--keep-going" not in result.output
    assert _unmet_rows(project) == []


def test_the_conductor_runs_the_independent_task_and_finishes(project, monkeypatch):
    from dkify.pipeline import conductor
    from dkify.pipeline.implement import implement_feature

    _write_tasks(project)
    _task_record(project, "T001", "deferred")
    monkeypatch.setattr(conductor, "implement_feature", functools.partial(
        implement_feature, invoke=FakeAgent(writes={"src/c.txt": "c\n"})))
    rid, outcome = conductor.run_conductor(project, feature="001-x", agent="claude",
                                           strategy="implement")
    record = Ledger(project).load(rid)
    assert outcome == "done", record.get("error")
    assert record["result"]["remaining_before"] == 1
    assert record["result"]["remaining_after"] == 0
    waiting = [{"task_id": "T002", "waiting_on": [{"task_id": "T001", "outcome": "deferred"}]}]
    assert record["result"]["waiting"] == waiting
    # A second conductor run has nothing runnable; its record still names what waits.
    rid2, outcome2 = conductor.run_conductor(project, feature="001-x", agent="claude",
                                             strategy="implement")
    assert outcome2 == "done"
    assert Ledger(project).load(rid2)["result"]["waiting"] == waiting
    assert _unmet_rows(project) == []


def test_next_respects_the_stage_strictly(project):
    """Bugbot: with the current stage's only row waiting, `next` opened a later stage's
    row. The stage range is strict; `next` says nothing in this stage is runnable."""
    from dkify.pipeline.interactive import next_pending

    _write_tasks(project)
    _task_record(project, "T001", "deferred")
    (project / ".dk/specs/001-x/stage-status.md").write_text(
        "# F — Stage Status\n\n**Pipeline state**: in-progress\n"
        "**Current stage pointer**: Stage 1\n\n"
        "## Stage 1 — Core ⏳\n**Task range**: T001-T002\n\n"
        "## Stage 2 — Later\n**Task range**: T003-T003\n")
    from dkify.pipeline.stage import read_stage_status
    status = read_stage_status(project / ".dk/specs/001-x")
    assert set(status.tasks_for(status.current_stage)) == {"T001", "T002"}
    assert next_pending(project, "001-x", stage_scoped=True) is None
    assert next_pending(project, "001-x", stage_scoped=False) == "T003"
    result = runner.invoke(app, ["implement", "next", "--agent", "claude", "--feature", "001-x"],
                           env={"COLUMNS": "200"})
    text = " ".join(result.output.split())
    assert "No runnable task in the current stage" in text and "T003" in text


def test_a_named_task_that_is_still_waiting_does_not_make_the_batch_done(project):
    """#427 re-review round 3. `implement_feature(only=["T002"])` with T001 deferred ran
    nothing and recorded the batch `done`. The CLI refuses this case (exit 2); the engine
    records the batch `blocked`, naming what T002 waits on. An unnamed waiter is not."""
    from dkify.pipeline.implement import implement_feature

    _write_tasks(project)
    _task_record(project, "T001", "deferred")
    agent = FakeAgent()
    parent, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                         only=["T002"], invoke=agent)
    record = Ledger(project).load(parent)
    assert outcomes == [] and agent.calls == []
    assert record["outcome"] == "blocked"
    assert "T002 needs T001 (deferred)" in record["error"]

    parent, _ = implement_feature(project, agent="claude", feature="001-x",
                                  invoke=FakeAgent(writes={"src/c.txt": "c\n"}))
    assert Ledger(project).load(parent)["outcome"] == "done"
