"""A task attempt is on record before anything is spawned (DKOSPLAT-102).

2026-10-06, feature 017, run `2026-10-06T04-31-01Z-dk-implement-c857d0ac28ad`, task T025: an
interrupt arrived before the engine had recorded the attempt. The batch row read
`interrupted` with no task child, so `dkify implement recover <run> --discard T025` was a
no-op and `doctor --fix` listed nothing; the worktree and its `dkify/task/…` branch were
removed by hand. The attempt's record used to reach the main ledger only when the task
returned. It is registered now before `git worktree add` (a file in the batch's run
directory), and each test stops the run at one of the points that used to leave nothing
behind: an interrupt, or a SIGKILL that runs no handler at all.
"""

from __future__ import annotations

import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger
from dkify.pipeline import gitops
from dkify.pipeline.implement import (
    implement_feature,
    record_unrecorded,
    register_attempt,
)
from tests.test_implement_engine import FakeAgent, _gates, project  # noqa: F401 — the fixture

runner = CliRunner()


class Interrupts(FakeAgent):
    def __call__(self, *args, **kwargs):
        super().__call__(*args, **kwargs)
        raise KeyboardInterrupt


def _batch(project: Path) -> dict:
    (row,) = [r for r in Ledger(project).index()
              if r.get("command") in ("dk-implement", "dk-swarm") and not r.get("task_id")]
    return Ledger(project).load(row["run_id"])


def _children(project: Path, parent: str) -> list[dict]:
    ledger = Ledger(project)
    return [ledger.load(row["run_id"]) for row in ledger.children(parent)]


def _registrations(project: Path) -> list[Path]:
    return sorted((project / ".dk" / "runs").glob("*/attempts/*.json"))


def _branches(project: Path) -> list[str]:
    out = subprocess.run(["git", "branch", "--list", "dkify/*", "--format=%(refname:short)"],
                         cwd=project, capture_output=True, text=True, check=True).stdout
    return out.split()


def _assert_discardable(project: Path, prefix: str) -> None:
    """The interrupted task has one child naming its worktree and branch, and
    `recover --discard` removes both."""
    batch = _batch(project)
    (child,) = _children(project, batch["run_id"])
    assert (child["task_id"], child["outcome"]) == ("T001", "interrupted")
    assert "before the" in child["error"] and "retained for `dkify implement recover`" in child["error"]
    assert _registrations(project) == []  # it became the ledger child
    worktree, branch = Path(child["worktree"]), child["result"]["recovery"]["branch"]
    assert worktree.is_dir() and branch == f"{prefix}{batch['run_id']}-T001"
    assert _branches(project) == [branch]
    result = runner.invoke(app, ["implement", "recover", batch["run_id"], "--discard", "T001"])
    assert result.exit_code == 0, result.output
    assert "discarded" in result.output
    assert not worktree.exists() and _branches(project) == []


def test_an_interrupt_right_after_the_worktree_is_created_leaves_a_child_recover_can_discard(
        project, monkeypatch):
    """The reported window: the worktree and branch exist, nothing has been spawned yet."""
    _gates(project, "true")
    real = gitops.worktree_add

    def add_then_interrupt(*args, **kwargs):
        real(*args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(gitops, "worktree_add", add_then_interrupt)
    with pytest.raises(KeyboardInterrupt):
        implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                          invoke=FakeAgent(writes={"src/a.txt": "x\n"}))
    assert _batch(project)["outcome"] == "interrupted"
    _assert_discardable(project, "dkify/task/")


def test_an_interrupt_during_the_agent_leaves_a_child_recover_can_discard(project):
    _gates(project, "true")
    with pytest.raises(KeyboardInterrupt):
        implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                          invoke=Interrupts(writes={"src/a.txt": "half\n"}))
    _assert_discardable(project, "dkify/task/")


def test_an_interrupted_swarm_lane_leaves_a_child_recover_can_discard(project):
    from dkify.pipeline.swarm import run_swarm

    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "wip"], cwd=project, capture_output=True)
    _gates(project, "true")
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "gates"], cwd=project, check=True, capture_output=True)
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    with pytest.raises(KeyboardInterrupt):
        run_swarm(project, agent="claude", feature="001-x",
                  invoke=Interrupts(writes={"src/a.txt": "half\n"}))
    _assert_discardable(project, "dkify/wt/")


def test_a_task_that_records_itself_leaves_one_child_and_no_registration(project):
    _gates(project, "true")
    _rid, (outcome,) = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                         invoke=FakeAgent(writes={"src/a.txt": "x\n"}))
    assert outcome.status == "done"
    (child,) = _children(project, _batch(project)["run_id"])
    assert (child["run_id"], child["outcome"]) == (outcome.run_id, "done")
    assert _registrations(project) == []


def test_a_worktree_that_cannot_be_created_registers_nothing_to_recover(project, monkeypatch):
    _gates(project, "true")

    def refuse(*args, **kwargs):
        raise gitops.GitError("fatal: could not create work tree dir")

    monkeypatch.setattr(gitops, "worktree_add", refuse)
    _rid, (outcome,) = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                         invoke=FakeAgent())
    assert outcome.status == "failed"
    assert _children(project, _batch(project)["run_id"]) == [] and _registrations(project) == []


#: `dkify implement run` in its own process, stopped in the agent: the agent says it has
#: started and then never returns.
BATCH = textwrap.dedent(r"""
    import sys, time
    from pathlib import Path
    from dkify.pipeline.implement import implement_feature

    def agent(*args, **kwargs):
        Path(sys.argv[2]).write_text("started")
        time.sleep(120)

    implement_feature(Path(sys.argv[1]), agent="claude", feature="001-x", only=["T001"], invoke=agent)
""")


def test_a_killed_run_still_has_a_child_recover_can_discard(project, tmp_path_factory):
    """SIGKILL runs no handler. The registration is on disk, and `recover` reads it."""
    _gates(project, "true")
    started = tmp_path_factory.mktemp("killed") / "started"
    run = subprocess.Popen([sys.executable, "-c", BATCH, str(project), str(started)], cwd=project)
    try:
        deadline = time.monotonic() + 60
        while not started.exists():
            assert time.monotonic() < deadline and run.poll() is None, "the batch never reached its agent"
            time.sleep(0.02)
    finally:
        run.send_signal(signal.SIGKILL)
        run.wait(timeout=10)
    batch = _batch(project)
    assert _children(project, batch["run_id"]) == []  # what was reported: no task child
    (registration,) = _registrations(project)
    result = runner.invoke(app, ["implement", "recover", batch["run_id"], "--discard", "T001"])
    assert result.exit_code == 0, result.output
    assert "discarded" in result.output
    assert not (registration.parent.parent / "worktrees" / "T001").exists()
    assert _branches(project) == [] and _registrations(project) == []


def test_looking_at_a_live_run_does_not_close_its_tasks(project):
    """`recover` on a run that is still going must leave its registrations alone."""
    registration = register_attempt(project, parent_run_id="run-1", agent="claude", feature="001-x",
                                    task_id="T001", worktree=project / "wt", branch="dkify/task/run-1-T001")
    assert record_unrecorded(project, "run-1", reason="x", only_dead=True) == []  # this process is alive
    assert registration.exists()
    assert record_unrecorded(project, "run-1", reason="x") == ["T001"]
    assert not registration.exists()
