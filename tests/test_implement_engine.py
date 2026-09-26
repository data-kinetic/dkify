"""The gated implement engine, the swarm, and the stage parser nothing used to call.

`/dk-implement`'s entire verification was "after implementing a logical group of tasks,
run available validation: linting (if configured), type checking (if configured), tests
(if configured)" — with no consequence attached either way. A task that broke the build
was left in the tree with `[x]` beside it in tasks.md.

Meanwhile the distributor had exactly the right cycle — pre-sha, gates, commit on green,
rollback on red — and it was off by default and reachable only from another command.
"""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gitops
from dkify.pipeline.gates import GateSpec, load_gates, passed, run_all
from dkify.pipeline.implement import implement_feature, mark_done, mark_pending, pending_tasks
from dkify.pipeline.stage import read_stage_status
from dkify.pipeline.swarm import plan_waves

runner = CliRunner()

TASKS = """## Phase 1 — Setup

- [ ] T001 First thing — `src/a.txt`
- [ ] T002 [needs:T001] Second thing — `src/b.txt`
- [x] T003 Already done — `src/c.txt`
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(
        app, ["init", "impl", "--ai", "claude", "--no-git", "--profile", "dev"]
    ).exit_code == 0
    d = tmp_path / ".dk" / "specs" / "001-x"
    d.mkdir(parents=True, exist_ok=True)
    (d / "tasks.md").write_text(TASKS)
    (d / "spec.md").write_text("# Feature\n## Clarifications\nAccepted: deliver the listed outputs.\n")
    (d / "plan.md").write_text("# Plan\nImplement first, then second.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(tmp_path, "001-x", adopted=True)
    # This file pins the SINGLE-attempt engine: one failure, one record, one rollback.
    # `init` turns escalation on for a new project; escalation has its own suite
    # (tests/test_engine_escalation.py), and `off` must be exactly this behaviour.
    assert runner.invoke(app, ["config", "set", "execution.escalate", "off"]).exit_code == 0
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, capture_output=True)
    return tmp_path


def _gates(project, *specs: str) -> None:
    import yaml
    body = {"gates": [{"name": f"g{i}", "command": c, "must_exit": 0, "timeout_s": 30}
                       for i, c in enumerate(specs)]}
    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump(body))


def _gates_committed(project, *specs: str) -> None:
    """`_gates` then a commit, so pre_sha already contains the gate config.

    The deferred/blocker path never rolls back, so an UNCOMMITTED gates.yaml edit would
    be swept into the deferred commit as if the task wrote it. Real projects keep
    .dk/gates.yaml as committed config; model that.
    """
    _gates(project, *specs)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "gates"], cwd=project, capture_output=True)


@dataclass
class _Completed:
    run: Run


class FakeAgent:
    """Writes files, then reports. Stands in for a real headless agent."""

    def __init__(self, writes: dict[str, str] | None = None, outcome: str = "done",
                 blockers: list[str] | None = None):
        self.writes = writes or {}
        self.outcome = outcome
        self.blockers = blockers or []
        self.calls: list[str] = []

    def __call__(self, agent, command, *, project_root, arguments="", model=None,
                 budget_usd=None, parent_run_id=None, **kwargs):
        self.calls.append(arguments)
        for rel, content in self.writes.items():
            path = Path(project_root) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        run = Run(
            run_id=make_run_id(command, agent), command=command, kind="task",
            parent_run_id=parent_run_id, agent=agent,
            started_at=utc_now(), ended_at=utc_now(), outcome=self.outcome,
            error=None if self.outcome in ("done", "blocked", "deferred") else "scripted failure",
            blockers=self.blockers,
        )
        Ledger(project_root).save(run)
        return _Completed(run=run)


# ---------- gates ----------

def test_gates_load_from_the_project(project):
    _gates(project, "true")
    specs = load_gates(project)
    assert [g.name for g in specs] == ["g0"]


def test_no_gates_is_a_reported_state_not_a_default(project):
    """Inventing `pytest -x -q` for a Go project produces a gate that fails for the wrong
    reason on every task."""
    (project / ".dk" / "gates.yaml").unlink()
    assert load_gates(project) == []


def test_gates_stop_at_the_first_failure(project):
    """Once ruff has failed there is nothing to learn from running pytest on the same
    tree, and turnaround decides whether per-task gating is usable at all."""
    specs = [GateSpec("a", "false"), GateSpec("b", "true")]
    results = run_all(specs, project)
    assert [r.name for r in results] == ["a"]
    assert not passed(specs, results)


def test_a_gate_timeout_is_a_failure_not_a_hang(project):
    specs = [GateSpec("slow", "sleep 5", timeout_s=1)]
    results = run_all(specs, project)
    assert results[0].exit_code == -1
    assert "TIMEOUT" in results[0].stderr_tail


def test_a_timed_out_gate_says_so_in_the_task_record(project):
    """#364: a timeout read `g0: exit -1` and looked like a gate that could not run. The
    note and the ledger's error now name the limit and how long the gate actually ran."""
    import yaml

    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump({"gates": [
        {"name": "pytest", "command": "sleep 5", "must_exit": 0, "timeout_s": 1}]}))
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(writes={"src/a.txt": "slow\n"}),
    )
    (outcome,) = outcomes
    assert outcome.status == "gate_failed"
    assert outcome.detail.startswith("pytest timed out after 1s (ran "), outcome.detail
    assert "exit -1" not in outcome.detail
    record = Ledger(project).load(outcome.run_id)
    assert record["error"].startswith("pytest timed out after 1s (ran ")
    assert record["gates"][0]["elapsed_ms"] >= 1000


# ---------- the per-task cycle ----------

def test_a_green_task_is_committed(project):
    _gates(project, "true")
    agent = FakeAgent(writes={"src/a.txt": "hello\n"})
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["done"]
    assert outcomes[0].commit_sha
    assert (project / "src" / "a.txt").read_text() == "hello\n"


def test_a_red_task_is_rolled_back_not_ticked(project):
    """THE DEFECT. Work that fails its gates used to stay in the tree with `[x]` beside
    it, because the verification step had no consequence attached."""
    _gates(project, "false")
    agent = FakeAgent(writes={"src/a.txt": "broken\n"})
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["gate_failed"]
    assert not (project / "src" / "a.txt").exists(), "failing work was left in the tree"
    assert "- [ ] T001" in (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()


def test_the_rollback_returns_to_the_state_before_this_task(project):
    """The pre-sha is taken BEFORE the agent runs, so a rollback lands on a tree that was
    green rather than on whatever the previous task happened to leave."""
    _gates(project, "true")
    implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                      invoke=FakeAgent(writes={"src/a.txt": "good\n"}))
    good_sha = gitops.head_sha(project)

    _gates(project, "false")
    implement_feature(project, agent="claude", feature="001-x", only=["T002"],
                      invoke=FakeAgent(writes={"src/b.txt": "bad\n"}))

    assert gitops.head_sha(project) != good_sha  # the changed gate is checkpointed on target
    assert (project / "src/a.txt").read_text() == "good\n"
    assert not (project / "src/b.txt").exists()
    assert (project / "src" / "a.txt").read_text() == "good\n"
    assert not (project / "src" / "b.txt").exists()


def test_an_agent_failure_also_rolls_back(project):
    _gates(project, "true")
    agent = FakeAgent(writes={"src/a.txt": "half\n"}, outcome="model_error")
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "failed"
    assert not (project / "src" / "a.txt").exists()


@pytest.mark.parametrize("cause", ["model_error", "timeout", "stuck_loop"])
def test_a_failed_outcome_names_its_cause(project, cause):
    """`failed` is what swarm and auto act on; `cause` is what an escalating caller needs.

    dkd escalates model_error/timeout/stuck_loop up its chain, and it used to see only
    `failed` — which its escalation table does not list, so nothing ever escalated.
    """
    _gates(project, "true")
    agent = FakeAgent(writes={"src/a.txt": "half\n"}, outcome=cause)
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "failed"
    assert outcomes[0].cause == cause
    assert "scripted failure" in outcomes[0].detail


def test_the_run_is_stopped_at_the_first_failure_by_default(project):
    _gates(project, "false")
    agent = FakeAgent(writes={"src/a.txt": "x\n"})
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", invoke=agent)
    assert len(outcomes) == 1


def test_keep_going_attempts_them_all(project):
    _gates(project, "false")
    agent = FakeAgent(writes={"src/a.txt": "x\n"})
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", invoke=agent, stop_on_failure=False
    )
    assert len(outcomes) == 2


# ---------- tasks.md is a view, not the state ----------

def test_pending_tasks_ignores_completed_rows(project):
    assert [t for t, _ in pending_tasks(project, "001-x")] == ["T001", "T002"]


def test_a_task_is_matched_by_id_not_by_zero_padding(project):
    """Commit-message matching assumed `T0XX`, which the template never enforced — live
    spec 002 uses `T1..T39` and breaks it."""
    d = project / ".dk" / "specs" / "002-y"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text("- [ ] T7 Short id — `src/z.txt`\n")
    assert mark_done(project, "002-y", "T7")
    assert "- [x] T7" in (d / "tasks.md").read_text()


def test_the_ledger_records_every_attempt(project):
    _gates(project, "false")
    implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                      invoke=FakeAgent(writes={"src/a.txt": "x\n"}))
    rows = [r for r in Ledger(project).index() if r.get("kind") == "task"]
    assert rows and rows[-1]["outcome"] == "gate_failed"


# ---------- stage awareness ----------

STAGE_STATUS = """# F — Stage Status

**Pipeline state**: in-progress
**Current stage pointer**: Stage 2

## Stage 1 — Foundation ✅
**Task range**: T001-T001
- ✅ T001 — done

## Stage 2 — Delivery ⏳
**Task range**: T002-T004
- ⏳ T002 — pending
- ⏸ T003 — deferred, needs hardware

## Next action
Run `/dk-stage exec` to start Stage 2.
"""


def test_the_stage_file_is_parsed_rather_than_eyeballed(project):
    """`read-stage-status.sh` was written to emit this as JSON so a model would not have
    to parse markdown line by line — and no command ever called it."""
    d = project / ".dk" / "specs" / "001-x"
    (d / "stage-status.md").write_text(STAGE_STATUS)
    status = read_stage_status(d)
    assert status.current_stage == 2
    assert status.pipeline_state == "in-progress"
    assert status.next_action.startswith("Run `/dk-stage exec`")


def test_a_deferred_task_is_excluded_even_though_the_range_contains_it(project):
    """A `⏸` row inside `T002-T004` is still inside the range; subtracting only from the
    row set would let the range put it straight back."""
    d = project / ".dk" / "specs" / "001-x"
    (d / "stage-status.md").write_text(STAGE_STATUS)
    status = read_stage_status(d)
    assert status.tasks_for(2) == ["T002", "T004"]
    assert status.stage(2).deferred() == ["T003"]


def test_stage_scoping_limits_which_tasks_run(project):
    d = project / ".dk" / "specs" / "001-x"
    (d / "tasks.md").write_text(
        "- [ ] T001 One — `src/a.txt`\n- [ ] T002 Two — `src/b.txt`\n"
    )
    (d / "stage-status.md").write_text(
        "**Current stage pointer**: Stage 2\n\n## Stage 2 — Later ⏳\n"
        "**Task range**: T002-T002\n- ⏳ T002 — pending\n"
    )
    _gates(project, "true")
    agent = FakeAgent(writes={"src/b.txt": "x\n"})
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", invoke=agent, stage_scoped=True
    )
    assert [o.task_id for o in outcomes] == ["T002"]


# ---------- the swarm ----------

def test_the_swarm_refuses_without_a_graph(project):
    with pytest.raises(RuntimeError, match="graph build"):
        plan_waves(project, feature="001-x", max_workers=4)


def test_the_swarm_refuses_a_stale_graph(project):
    runner.invoke(app, ["graph", "build"])
    (project / ".dk" / "specs" / "001-x" / "tasks.md").write_text(
        TASKS + "- [ ] T004 New — `src/d.txt`\n"
    )
    with pytest.raises(RuntimeError, match="stale"):
        plan_waves(project, feature="001-x", max_workers=4)


def test_the_swarm_refuses_a_cyclic_graph(project):
    (project / ".dk" / "specs" / "001-x" / "tasks.md").write_text(
        "- [ ] T001 [needs:T002] A — `a.txt`\n- [ ] T002 [needs:T001] B — `b.txt`\n"
    )
    runner.invoke(app, ["graph", "build"])
    with pytest.raises(RuntimeError, match="cycle"):
        plan_waves(project, feature="001-x", max_workers=4)


def test_the_worker_cap_is_configuration_not_a_hardcoded_two(project):
    (project / ".dk" / "specs" / "001-x" / "tasks.md").write_text(
        "".join(f"- [ ] T00{i} T{i} — `f{i}.txt`\n" for i in range(1, 7))
    )
    runner.invoke(app, ["graph", "build"])
    assert len(plan_waves(project, feature="001-x", max_workers=6)[0]) == 6
    assert len(plan_waves(project, feature="001-x", max_workers=2)[0]) == 2


# ---------- the working tree ----------

def test_the_stash_sets_work_aside_and_puts_it_back(project):
    """THE DEFECT. `dk-swarm` told the agent: "Stage all tracked and untracked files…
    Do NOT ask the user — just commit automatically." That is a destructive, unasked-for
    act on somebody's uncommitted work."""
    (project / "wip.txt").write_text("half-finished\n")
    before = gitops.head_sha(project)

    stash = gitops.stash_working_tree(project, "dkify test")
    assert stash is not None
    assert not (project / "wip.txt").exists()
    assert gitops.head_sha(project) == before, "the working tree was committed, not stashed"

    gitops.restore_stash(project, stash)
    assert (project / "wip.txt").read_text() == "half-finished\n"


def test_stashing_a_clean_tree_is_a_no_op(project):
    assert gitops.stash_working_tree(project, "dkify test") is None


def test_a_lost_stash_is_reported_rather_than_silently_dropped(project):
    (project / "wip.txt").write_text("x\n")
    stash = gitops.stash_working_tree(project, "dkify test")
    subprocess.run(["git", "stash", "drop"], cwd=project, capture_output=True)
    with pytest.raises(gitops.GitError, match="recover by hand"):
        gitops.restore_stash(project, stash)


def test_changed_files_sees_a_brand_new_file(project):
    """Without `add -N` first, a task that CREATED something reads as having changed
    nothing."""
    base = gitops.head_sha(project)
    (project / "brand-new.txt").write_text("x\n")
    assert "brand-new.txt" in gitops.changed_files(project, base)


# ---------- the command bodies ----------

def test_dk_implement_delegates_and_keeps_its_stage_awareness(project):
    body = (project / ".dk" / "commands" / "dk-implement.md").read_text()
    assert "dkify implement run" in body
    assert "stage-status.md" in body
    assert "/dk-stage close" in body
    assert "Never commit" in body


def test_dk_swarm_no_longer_tells_the_agent_to_commit_the_users_tree(project):
    body = (project / ".dk" / "commands" / "dk-swarm.md").read_text()
    assert "dkify swarm run" in body
    assert "stash" in body.lower()
    # Checked against the IMPERATIVE lines, not the whole body: the rules section quotes
    # the old instruction in order to forbid it, and a bare substring test would make
    # that explanation unwriteable.
    instructions = [
        line for line in body.splitlines()
        if line.strip().startswith(("1.", "2.", "3.", "4.", "5.")) or "```" in line
    ]
    assert not any("commit automatically" in line for line in instructions)
    assert "Never commit the user's working tree" in body
    assert "Never compute waves yourself" in body


def test_a_swarm_merge_ticks_the_row_and_commits_it(project):
    """`dk-swarm` used to merge a task's work and leave its row reading `[ ]`.

    The planner skips `[x]`, so the checkpoint and the repository disagreed about what was
    done and the checkpoint was the one being trusted: a resumed `--stage` run proposed
    re-executing tasks whose work was already merged, on top of that work. Not a resume-only
    fault — a clean run ended the same way.

    Asserted through `_tick_merged` rather than a whole swarm, because the defect was one
    missing call and the merge machinery around it already has its own tests. The commit half
    matters as much as the tick: `run_swarm` stashes the caller's tree on entry and restores
    it in a `finally`, so a tick left uncommitted meets that restore.
    """
    from dkify.pipeline.swarm import _tick_merged

    tasks = project / ".dk" / "specs" / "001-x" / "tasks.md"
    before = gitops.head_sha(project)

    _tick_merged(project, "001-x", "T001")

    assert "- [x] T001" in tasks.read_text()
    assert "- [ ] T002" in tasks.read_text(), "only the merged row moves"
    assert gitops.head_sha(project) != before, "the tick is committed, not left in the tree"
    assert not subprocess.run(
        ["git", "status", "--porcelain", str(tasks)],
        cwd=project, capture_output=True, text=True,
    ).stdout.strip(), "tasks.md is clean after the tick"


def test_ticking_a_row_that_is_already_done_commits_nothing(project):
    """Idempotent, because a re-run of a wave that partly succeeded would otherwise commit
    an empty change per already-merged task and bury the real history."""
    from dkify.pipeline.swarm import _tick_merged

    _tick_merged(project, "001-x", "T001")
    after_first = gitops.head_sha(project)
    _tick_merged(project, "001-x", "T001")

    assert gitops.head_sha(project) == after_first


# ---------- issue #37: the tick rides in its own commit ----------

def test_a_task_commit_carries_its_own_checkbox(project):
    """#37. `implement_task` committed and THEN ticked, so task N's box rode in task N+1's
    `git add .` and the last task's tick was never committed (a run always ended with
    `tasks.md` dirty). The tick must ride in its own task's commit."""
    _gates_committed(project, "true")
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(writes={"src/a.txt": "hello\n"}),
    )
    assert outcomes[0].status == "done"
    # the last (only) task's tick was committed — the tree is clean afterwards
    assert not subprocess.run(
        ["git", "status", "--porcelain"], cwd=project,
        capture_output=True, text=True,
    ).stdout.strip(), "tasks.md must be clean after the run — its tick was committed"
    tasks_at_head = subprocess.run(
        ["git", "show", "HEAD:.dk/specs/001-x/tasks.md"],
        cwd=project, capture_output=True, text=True,
    ).stdout
    assert "- [x] T001" in tasks_at_head, \
        "the commit that sealed T001 carries its own checkbox"


def test_a_rollback_does_not_untick_a_passing_task(project):
    """#37's point 3. Because the tick rides in its own commit, rolling back a later task
    cannot un-tick an earlier one that passed its gates."""
    _gates(project, "true")
    implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                      invoke=FakeAgent(writes={"src/a.txt": "good\n"}))
    assert "- [x] T001" in (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()

    _gates(project, "false")
    implement_feature(project, agent="claude", feature="001-x", only=["T002"],
                      invoke=FakeAgent(writes={"src/b.txt": "bad\n"}))
    # T002 was rolled back; T001's box survives
    tasks = (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()
    assert "- [x] T001" in tasks
    assert "- [ ] T002" in tasks


# ---------- issue #38: swarm gates + no-op worker ----------

def _swarm_run(project, gates_spec: str, writes: dict[str, str] | None):
    from dkify.pipeline.swarm import run_swarm
    _gates(project, gates_spec)
    # gates must be committed so a worktree (a checkout of the branch) can see them
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "gates"], cwd=project, capture_output=True)
    runner.invoke(app, ["graph", "build"])
    _rid, outcomes = run_swarm(
        project, agent="claude", feature="001-x", max_workers=4,
        invoke=FakeAgent(writes=writes),
    )
    return outcomes


def test_a_no_op_swarm_worker_is_failed_not_merged(project):
    """#38. A worker that produces no changes commits nothing (commit -> None). It must be
    reported failed, not merged as an empty branch — the B001/B002 hole."""
    outcomes = _swarm_run(project, "true", writes=None)
    worker = outcomes[0].workers[0]
    assert worker.status == "failed"
    assert "no changes" in worker.detail


def test_a_swarm_worker_that_fails_gates_is_not_merged(project):
    """#38. Gates now run in the worktree before merge; a worker whose work fails a gate is
    reported and NOT merged — the strongest statement becomes "it failed a gate", not "an
    agent said it was fine"."""
    outcomes = _swarm_run(project, "false", writes={"src/a.txt": "hello\n"})
    worker = outcomes[0].workers[0]
    assert worker.status == "failed"
    assert "gate_failed" in worker.detail
    # nothing was merged — the branch tip is still the base
    assert "Swarm: merge" not in subprocess.run(
        ["git", "log", "--oneline"], cwd=project, capture_output=True, text=True,
    ).stdout


@pytest.mark.parametrize("reported", ["blocked", "deferred"])
def test_swarm_retains_partial_work_without_merging_or_ticking(project, reported):
    from dkify.pipeline.swarm import run_swarm
    _gates_committed(project, "true")
    runner.invoke(app, ["graph", "build"])
    parent, waves = run_swarm(
        project, agent="claude", feature="001-x",
        invoke=FakeAgent({"src/a.txt": "partial"}, outcome=reported),
    )
    worker = waves[0].workers[0]
    assert worker.status == "deferred"
    assert not (project / "src/a.txt").exists()
    assert "- [ ] T001" in (project / ".dk/specs/001-x/tasks.md").read_text()
    record = Ledger(project).load(worker.run_id)
    assert Path(record["worktree"]).joinpath("src/a.txt").read_text() == "partial"
    assert Ledger(project).load(parent)["outcome"] == "blocked"


def test_swarm_missing_gate_preflights_without_dispatch(project):
    from dkify.pipeline.swarm import run_swarm
    _gates_committed(project, '"${DK_VENV:-.dk/.venv}/bin/pytest" -q')
    runner.invoke(app, ["graph", "build"])
    agent = FakeAgent({"src/a.txt": "must not run"})
    parent, waves = run_swarm(project, agent="claude", feature="001-x", invoke=agent)
    assert not agent.calls
    assert waves[0].workers[0].status == "gate_unavailable"
    assert Ledger(project).load(parent)["outcome"] == "gate_unavailable"


def test_swarm_gate_disappearing_preserves_uncommitted_work(project):
    from dkify.pipeline.swarm import run_swarm
    _gates_committed(project, "exit 127")
    runner.invoke(app, ["graph", "build"])
    _, waves = run_swarm(
        project, agent="claude", feature="001-x", invoke=FakeAgent({"src/a.txt": "unjudged"}),
    )
    worker = waves[0].workers[0]
    assert worker.status == "gate_unavailable"
    record = Ledger(project).load(worker.run_id)
    assert Path(record["worktree"]).joinpath("src/a.txt").read_text() == "unjudged"
    assert not (project / "src/a.txt").exists()


def test_a_rollback_preserves_untracked_pipeline_artifacts(project):
    """SEV-1 regression. The feature-002 rollout's rollback ran `git clean -fd`, which
    deleted the untracked spec/plan/tasks/graph/memory that an EARLIER pipeline phase
    wrote but never committed — the pipeline effectively deleted its own plan. A red
    task's rollback must restore tracked changes and remove only the files that task
    created, leaving pre-existing untracked pipeline state intact."""
    project_dir = Path(project)
    # An untracked pipeline artifact from a prior phase (never committed, like dk-auto
    # leaves spec/graph/memory).
    artifact = project_dir / ".dk" / "specs" / "002-z" / "memory" / "context.md"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text("## prior phase wrote this uncommitted\n")
    assert artifact.exists()

    _gates(project_dir, "false")  # red gate forces the rollback
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(writes={"src/a.txt": "broken\n"}),
    )
    assert outcomes[0].status == "gate_failed"
    assert not (project_dir / "src" / "a.txt").exists(), "task's own file must be cleaned"
    assert artifact.exists(), "untracked pipeline artifact was destroyed by rollback"


def test_a_blocked_task_is_deferred_not_ticked_and_not_committed(project):
    """SEV-3. T021-T030 recorded `done` when the agents had deliberately stopped on the
    open G2 gate (B002-B011) — the ledger said done, the tree said not. An agent that
    reports blocked (external gate) must be recorded `deferred`, leave tasks.md unticked,
    and make no commit — re-running won't change anything until the gate does.

    G1 changes one half: a deferred task with a REAL diff (code half written) keeps that
    diff — it is committed with a `(deferred)` subject, no tick, no gates. This test is
    the no-real-diff case (a blocked agent that wrote nothing): nothing to preserve, so
    nothing is committed."""
    project_dir = Path(project)
    agent = FakeAgent(outcome="blocked")
    # #63 preflight: the scaffolded gates cannot resolve in a tmp project (no .dk/.venv),
    # so state the intent — committed, because the deferred path never rolls back.
    _gates_committed(project_dir, "false")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "deferred"
    assert "- [ ] T001" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text(), \
        "a deferred task must not be ticked done"
    # nothing was committed by the deferred task (there was nothing real to preserve)
    tip = subprocess.run(["git", "log", "--oneline", "-1"], cwd=project_dir,
                         capture_output=True, text=True).stdout
    assert "T001" not in tip
    # ledger records the parent as deferred, not blocked
    rec = Ledger(project_dir).load(_rid) or {}
    assert rec.get("outcome") == "deferred"


def test_deferred_task_with_a_diff_is_committed_not_ticked(project):
    """G1 — the work-loss fix. T013/T019 agents completed the code half (53 deleted
    routes, 13 green tests), reported `deferred` on the externally-gated second half, and
    the old scoped rollback DELETED the completed half — in T019 the same deletion was
    done, discarded, and redone in a later session. The completed half must be preserved:
    committed (attribution + run id), row still `[ ]`, ledger `deferred` + sha, and the
    gates must NOT run (they are meaningless against an open external blocker)."""
    project_dir = Path(project)
    _gates(project_dir, "false")  # would fail — proving gates did not run
    agent = FakeAgent(writes={"src/controller.py": "half done\n"}, outcome="deferred")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "deferred"
    assert outcomes[0].commit_sha, "the completed half must be committed"
    rec = Ledger(project_dir).load(outcomes[0].run_id) or {}
    retained = Path(rec["worktree"])
    assert (retained / "src" / "controller.py").read_text() == "half done\n", \
        "completed work was not preserved in the retained task worktree"
    assert not (project_dir / "src" / "controller.py").exists(), \
        "a deferred commit must not merge into the target branch"
    # row not ticked — the whole task did NOT land
    assert "- [ ] T001" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text()
    # the commit carries the Dkify author + (deferred) subject + run id
    show = subprocess.run(
        ["git", "show", "--format=%an <%ae>%n%B", "-s", outcomes[0].commit_sha],
        cwd=project_dir, capture_output=True, text=True,
    ).stdout
    assert show.startswith("Dkify by Data Kinetic <dkify@datakinetic.com>")
    assert "(deferred)" in show
    assert f"Run-Id: {outcomes[0].run_id}" in show
    # ledger: deferred, with the sha
    assert rec.get("outcome") == "deferred"
    assert rec.get("commit_sha") == outcomes[0].commit_sha


def test_deferred_task_with_no_diff_makes_no_commit(project):
    """G1/FR-002. A deferred agent that only wrote pipeline state (a blockers note, say —
    nothing outside .dk/) has nothing real to preserve, so no commit happens."""
    project_dir = Path(project)
    agent = FakeAgent(
        writes={".dk/memory/scratch.md": "pipeline-only note\n"}, outcome="deferred"
    )
    # #63 preflight + committed config (see above).
    _gates_committed(project_dir, "false")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "deferred"
    assert outcomes[0].commit_sha is None
    tip = subprocess.run(["git", "log", "--oneline", "-1"], cwd=project_dir,
                         capture_output=True, text=True).stdout
    assert "T001" not in tip


# ---------- C1: the widened ledger record ----------


def test_outcome_union_gains_deferred_interrupted_rejected():
    """C1. The engine records `deferred` (external gate), `interrupted` (batch stopped
    between tasks) and `rejected` (empty "done") — none of which the old union allowed,
    which is why T024's false done and the deleted deferrals were recorded as other things."""
    from dkify.ledger.schema import Outcome

    assert "deferred" in Outcome.__args__
    assert "interrupted" in Outcome.__args__
    assert "rejected" in Outcome.__args__


def test_run_carries_blockers():
    """C1. The agent's blockers must reach the record — the only durable copy if the
    harness (not the agent) writes memory/blockers.md, and the ledger is the record."""
    run = Run(run_id="r", command="dk-implement", blockers=["B001 live verify pending"])
    assert run.blockers == ["B001 live verify pending"]


def test_index_rows_carry_task_id_and_feature(project):
    """C1. The landed-query (G4/G5) line-scans index rows for kind==task + feature; an
    old row without the keys must be tolerated as a non-match, never an error."""
    agent = FakeAgent(writes={"src/a.txt": "hello\n"})
    _gates(project, "true")
    implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    rows = [r for r in Ledger(project).index() if r.get("kind") == "task"]
    assert rows
    assert rows[0]["task_id"] == "T001"
    assert rows[0]["feature"] == "001-x"


# ---------- G2: blockers survive rollback ----------


def test_blockers_survive_a_scoped_rollback(project):
    """G2/FR-004. T006's result said "recorded as blocker B001" and memory/blockers.md was
    empty when the run finished — the rollback reverted the un-committed write. A later
    red task's rollback must NOT remove the entries (the file is a PIPELINE_PATHS prefix)."""
    project_dir = Path(project)
    # T001 defers with a blocker note. #63 preflight: declare the gates intent in a tmp
    # project (the scaffold's gates cannot resolve without .dk/.venv); committed,
    # because the deferred path never rolls back.
    _gates_committed(project_dir, "false")
    implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(outcome="deferred", blockers=["B001 live verify pending"]),
    )
    blockers_path = project_dir / ".dk" / "specs" / "001-x" / "memory" / "blockers.md"
    assert blockers_path.exists()
    assert "B001" in blockers_path.read_text()

    # T002 then fails its gates and rolls back — the blocker file must survive. T002 needs
    # T001, and a deferred dependency has not landed (#335), so T001 lands first here.
    _task_record(project_dir, "T001", "done")
    _gates(project_dir, "false")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T002"],
        invoke=FakeAgent(writes={"src/b.txt": "broken\n"}),
    )
    assert outcomes[0].status == "gate_failed", outcomes[0].detail
    assert blockers_path.exists(), "blockers.md was destroyed by a later rollback"
    assert "B001" in blockers_path.read_text()


def test_blockers_append_is_idempotent_by_identifier(project):
    """G2/FR-004. Re-running (resume) must not duplicate a blocker already recorded."""
    project_dir = Path(project)
    agent = FakeAgent(outcome="deferred", blockers=["B001 live verify pending"])
    # #63 preflight + committed config (see above).
    _gates_committed(project_dir, "false")
    implement_feature(project_dir, agent="claude", feature="001-x", only=["T001"],
                      invoke=agent)
    implement_feature(project_dir, agent="claude", feature="001-x", only=["T001"],
                      invoke=agent)
    body = (project_dir / ".dk" / "specs" / "001-x" / "memory" / "blockers.md").read_text()
    assert body.count("B001") == 1, f"blocker duplicated across resume:\n{body}"


# ---------- G3: empty "done" is rejected ----------


def test_empty_done_is_rejected_not_ticked(project):
    """G3/FR-005. T024 returned done with a commit touching only tasks.md — no controller
    file. Gates passed vacuously. Rejection happens before tick/commit, so nothing to
    undo exists."""
    project_dir = Path(project)
    _gates(project_dir, "true")
    agent = FakeAgent(writes={".dk/specs/001-x/tasks.md": "touched only the task row\n"})
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "rejected"
    assert "- [ ] T001" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text(), \
        "a rejected task must not be ticked"
    rec = Ledger(project_dir).load(outcomes[0].run_id) or {}
    assert rec.get("outcome") == "rejected"


def test_docs_marked_row_is_allowed(project):
    """G3/FR-007. A row carrying `[docs]` legitimately completes with a pipeline-only diff
    (tasks.md tick). The whitelist is per-row and explicit — never a global flag."""
    project_dir = Path(project)
    d = project_dir / ".dk" / "specs" / "003-docs"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(
        "- [ ] T001 [docs] Write the README — `README.md`\n"
    )
    (d / "spec.md").write_text("# Docs\n## Clarifications\nREADME describes the project.\n")
    (d / "plan.md").write_text("Write README.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project_dir, "003-docs", adopted=True)
    _gates(project_dir, "true")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="003-docs", only=["T001"],
        invoke=FakeAgent(writes={"README.md": "# ok\n"}),
    )
    assert outcomes[0].status == "done"



@pytest.mark.parametrize("marker, expected", [
    ("[kind:docs]", "done"),   # the form /dk-tasks and dkd write (DK-OS-v3 Stage 0)
    ("[docs]", "done"),
    ("", "rejected"),          # an unmarked change task still needs a real change
    ("Document the `[kind:docs]` marker:", "rejected"),  # quoted, not a marker (#353 review)
])
def test_a_kind_docs_row_writing_only_pipeline_files_lands(project, marker, expected):
    """DK-OS-v3 Stage 0. `/dk-tasks` writes `[kind:docs]`, which dkd reads as docs, but
    implement only knew `[docs]`: a docs task whose outputs live under `.dk/plans/` was
    rejected as "no changes outside pipeline files"."""
    project_dir = Path(project)
    d = project_dir / ".dk" / "specs" / "004-kdocs"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(f"- [ ] T001 {marker} Write the port manifest — `.dk/plans/x.md`\n")
    (d / "spec.md").write_text("# Docs\n## Clarifications\nA port manifest.\n")
    (d / "plan.md").write_text("Write the manifest.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project_dir, "004-kdocs", adopted=True)
    _gates(project_dir, "true")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="004-kdocs", only=["T001"],
        invoke=FakeAgent(writes={".dk/plans/x.md": "# manifest\n"}),
    )
    assert outcomes[0].status == expected, outcomes[0].detail

def test_missing_declared_output_is_rejected(project):
    """G3/FR-006. The task declares `src/controller.py` but the agent touched something
    else — a lie the old gates could not see (they pass when nothing was built)."""
    project_dir = Path(project)
    _gates(project_dir, "true")
    agent = FakeAgent(writes={"src/other.txt": "not the declared output\n"})
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "rejected"
    assert "declared output" in outcomes[0].detail
    rec = Ledger(project_dir).load(outcomes[0].run_id) or {}
    assert (Path(rec["worktree"]) / "src/other.txt").read_text() == \
        "not the declared output\n"
    assert not (project_dir / "src/other.txt").exists()


def test_a_declared_dotfile_that_is_not_touched_is_rejected(project):
    """F1 end to end. `.gitignore` used to be no path at all (`strip(".")` ate its only
    dot), so a task declaring it could skip it and still land. It is a declared output
    now, and the implement check holds the task to it."""
    project_dir = Path(project)
    d = project_dir / ".dk" / "specs" / "004-dot"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text("- [ ] T001 Ignore build output — `.gitignore`\n")
    (d / "spec.md").write_text("# Dot\n## Clarifications\nIgnore build output.\n")
    (d / "plan.md").write_text("Add a .gitignore.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project_dir, "004-dot", adopted=True)
    _gates(project_dir, "true")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="004-dot", only=["T001"],
        invoke=FakeAgent(writes={"src/other.txt": "not the declared output\n"}),
    )
    assert outcomes[0].status == "rejected"
    assert "declared output(s) not touched: .gitignore" in outcomes[0].detail


# ---------- G4: agent context carries sibling state ----------


def test_agent_context_carries_sibling_state(project):
    """G4/FR-008. T019 re-deferred citing "WS4/T024 has not landed" after T024 HAD landed
    — the agent read the task text, not the ledger. The sibling's done state must be in
    the arguments the agent receives; the running task excludes itself."""
    project_dir = Path(project)
    _gates(project_dir, "true")
    # T001 lands done via the real engine (ledger + tick).
    implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(writes={"src/a.txt": "hello\n"}),
    )
    agent = FakeAgent(outcome="deferred")
    implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T002"], invoke=agent
    )
    context = agent.calls[-1]
    assert "Task state (ledger):" in context
    assert "T001 done" in context, f"sibling state missing from agent context:\n{context}"
    assert "T002" not in context.split("Task state (ledger):")[1], \
        "the running task must exclude itself from the summary"


# ---------- G5: interrupt and resume ----------


def test_interrupted_batch_records_interrupted_parent(project):
    """G5/FR-009. A batch killed between tasks must finalize the parent as `interrupted`,
    not leave it as a no_result row that reads like the batch never ran."""
    project_dir = Path(project)
    _gates(project_dir, "true")
    calls = {"n": 0}

    def _kill_on_second(agent, command, *, project_root, arguments="", **kwargs):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise KeyboardInterrupt
        return FakeAgent(writes={"src/a.txt": "x\n"}, outcome="done")(
            agent, command, project_root=project_root, arguments=arguments, **kwargs
        )

    with pytest.raises(KeyboardInterrupt):
        implement_feature(
            project_dir, agent="claude", feature="001-x", invoke=_kill_on_second,
        )
    # the parent row records interrupted
    rows = [
        r for r in Ledger(project_dir).index()
        if r.get("kind") == "command" and r.get("command") == "dk-implement"
    ]
    assert rows, "parent run was never recorded"
    assert rows[-1]["outcome"] == "interrupted"


def test_resume_rerun_skips_landed_tasks(project):
    """G5/FR-010. A deferred-but-unticked task must not re-execute on resume: the ledger
    says it landed (deferred), even though tasks.md still shows `[ ]`. tick or no tick —
    the ledger is the record."""
    project_dir = Path(project)
    _gates(project_dir, "true")

    # A deferred task is never ticked (T007) — set up exactly that state: the ledger
    # holds outcome=deferred for T002 while tasks.md still shows `[ ] T002`.
    from dkify.ledger import Run, make_run_id, utc_now, Ledger

    Ledger(project_dir).save(Run(
        run_id=make_run_id("dk-implement", "claude"), command="dk-implement", kind="task",
        agent="claude", feature="001-x", task_id="T002", outcome="deferred",
        started_at=utc_now(), ended_at=utc_now(),
    ))
    assert "- [ ] T002" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text()

    agent = FakeAgent(writes={"src/z.txt": "should not run\n"}, outcome="done")
    skipped: list[str] = []
    implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T002"], invoke=agent,
        skipped=skipped,
    )
    assert skipped == ["T002"], f"resume re-executed a landed task: {agent.calls}"
    assert agent.calls == [], f"a landed task was re-executed: {agent.calls}"


# ---------- #55: a rollback must touch ONLY what the task itself created ----------
#
# `rollback_scoped` was the FIX for the feature-002 SEV-1 and carried the same defect: it
# derived "the task's files" from `changed_files(root, sha)` computed AFTER the reset, at
# which point `git add -N .` marks every untracked file in the tree as new. A year-old
# directory was indistinguishable from one written a minute ago, so an unrelated failing
# task deleted an 8.6GB evidence corpus and a whole untracked `.claude/` tree.


def _untracked(project, rel: str, content: str = "x") -> Path:
    p = Path(project) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def test_rollback_preserves_preexisting_untracked_files(project):
    """#55. Files that were untracked BEFORE the task are never the task's to delete."""
    pre_sha = gitops.head_sha(project)
    corpus = _untracked(project, "_data/evidence.csv", "8GB of evidence")
    skill = _untracked(project, "_notes/keep.md")
    before = gitops.untracked_files(project)

    mine = _untracked(project, "src/created_by_task.txt")

    removed = gitops.rollback_scoped(
        project, pre_sha, keep=set(), preexisting_untracked=before
    )

    assert corpus.exists(), "a pre-existing untracked file was deleted by an unrelated task"
    assert skill.exists()
    assert not mine.exists(), "the task's own file should still be rolled back"
    assert removed == ["src/created_by_task.txt"]


def test_rollback_without_a_snapshot_is_the_old_unsafe_behaviour(project):
    """The guard is the snapshot, not the keep-list: omitting it means 'nothing pre-existed'."""
    pre_sha = gitops.head_sha(project)
    stray = _untracked(project, "_data/stray.txt")

    gitops.rollback_scoped(project, pre_sha, keep=set(), preexisting_untracked=set())

    assert not stray.exists()


def test_deferred_commit_excludes_preexisting_untracked_files(project):
    """#55 defect 1. A deferred task must not `git add` an unrelated untracked corpus."""
    from dkify.pipeline.implement import real_diff

    pre_sha = gitops.head_sha(project)
    _untracked(project, "_data/evidence.csv", "8GB")
    before = gitops.untracked_files(project)
    _untracked(project, "src/real_work.py", "print(1)")

    assert real_diff(project, pre_sha, before) == ["src/real_work.py"]
    assert "_data/evidence.csv" in real_diff(project, pre_sha, set()), (
        "guard test: without the snapshot the corpus is wrongly claimed as the task's work"
    )


def test_cached_removal_requires_a_landed_ignore_rule(project):
    target = project / "generated.txt"
    target.write_text("generated\n")
    subprocess.run(["git", "add", "generated.txt"], cwd=project, check=True)
    subprocess.run(["git", "commit", "-qm", "generated baseline"], cwd=project, check=True)
    subprocess.run(["git", "rm", "--cached", "generated.txt"], cwd=project, check=True)
    assert gitops.unignored_cached_deletions(project) == ["generated.txt"]
    (project / ".gitignore").write_text("generated.txt\n")
    assert gitops.unignored_cached_deletions(project) == []


def test_preexisting_untracked_user_file_rejects_dispatch(project):
    """2.4 refuses a dirty user tree before an isolated worker is launched."""
    _gates(project, "true")
    (Path(project) / ".dk" / "specs" / "001-x" / "tasks.md").write_text(
        "- [ ] T009 Refactor the thing, no declared output\n"
    )
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "clean"], cwd=project, capture_output=True)

    _untracked(project, "_data/stray.csv", "unrelated")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)

    agent = FakeAgent(outcome="done")
    with pytest.raises(gitops.GitError, match="pre-existing user changes"):
        implement_feature(
            project, agent="claude", feature="001-x", only=["T009"], invoke=agent
        )
    assert agent.calls == []


def test_preexisting_untracked_user_file_is_not_attributed_to_task(project):
    """A refused dispatch never creates a task run or attributes the user's file."""
    _gates(project, "true")
    _untracked(project, "_data/stray.csv", "unrelated")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)

    with pytest.raises(gitops.GitError, match="pre-existing user changes"):
        implement_feature(
            project, agent="claude", feature="001-x", only=["T001"],
            invoke=FakeAgent(writes={"src/a.txt": "hello"}, outcome="done"),
        )
    assert all(row.get("task_id") is None for row in Ledger(project).index())


# ---------- D022: warn always, refuse above the threshold ----------


def test_oversized_rollback_refuses_without_force(project):
    """D022. Above the limit the rollback refuses and leaves the tree EXACTLY as it was."""
    pre_sha = gitops.head_sha(project)
    before = gitops.untracked_files(project)
    for i in range(5):
        _untracked(project, f"build/out{i}.bin", "x" * 10)

    warned: list[str] = []
    with pytest.raises(gitops.RollbackRefused) as exc:
        gitops.rollback_scoped(
            project, pre_sha, keep=set(), preexisting_untracked=before,
            max_files=3, on_warn=warned.append,
        )

    assert exc.value.n_files == 5
    assert all((Path(project) / f"build/out{i}.bin").exists() for i in range(5)), (
        "a refused rollback must not delete anything"
    )
    assert warned, "the set about to be removed is always reported"


def test_oversized_rollback_proceeds_with_force(project):
    """D022. `force` is the deliberate override, and it does delete."""
    pre_sha = gitops.head_sha(project)
    before = gitops.untracked_files(project)
    for i in range(5):
        _untracked(project, f"build/out{i}.bin", "x" * 10)

    removed = gitops.rollback_scoped(
        project, pre_sha, keep=set(), preexisting_untracked=before,
        max_files=3, force=True,
    )

    assert len(removed) == 5
    assert not (Path(project) / "build/out0.bin").exists()


def test_protected_paths_survive_even_when_the_task_created_them(project):
    """D022's secondary guard: a project can name a path that is never cleaned."""
    pre_sha = gitops.head_sha(project)
    before = gitops.untracked_files(project)
    _untracked(project, "_corpus/big.csv", "data")

    gitops.rollback_scoped(
        project, pre_sha, keep={"_corpus/"}, preexisting_untracked=before,
    )

    assert (Path(project) / "_corpus/big.csv").exists()


def test_rollback_limits_read_from_config(project):
    """The thresholds are project-overridable, per D022."""
    from dkify.config import read_config, write_config
    from dkify.pipeline.implement import rollback_limits

    assert rollback_limits(project)["max_files"] == gitops.DEFAULT_MAX_CLEAN_FILES

    cfg = read_config(project)
    cfg["rollback"] = {"max_files": 7, "protected_paths": ["_corpus/"]}
    write_config(project, cfg)

    limits = rollback_limits(project)
    assert limits["max_files"] == 7
    assert limits["protected_paths"] == {"_corpus/"}


# ---------- #63: a gate that cannot run must not roll back work ----------

def test_a_gate_that_cannot_run_is_gate_unavailable_not_rolled_back(project):
    """A gate that cannot run retains unjudged work in its task worktree."""
    project_dir = Path(project)
    _gates(project_dir, "nonexistent-command-xyz")  # shell exits 127
    agent = FakeAgent(writes={"src/a.txt": "fine work\n"})
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["gate_unavailable"]
    assert "- [ ] T001" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text()
    rows = [r for r in Ledger(project_dir).index() if r.get("kind") == "task"]
    assert rows[0]["outcome"] == "gate_unavailable"
    rec = Ledger(project_dir).load(rows[0]["run_id"]) or {}
    retained = Path(rec["worktree"])
    assert (retained / "src" / "a.txt").read_text() == "fine work\n"
    assert not (project_dir / "src" / "a.txt").exists()
    assert "command not found" in rec.get("error", "")


def test_gates_are_preflighted_before_the_first_dispatch(project):
    """#63. The scaffold's gates resolve their tools through .dk/.venv; in a tmp project
    there is no venv, so NO dispatch may happen — the agent must never run, nothing is
    spent, nothing is rolled back, and the record says why with a remedy."""
    project_dir = Path(project)
    body = (
        "gates:\n"
        f"  - name: pytest\n"
        f"    command: 'bash -c \"\\\"${{DK_VENV:-.dk/.venv}}/bin/pytest\\\" -x -q'\n"
        f"    must_exit: 0\n    timeout_s: 30\n"
    )
    (project_dir / ".dk" / "gates.yaml").write_text(body)
    agent = FakeAgent(writes={"src/a.txt": "never written\n"})
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["gate_unavailable"]
    assert agent.calls == [], "a dispatch was spent before the preflight refused it"
    assert not (project_dir / "src" / "a.txt").exists()
    rows = [r for r in Ledger(project_dir).index() if r.get("kind") == "task"]
    rec = Ledger(project_dir).load(rows[0]["run_id"]) or {}
    assert "setup-runtime.sh" in rec.get("error", "")


def test_preflight_passes_when_the_venv_and_tool_exist(project):
    """#63. A project WITH a venv (and the named tool in it) resolves — still
    gate_unavailable is not raised and the task proceeds to the gate itself."""
    project_dir = Path(project)
    venv = project_dir / ".dk" / ".venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "pytest").write_text("#!/bin/sh\nexit 0\n")
    (venv / "bin" / "pytest").chmod(0o755)
    _gates(
        project_dir,
        'bash -c \'"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q\'',
    )
    agent = FakeAgent(writes={"src/a.txt": "hello\n"})
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["done"], outcomes


# ---------- #57.5: a failed commit must not leave a phantom tick ----------

def test_commit_failure_unticked_recorded_and_work_preserved(project):
    """#57.5. The order was mark_done → commit → ledger.save: a GitError left tasks.md
    ticked, NO ledger row, and the work uncommitted. Now the tick is reverted, the row
    is written (failed, not nothing), and the work survives for recovery."""
    project_dir = Path(project)
    _gates_committed(project_dir, "true")

    # A pre-commit hook that fails forces `git commit` to error out.
    hooks = project_dir / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)

    agent = FakeAgent(writes={"src/a.txt": "hello\n"})
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["failed"]
    assert "- [ ] T001" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text(), \
        "the tick must not outlive the failed commit"
    rows = [r for r in Ledger(project_dir).index() if r.get("kind") == "task"]
    assert rows[0]["outcome"] == "failed"
    rec = Ledger(project_dir).load(rows[0]["run_id"]) or {}
    assert (Path(rec["worktree"]) / "src" / "a.txt").read_text() == "hello\n", \
        "the work stays in its retained worktree for recovery"
    assert not (project_dir / "src" / "a.txt").exists()
    assert "commit failed" in rec.get("error", "")


def test_missing_identity_fails_fast_before_any_dispatch(project, monkeypatch):
    """#57.5 pre-flight. Without user.email/user.name, `git commit` fails AFTER an agent
    ran and AFTER the tick. `implement_feature` must raise before the first dispatch, and
    the remedy must name the two keys."""
    project_dir = Path(project)
    # Isolate HOME so this machine's GLOBAL git identity cannot mask the missing local
    # one — `git config --get user.email` falls back to global by design.
    monkeypatch.setenv("HOME", str(project_dir / "fake-home"))
    for key in ("user.email", "user.name"):
        subprocess.run(["git", "config", "--unset", key], cwd=project_dir,
                       capture_output=True)

    agent = FakeAgent(writes={"src/a.txt": "never\n"})
    with pytest.raises(gitops.GitError) as exc:
        implement_feature(
            project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
        )
    assert agent.calls == [], "a dispatch was spent despite the missing identity"
    assert "user.email" in str(exc.value) and "user.name" in str(exc.value)


@pytest.mark.parametrize("report", [True, False])
def test_codex_final_message_cannot_overwrite_blocked_report(project, monkeypatch, report):
    """A real process emulates Codex: agent file write, then final-message -o write."""
    import json
    import os
    import sys

    binary_dir = project.parent / "codex-bin"
    binary_dir.mkdir(exist_ok=True)
    binary = binary_dir / "codex"
    binary.write_text(f"#!{sys.executable}\n" + '''
import json, pathlib, re, sys
body = sys.stdin.read()
result_path = pathlib.Path(re.findall(r"JSON file to exactly this path:\\s+(\\S+)", body)[-1])
pathlib.Path("src").mkdir(exist_ok=True)
pathlib.Path("src/a.txt").write_text("partial implementation\\n")
''' + ('''
result_path.write_text(json.dumps({"schema":"dk.result.v1", "run_id":result_path.parent.name,
    "command":"dk-implement", "ok":False, "outcome":"blocked", "summary":"Needs external evidence",
    "artifacts":[{"path":"src/a.txt","action":"created"}], "blockers":["External gate remains open"],
    "next_command":None, "payload":{}}))
''' if report else '') + '''
# Codex performs this unconditional write when its final response completes.
pathlib.Path(sys.argv[sys.argv.index("-o")+1]).write_text("Implementation complete; external gate remains open.")
print(json.dumps({"type":"turn.completed", "usage":{"input_tokens":4,"output_tokens":5}}))
''')
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary_dir) + os.pathsep + os.environ["PATH"])
    _gates_committed(project, "true")
    _parent, outcomes = implement_feature(project, agent="codex", feature="001-x", only=["T001"])
    assert "- [ ] T001" in (project / ".dk/specs/001-x/tasks.md").read_text()
    rec = Ledger(project).load(outcomes[0].run_id) or {}
    retained = Path(rec["worktree"])
    assert not (project / "src/a.txt").exists()
    if report:
        assert outcomes[0].status == "deferred"
        assert outcomes[0].commit_sha
        assert (retained / "src/a.txt").read_text() == "partial implementation\n"
        reports = list((retained / ".dk/runs").glob("*/result.json"))
        assert len(reports) == 1
        assert json.loads(reports[0].read_text())["outcome"] == "blocked"
        assert reports[0].with_name("codex-last-message.txt").read_text().startswith("Implementation complete")
    else:
        assert outcomes[0].status != "done"
        assert not (retained / "src/a.txt").exists()

def test_feature_context_reaches_parent_and_task_with_own_lineage(project):
    """[NOLOG] Normal batch execution retains shared identity on terminal records."""
    from uuid import uuid4
    from dkify.runtime.invoke import apply_run_context
    _gates_committed(project, "true")
    context = {key: str(uuid4()) for key in ("repository_id", "workspace_id", "agent_session_id")}
    context["source_revision"] = gitops.head_sha(project)
    # Shared callers cannot overwrite the batch's own identity or task kinds.
    context.update(parent_run_id="wrong-parent", kind="wrong-kind")
    fake = FakeAgent({"src/a.txt": "actual task output\n"})
    received = []
    def invoke(*args, **kwargs):
        received.append(kwargs["run_context"])
        completed = fake(*args, **kwargs)
        apply_run_context(completed.run, kwargs["run_context"])
        Ledger(project).save(completed.run)
        return completed
    parent_id, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                           invoke=invoke, run_context=context)
    assert outcomes[0].status == "done"
    parent = Ledger(project).load(parent_id)
    child = Ledger(project).load(outcomes[0].run_id)
    assert parent["kind"] == "command" and parent["parent_run_id"] is None
    assert child["kind"] == "task" and child["parent_run_id"] == parent_id
    for key in ("repository_id", "workspace_id", "agent_session_id", "source_revision"):
        assert parent[key] == context[key]
        assert child[key] == context[key]
    assert received == [{**{k: v for k, v in context.items() if k not in ("parent_run_id", "kind")}, "attempt": 1}]


def test_implement_cli_reads_explicit_managed_context(project, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4
    from dkify.runtime.local_context import child_environment
    session = SimpleNamespace(root=project, repository_id=str(uuid4()), workspace_id=str(uuid4()),
                              session_id=str(uuid4()), agent="claude", profile="dev", org_id="org_dev",
                              api_base="https://dev-api.example.test")
    received = []
    monkeypatch.setattr("dkify.implement_cli.implement_feature", lambda *a, **kw: received.append(kw) or ("parent", []))
    with child_environment(session) as env:
        result = runner.invoke(app, ["implement", "run", "--feature", "001-x", "--agent", "claude"], env=env)
    assert result.exit_code == 0, result.output
    assert received[0]["run_context"] == {
        "repository_id": session.repository_id, "workspace_id": session.workspace_id,
        "agent_session_id": session.session_id, "source_revision": gitops.head_sha(project),
    }


def test_interrupted_batch_retains_managed_identity(project):
    from uuid import uuid4
    _gates_committed(project, "true")
    context = {key: str(uuid4()) for key in ("repository_id", "workspace_id", "agent_session_id")}
    context["source_revision"] = gitops.head_sha(project)
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                          invoke=interrupt, run_context=context)
    records = [Ledger(project).load(row["run_id"]) for row in Ledger(project).index()]
    parent = next(row for row in records if row["command"] == "dk-implement" and row["kind"] == "command")
    assert parent["outcome"] == "interrupted"
    for key, value in context.items():
        assert parent[key] == value


@pytest.mark.parametrize("interrupted", [False, True])
def test_batch_preserves_start_budget_model_and_unknown_usage(project, monkeypatch, interrupted):
    from datetime import datetime, UTC, timedelta
    _gates_committed(project, "true")
    start = datetime(2026, 9, 12, 1, 0, tzinfo=UTC)
    end = start + timedelta(minutes=6)
    clock = iter([start, end])
    monkeypatch.setattr("dkify.pipeline.implement.utc_now", lambda: next(clock))
    fake = FakeAgent({"src/a.txt": "output\n"})
    def invoke(*args, **kwargs):
        if interrupted:
            raise KeyboardInterrupt()
        return fake(*args, **kwargs)
    args = dict(agent="claude", feature="001-x", only=["T001"], invoke=invoke,
                model="premium", budget_usd=4.25)
    if interrupted:
        with pytest.raises(KeyboardInterrupt):
            implement_feature(project, **args)
    else:
        implement_feature(project, **args)
    parents = [Ledger(project).load(row["run_id"]) for row in Ledger(project).index()
               if row["kind"] == "command" and row["command"] == "dk-implement"]
    parent = parents[-1]
    assert datetime.fromisoformat(parent["started_at"]) == start
    assert datetime.fromisoformat(parent["ended_at"]) == end
    assert parent["model_alias"] == "premium"
    assert parent["budget_usd"] == 4.25
    assert parent["tokens"]["prompt"] is None and parent["tokens"]["completion"] is None


@pytest.mark.parametrize('staged', [False, True])
def test_task_refuses_preexisting_tracked_work(project, staged):
    """A dirty local configuration is preserved by refusing dispatch. [NOLOG]"""
    _gates_committed(project, 'true')
    config = project / '.dk/config.yaml'
    config.write_text(config.read_text() + '\n# local-only telemetry preference\n')
    if staged:
        subprocess.run(['git', 'add', '.dk/config.yaml'], cwd=project, check=True)
        config.write_text(config.read_text() + '# additional unstaged preference\n')
    before = gitops.dirty_tracked_snapshot(project)
    original = config.read_bytes()
    agent = FakeAgent({'src/a.txt': 'task output'}, outcome='done')
    with pytest.raises(gitops.GitError, match='pre-existing user changes'):
        implement_feature(project, agent='claude', feature='001-x', only=['T001'],
                          invoke=agent)
    assert agent.calls == []
    assert config.read_bytes() == original
    assert not gitops.dirty_tracked_conflicts(project, before)
    assert not (project / 'src/a.txt').exists()


@pytest.mark.parametrize('outcome', ['done', 'deferred', 'failed'])
def test_agent_edit_of_preexisting_dirty_file_is_preserved_conflict(project, outcome):
    _gates_committed(project, 'true')
    config = project / '.dk/config.yaml'
    config.write_text(config.read_text() + '\n# local preference\n')
    subprocess.run(['git', 'add', '.dk/config.yaml'], cwd=project, check=True)
    staged = subprocess.check_output(['git', 'show', ':.dk/config.yaml'], cwd=project)
    original = config.read_text()
    agent = FakeAgent({'src/a.txt': 'partial work', '.dk/config.yaml': original + '# agent modification\n'}, outcome=outcome)
    with pytest.raises(gitops.GitError, match='pre-existing user changes'):
        implement_feature(project, agent='claude', feature='001-x', only=['T001'], invoke=agent)
    assert agent.calls == []
    assert config.read_text() == original
    assert subprocess.check_output(['git', 'show', ':.dk/config.yaml'], cwd=project) == staged
    assert not (project / 'src/a.txt').exists()
    assert '- [ ] T001' in (project / '.dk/specs/001-x/tasks.md').read_text()


@pytest.mark.parametrize('exit_code', [0, 1])
def test_gate_edit_of_preexisting_dirty_file_preserves_conflict(project, exit_code):
    _gates_committed(project, f"printf '# gate edit\\n' >> .dk/config.yaml; exit {exit_code}")
    config = project / '.dk/config.yaml'
    config.write_text(config.read_text() + '\n# local preference\n')
    original = config.read_text()
    agent = FakeAgent({'src/a.txt': 'work survives'})
    with pytest.raises(gitops.GitError, match='pre-existing user changes'):
        implement_feature(project, agent='claude', feature='001-x', only=['T001'],
                          invoke=agent)
    assert agent.calls == []
    assert config.read_text() == original
    assert not (project / 'src/a.txt').exists()


@pytest.mark.parametrize('pipeline_file', ['tasks.md', 'memory/blockers.md'])
def test_engine_preserves_dirty_pipeline_files_before_its_own_writes(project, pipeline_file):
    _gates_committed(project, 'true')
    path = project / '.dk/specs/001-x' / pipeline_file
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# Blockers\n')
        subprocess.run(['git', 'add', str(path)], cwd=project, check=True)
        subprocess.run(['git', 'commit', '-qm', 'blocker baseline'], cwd=project, check=True)
    path.write_text(path.read_text() + '\nLocal draft note\n')
    if pipeline_file == 'tasks.md':
        from dkify.pipeline.refinement import certify_refinement
        certify_refinement(project, '001-x', adopted=True)
    original = path.read_bytes()
    base = gitops.head_sha(project)
    _, results = implement_feature(project, agent='claude', feature='001-x', only=['T001'],
        invoke=FakeAgent({'src/a.txt': 'partial work'}, outcome='deferred', blockers=['B009 external gate']))
    assert results[0].status == 'deferred'
    assert original.decode() in path.read_text()
    if pipeline_file.endswith('blockers.md'):
        assert 'B009 external gate' in path.read_text()
    assert gitops.head_sha(project) != base
    rec = Ledger(project).load(results[0].run_id) or {}
    assert (Path(rec['worktree']) / 'src/a.txt').read_text() == 'partial work'
    assert not (project / 'src/a.txt').exists()


def test_scoped_rollback_restores_task_staged_add_and_delete(project):
    base = gitops.head_sha(project)
    victim = project / 'AGENTS.md'
    original = victim.read_bytes()
    created = project / 'src/new.txt'
    created.parent.mkdir(parents=True, exist_ok=True)
    created.write_text('new task work')
    victim.unlink()
    subprocess.run(['git', 'add', '-A'], cwd=project, check=True)
    gitops.rollback_scoped(project, base, preexisting_untracked=set())
    assert victim.read_bytes() == original
    assert not created.exists()
    assert not subprocess.check_output(['git', 'status', '--porcelain'], cwd=project).strip()


def test_staged_deletion_recreated_in_worktree_is_a_conflict(project):
    path = project / 'AGENTS.md'
    path.unlink()
    subprocess.run(['git', 'add', 'AGENTS.md'], cwd=project, check=True)
    before = gitops.dirty_tracked_snapshot(project)
    assert 'AGENTS.md' in before
    path.write_text('recreated by execution')
    assert gitops.dirty_tracked_conflicts(project, before) == ['AGENTS.md']


def test_scoped_rollback_honors_tracked_keep_prefix(project):
    path = project / '.dk/specs/001-x/memory/blockers.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('# Blockers\n')
    subprocess.run(['git', 'add', str(path)], cwd=project, check=True)
    subprocess.run(['git', 'commit', '-qm', 'blocker baseline'], cwd=project, check=True)
    base = gitops.head_sha(project)
    path.write_text('# Blockers\nB001 new evidence\n')
    gitops.rollback_scoped(project, base, keep={'.dk/specs/'}, preexisting_untracked=set())
    assert path.read_text() == '# Blockers\nB001 new evidence\n'


def test_gate_failure_preserves_tracked_blocker_evidence_but_restores_pack_source(project):
    blocker = project / '.dk/specs/001-x/memory/blockers.md'
    pack = project / '.dk/packs/pilot/runtime/source.py'
    for path, content in [(blocker, '# Blockers\n'), (pack, 'original source\n')]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    _gates_committed(project, 'false')
    _, results = implement_feature(project, agent='claude', feature='001-x', only=['T001'],
        invoke=FakeAgent({'src/a.txt': 'work', str(pack.relative_to(project)): 'broken source'},
                         blockers=['B009 unresolved external gate']))
    assert results[0].status == 'gate_failed'
    assert 'B009 unresolved external gate' in blocker.read_text()
    assert pack.read_text() == 'original source\n'
    assert not (project / 'src/a.txt').exists()
    assert '- [ ] T001' in (project / '.dk/specs/001-x/tasks.md').read_text()


# ---------- write-through: the state authority gate (T053/T054/T059/T060) ----------

def _work_row(root, feature, task_id):
    from dkify.store.db import open_store

    with open_store(root) as con:
        return con.execute(
            "SELECT * FROM work_items WHERE feature = ? AND task_id = ?",
            (feature, task_id),
        ).fetchone()


def test_marking_a_task_done_writes_the_row_without_an_ingest(project):
    """T059, and the reason Phase 5 exists.

    `work_items` used to be populated only by `dkify store ingest`, so between a run
    and the next ingest the store said nothing had happened. The transition writes
    both sides now, and this asserts it with NO ingest anywhere in the test.
    """
    assert mark_done(project, "001-x", "T001", run_id="r1", outcome="done")

    row = _work_row(project, "001-x", "T001")
    assert row is not None, "the row exists without `store ingest` ever running"
    assert row["tick"] == 1
    assert row["last_run_id"] == "r1"
    assert row["actor"] == "dkify"
    assert row["source"] == "run"


def test_the_file_and_the_row_move_together(project):
    """A hand tick and a ledger run never disagree silently (T060), starting with
    the half this change owns: the tool itself cannot produce a disagreement."""
    mark_done(project, "001-x", "T001")

    text = (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()
    assert "- [x] T001" in text
    assert _work_row(project, "001-x", "T001")["tick"] == 1

    from dkify.store.work import file_sha, line_sha
    from dkify.store.db import open_store

    with open_store(project) as con:
        recorded = con.execute(
            "SELECT tasks_sha FROM task_files WHERE feature = ?", ("001-x",)
        ).fetchone()["tasks_sha"]
    assert recorded == file_sha(text), "task_files tracks the file as it now stands"

    line = next(ln for ln in text.splitlines(keepends=True) if "T001" in ln)
    assert _work_row(project, "001-x", "T001")["line_sha"] == line_sha(line)


def test_a_rollback_moves_both_sides_back(project):
    """#57.5 said the tick must not outlive the failure. Now neither must the row."""
    mark_done(project, "001-x", "T001")
    assert mark_pending(project, "001-x", "T001", outcome="failed", error="gate")

    assert "- [ ] T001" in (project / ".dk" / "specs" / "001-x" / "tasks.md").read_text()
    row = _work_row(project, "001-x", "T001")
    assert row["tick"] == 0
    assert row["last_error"] == "gate"


def test_an_uppercase_tick_can_now_be_rolled_back(project):
    """A latent bug this rewiring removes.

    `mark_pending` matched `mark == "x"` while `_TASK_LINE` accepts `[ xX]`, so a task
    somebody had ticked by hand as `[X]` survived every rollback — visually done, with
    the ledger saying otherwise, which is the exact inversion #57.5 set out to stop.
    """
    path = project / ".dk" / "specs" / "001-x" / "tasks.md"
    path.write_text(path.read_text().replace("- [ ] T001", "- [X] T001"))

    assert mark_pending(project, "001-x", "T001"), "an uppercase tick must roll back"
    assert "- [ ] T001" in path.read_text()


def test_a_manual_verdict_is_distinguishable_from_a_run(project):
    """`source` exists so "who moved this" has an answer other than "something did"."""
    mark_done(project, "001-x", "T001", actor="nick", source="manual")

    row = _work_row(project, "001-x", "T001")
    assert row["actor"] == "nick"
    assert row["source"] == "manual"


def test_the_write_through_preserves_bytes_in_a_ragged_file(project):
    """The render helper's guarantee, asserted through the real call path."""
    path = project / ".dk" / "specs" / "001-x" / "tasks.md"
    path.write_text("-   [ ]  T001   ragged   \n- [ ] T002 x\n")

    mark_done(project, "001-x", "T001")

    assert path.read_text() == "-   [x]  T001   ragged   \n- [ ] T002 x\n"


def test_a_transition_for_an_unknown_task_writes_nothing(project):
    """A row claiming a task the file does not have is worse than no row."""
    assert not mark_done(project, "001-x", "T999")
    assert _work_row(project, "001-x", "T999") is None


# ---------- drift detection and the operator verdict (T055/T056/T060) ----------

def _tasks(project):
    return project / ".dk" / "specs" / "001-x" / "tasks.md"


def test_a_transitioned_task_does_not_itself_drift(project):
    from dkify.store.work import detect_drift

    mark_done(project, "001-x", "T001")
    drift = detect_drift(project, "001-x")
    assert "T001" not in [d.task_id for d in drift.tasks]


def test_an_untouched_pending_task_is_not_drift(project):
    """Most tasks on a real feature have never been transitioned.

    Reporting every one of them the moment a single task runs is how a drift report
    becomes noise nobody reads. T002 is pending with no row: one source with nothing
    to say, not two sources disagreeing.
    """
    from dkify.store.work import detect_drift

    mark_done(project, "001-x", "T001")
    assert "T002" not in [d.task_id for d in detect_drift(project, "001-x").tasks]


def test_a_ticked_task_with_no_row_is_drift(project):
    """Different in kind: the store cannot corroborate a completion claim.

    The fixture ships `- [x] T003 Already done`, which is exactly the shape a project
    adopting Phase 5 has — and exactly what `ingest_work` used to paper over.
    """
    from dkify.store.work import detect_drift

    mark_done(project, "001-x", "T001")
    drifted = {d.task_id: d for d in detect_drift(project, "001-x").tasks}
    assert drifted["T003"].kind == "missing_row"
    assert drifted["T003"].file_tick is True


def test_a_hand_tick_is_detected_and_named(project):
    """T060. The hand tick and the ledger must never disagree SILENTLY.

    They are allowed to disagree — a person is entitled to tick a box — but the
    disagreement has to be visible and attributable, which is what this reports.
    """
    from dkify.store.work import detect_drift

    # A row that says PENDING is what makes this a hand EDIT rather than a ticked
    # task the store has never heard of — the two are different findings and the
    # report has to tell them apart.
    mark_done(project, "001-x", "T002")
    mark_pending(project, "001-x", "T002", outcome="failed")

    path = _tasks(project)
    path.write_text(path.read_text().replace("- [ ] T002", "- [x] T002"))

    drift = detect_drift(project, "001-x")
    found = {d.task_id: d for d in drift.tasks}

    assert not drift.clean
    assert found["T002"].kind == "hand_edit"
    assert found["T002"].file_tick is True
    assert found["T002"].store_tick is False
    assert "tasks.md says done" in found["T002"].describe()
    assert "the store says pending" in found["T002"].describe()


def test_a_moved_file_is_not_by_itself_drift(project):
    """A retitle moves the hash and disagrees with nothing.

    Reporting it as drift would train people to run the remedy reflexively, and a
    remedy run without reading is how a real disagreement gets overwritten.
    """
    from dkify.store.work import detect_drift

    mark_done(project, "001-x", "T001")
    path = _tasks(project)
    path.write_text(path.read_text().replace("First thing", "First thing, renamed"))

    drift = detect_drift(project, "001-x")

    assert drift.file_moved, "the file did change, and that is reported"
    assert "T001" not in [d.task_id for d in drift.tasks], (
        "a retitle disagrees with nothing"
    )


def test_a_project_that_has_never_run_reports_only_its_ticked_tasks(project):
    """Day one has no rows at all, and most tasks are pending.

    The accurate statement is not "clean" — the fixture's `- [x] T003` is a
    completion the store cannot corroborate, and saying so is the point. What must
    NOT happen is every pending task reporting too, which is what a rule keyed on
    "no row" rather than "ticked with no row" would have done.
    """
    from dkify.store.work import detect_drift

    drift = detect_drift(project, "001-x")

    assert [d.task_id for d in drift.tasks] == ["T003"]
    assert drift.recorded_sha is None, "nothing has ever been written for this feature"


def test_a_deleted_task_line_is_reported_rather_than_forgotten(project):
    from dkify.store.work import detect_drift

    mark_done(project, "001-x", "T001")
    path = _tasks(project)
    path.write_text("".join(l for l in path.read_text().splitlines(keepends=True)
                            if "T001" not in l))

    drift = detect_drift(project, "001-x")
    assert ("T001", "missing_line") in [(d.task_id, d.kind) for d in drift.tasks]


def test_a_verdict_resolves_the_drift_and_says_who(project):
    from dkify.store.work import detect_drift, reconcile_task

    mark_done(project, "001-x", "T001")
    path = _tasks(project)
    path.write_text(path.read_text().replace("- [ ] T002", "- [x] T002"))
    assert not detect_drift(project, "001-x").clean

    reconcile_task(project, "001-x", "T002", done=True, actor="nick",
                   reason="finished it by hand during the incident")

    assert "T002" not in [d.task_id for d in detect_drift(project, "001-x").tasks]
    row = _work_row(project, "001-x", "T002")
    assert row["actor"] == "nick"
    assert row["source"] == "reconcile"


def test_a_verdict_without_a_reason_is_refused(project):
    """The reason is the part most likely to be argued away, and the part that makes
    the record worth having six months later."""
    import pytest as _pytest

    from dkify.store.work import reconcile_task

    for reason in ("", "   ", "\n"):
        with _pytest.raises(ValueError, match="non-empty reason"):
            reconcile_task(project, "001-x", "T001", done=True, actor="nick", reason=reason)


def test_a_verdict_is_auditable_afterwards(project):
    from dkify.store.db import open_store
    from dkify.store.work import reconcile_task

    reconcile_task(project, "001-x", "T001", done=True, actor="nick",
                   reason="verified against the deploy log")

    with open_store(project) as con:
        row = con.execute(
            "SELECT * FROM events WHERE kind = 'reconcile' AND task_id = 'T001'"
        ).fetchone()
    assert row is not None
    assert "nick" in row["detail"]
    assert "verified against the deploy log" in row["detail"]


# ---------- `dkify store status` and the re-scoped repair tool (T057/T058) ----------

def test_store_status_reports_drift_and_exits_non_zero(project):
    """T057. Both sides, the remedy, and an exit code CI can act on."""
    mark_done(project, "001-x", "T002")
    mark_pending(project, "001-x", "T002")
    path = _tasks(project)
    path.write_text(path.read_text().replace("- [ ] T002", "- [x] T002"))

    result = runner.invoke(app, ["store", "status"])

    assert result.exit_code == 1
    assert "T002" in result.output
    assert "hand_edit" in result.output
    assert "dkify store reconcile" in result.output, "the remedy travels with the drift"


def test_store_status_no_longer_destroys_the_evidence(project):
    """T058, and the defect that made T057 impossible until it was found.

    `cmd_status` called `ingest_work`, which DELETEd every row and rebuilt from
    tasks.md — forcing the store to agree with the file and making drift undetectable
    by construction. The command whose job is to report a disagreement was destroying
    the evidence before looking at it.
    """
    mark_done(project, "001-x", "T001", actor="nick", source="manual")

    runner.invoke(app, ["store", "status"])

    row = _work_row(project, "001-x", "T001")
    assert row["actor"] == "nick", "status must not rewrite recorded provenance"
    assert row["source"] == "manual"


def test_ingest_backfills_without_overwriting_what_the_run_recorded(project):
    """The default is a gap-filler, which is what makes it safe to call."""
    from dkify.store.work import ingest_work

    mark_done(project, "001-x", "T001", actor="nick", source="manual")
    ingest_work(project)

    row = _work_row(project, "001-x", "T001")
    assert row["tick"] == 1
    assert row["actor"] == "nick"
    assert row["source"] == "manual"


def test_ingest_overwrite_declares_the_file_to_be_the_truth(project):
    """The real repair, and destructive — so it is a flag somebody types."""
    from dkify.store.work import ingest_work

    mark_done(project, "001-x", "T001", actor="nick", source="manual")
    ingest_work(project, overwrite=True)

    row = _work_row(project, "001-x", "T001")
    assert row["actor"] == "ingest"
    assert row["source"] == "reconcile"


def test_the_reconcile_command_requires_an_actor_and_a_reason(project):
    """Optional provenance is provenance that stops being written."""
    assert runner.invoke(
        app, ["store", "reconcile", "001-x", "T001", "--done"]
    ).exit_code != 0

    ok = runner.invoke(app, [
        "store", "reconcile", "001-x", "T001", "--done",
        "--actor", "nick", "--reason", "verified by hand",
    ])
    assert ok.exit_code == 0, ok.output
    assert _work_row(project, "001-x", "T001")["source"] == "reconcile"


# ---------- swarm concurrency ----------

WAVE_TASKS = """# Tasks

## Phase 1 — Parallel

- [ ] T001 [P] First independent file — `src/one.txt`
- [ ] T002 [P] Second independent file — `src/two.txt`
- [ ] T003 [P] Third independent file — `src/three.txt`
- [ ] T004 [P] Fourth independent file — `src/four.txt`
"""


class ConcurrencyProbe:
    """Records how many workers are inside the agent call at the same moment.

    The old wave loop called `implement_task` in a plain `for task_id in wave:` loop, so this
    peaks at 1 no matter what `--max-workers` says — the graph proved four tasks independent
    and the executor ran them one after another anyway.
    """

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self.inflight = 0
        self.peak = 0
        self.calls: list[str] = []

    def __call__(self, agent, command, *, project_root, arguments="", model=None,
                 budget_usd=None, parent_run_id=None, **kwargs):
        import time
        with self._lock:
            self.inflight += 1
            self.peak = max(self.peak, self.inflight)
            self.calls.append(arguments)
        try:
            # Long enough that genuinely parallel lanes overlap and serial ones cannot.
            time.sleep(0.3)
            rel = f"src/{['one','two','three','four'][len(self.calls) - 1]}.txt"
            path = Path(project_root) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("written")
            run = Run(run_id=make_run_id(command, agent), command=command, kind="task",
                      parent_run_id=parent_run_id, agent=agent, started_at=utc_now(),
                      ended_at=utc_now(), outcome="done")
            Ledger(project_root).save(run)
            return _Completed(run=run)
        finally:
            with self._lock:
                self.inflight -= 1


def test_swarm_runs_an_independent_wave_in_parallel(project):
    """A wave is a set the graph PROVED independent. Running it serially wastes that proof.

    `--max-workers` used to cap only the SIZE of a wave; the wave then executed one task at a
    time, so 96 tasks in 33 waves cost the same as 96 sequential tasks plus worktree and
    merge-commit overhead — `swarm` was strictly worse than `implement`.
    """
    from dkify.pipeline.swarm import run_swarm
    (project / ".dk/specs/001-x/tasks.md").write_text(WAVE_TASKS)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "wave tasks"], cwd=project, capture_output=True)
    _gates_committed(project, "true")

    from dkify.graph import build_graph, save_graph
    save_graph(project, build_graph(project))

    probe = ConcurrencyProbe()
    run_swarm(project, agent="claude", feature="001-x", max_workers=4, invoke=probe)

    assert len(probe.calls) == 4, "every task in the wave should have been dispatched"
    assert probe.peak > 1, (
        f"wave ran serially (peak in-flight = {probe.peak}); the graph proved these four "
        "tasks independent and --max-workers was 4"
    )


# ---------- #384: a parallel wave's pipeline files merge ----------

CONTEXT = ".dk/specs/001-x/memory/context.md"
CHANGELOG = ".dk/specs/001-x/memory/changelog.md"
TASKS_MD = ".dk/specs/001-x/tasks.md"
LANE_FILES = {"T001": "src/one.txt", "T002": "src/two.txt", "T003": "src/three.txt"}


class PipelineLane:
    """A lane that does what a real `/dk-implement` agent does in its worktree: writes its
    own file, ticks its own row in tasks.md, and appends a note to the feature's memory.

    Every lane branches from the same tip, so each carries its own copy of tasks.md and
    context.md. DK-OS-v3 Stage 2: the first lane merged, the second conflicted on both.
    `shared` makes every lane also write one undeclared file, differently — a real conflict.
    """

    def __init__(self, shared: str | None = None):
        import threading
        self._lock = threading.Lock()
        self.shared = shared
        self.calls: list[str] = []

    def __call__(self, agent, command, *, project_root, arguments="", model=None,
                 budget_usd=None, parent_run_id=None, **kwargs):
        import time
        task_id = arguments.split()[1]
        with self._lock:
            self.calls.append(task_id)
        time.sleep(0.2)  # overlap the lanes, as the real wave does
        root = Path(project_root)
        writes = {LANE_FILES[task_id]: f"{task_id} work\n"}
        if self.shared:
            writes[self.shared] = f"{task_id} wrote this\n"
        for rel, content in writes.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(content)
        tasks = root / TASKS_MD
        tasks.write_text(tasks.read_text().replace(f"- [ ] {task_id}", f"- [x] {task_id}"))
        for rel, note in ((CONTEXT, f"\n## {task_id} learned\n- {task_id} note\n"),
                          (CHANGELOG, f"\n## {task_id} implemented\n")):
            path = root / rel
            path.write_text(path.read_text() + note)
        run = Run(run_id=make_run_id(command, agent), command=command, kind="task",
                  parent_run_id=parent_run_id, agent=agent, started_at=utc_now(),
                  ended_at=utc_now(), outcome="done")
        Ledger(root).save(run)
        return _Completed(run=run)


def _pipeline_wave(project):
    """Three [P] tasks the graph puts in one wave, with the memory files a feature has."""
    rows = "".join(f"- [ ] {tid} [P] Lane {tid} — `{rel}`\n" for tid, rel in LANE_FILES.items())
    (project / TASKS_MD).write_text("# Tasks\n\n## Phase 1 — Parallel\n\n" + rows)
    for rel, body in ((CONTEXT, "# Feature context\n\n## Important Context\n"),
                      (CHANGELOG, "# Changelog\n")):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text(body)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "wave tasks"], cwd=project, capture_output=True)
    _gates_committed(project, "true")
    from dkify.graph import build_graph, save_graph
    save_graph(project, build_graph(project))
    assert plan_waves(project, feature="001-x", max_workers=4) == [list(LANE_FILES)]


def _head(project, rel):
    return subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=project,
                          capture_output=True, text=True).stdout


def test_a_parallel_wave_that_ticks_and_notes_merges_every_lane(project):
    """#384. Every lane ticks its own row and appends its own note; all three land."""
    from dkify.pipeline.refinement import require_refinement
    from dkify.pipeline.swarm import run_swarm
    from dkify.store.work import detect_drift

    _pipeline_wave(project)
    lane = PipelineLane()
    parent, waves = run_swarm(project, agent="claude", feature="001-x", max_workers=4,
                              invoke=lane)

    assert sorted(lane.calls) == list(LANE_FILES)
    assert waves[0].conflicts == [], waves[0].workers
    assert [w.status for w in waves[0].workers] == ["merged"] * 3, waves[0].workers
    assert Ledger(project).load(parent)["outcome"] == "done"

    tasks = _head(project, TASKS_MD)
    for tid, rel in LANE_FILES.items():
        assert f"- [x] {tid}" in tasks, f"{tid} not ticked on the target branch"
        assert (project / rel).read_text() == f"{tid} work\n"
    context, changelog = _head(project, CONTEXT), _head(project, CHANGELOG)
    for tid in LANE_FILES:
        assert f"- {tid} note" in context, f"{tid}'s context note was lost"
        assert f"## {tid} implemented" in changelog, f"{tid}'s changelog entry was lost"
    assert "<<<<<<<" not in context + changelog + tasks
    assert not subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                              cwd=project, capture_output=True, text=True).stdout.strip()

    # Swarm, not the lane, owns the ticks: no merge commit carries a tasks.md change.
    merges = subprocess.run(["git", "log", "--merges", "--format=%H"], cwd=project,
                            capture_output=True, text=True).stdout.split()
    assert len(merges) == 3
    for sha in merges:
        changed = subprocess.run(["git", "diff", "--name-only", f"{sha}^1", sha],
                                 cwd=project, capture_output=True, text=True).stdout.split()
        assert TASKS_MD not in changed, f"merge {sha[:8]} brought a lane's tasks.md"

    # What `implement status`, drift and the certificate read all agree with the ticks.
    assert pending_tasks(project, "001-x") == []
    assert not [d for d in detect_drift(project, "001-x").tasks if d.task_id in LANE_FILES]
    require_refinement(project, "001-x")  # ticks never void the certificate (#303)


def test_a_real_conflict_between_lanes_still_halts_the_swarm(project):
    """Owning tasks.md and union-merging the notes must not hide a genuine conflict."""
    from dkify.pipeline.swarm import run_swarm

    _pipeline_wave(project)
    parent, waves = run_swarm(project, agent="claude", feature="001-x", max_workers=4,
                              invoke=PipelineLane(shared="src/shared.txt"))

    wave = waves[0]
    assert set(wave.conflicts) == {"src/shared.txt"}, wave.conflicts
    statuses = [w.status for w in wave.workers]
    assert statuses[0] == "merged" and "conflict" in statuses, wave.workers
    assert Ledger(project).load(parent)["outcome"] == "conflict"
    assert not (project / ".git" / "MERGE_HEAD").exists(), "the merge was aborted"
    tasks = _head(project, TASKS_MD)
    assert "- [x] T001" in tasks
    for w in wave.workers:
        if w.status == "conflict":
            assert f"- [ ] {w.task_id}" in tasks, "a conflicted lane is not ticked"


# ---------- #384 fix round 1: gitops.merge(keep_ours=...) directly ----------

OWNED = ".dk/specs/001-x/tasks.md"


def _g(cwd, *args):
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _merge_repo(tmp_path, subdir: str = ""):
    """A repo whose project root is `tmp_path/subdir`, with a `lane` branch off main."""
    top = tmp_path / "repo"
    root = top / subdir if subdir else top
    (root / ".dk/specs/001-x").mkdir(parents=True)
    _g(tmp_path, "init", "-q", "-b", "main", str(top))
    _g(top, "config", "user.name", "T")
    _g(top, "config", "user.email", "t@example.com")
    (root / OWNED).write_text("- [ ] T001 a\n- [ ] T002 b\n")
    (root / "src").mkdir()
    (root / "src/shared.txt").write_text("base\n")
    _g(top, "add", "-A")
    _g(top, "commit", "-qm", "base")
    _g(top, "branch", "lane")
    return top, root


def _state(top):
    return (_g(top, "rev-parse", "HEAD").strip(),
            (top / ".git" / "MERGE_HEAD").exists(),
            _g(top, "status", "--porcelain", "--untracked-files=no").strip())


def _lane_and_main(top, root, lane_edit, main_edit):
    _g(top, "checkout", "-q", "lane")
    lane_edit(root)
    _g(top, "add", "-A")
    _g(top, "commit", "-qm", "lane")
    _g(top, "checkout", "-q", "main")
    main_edit(root)
    _g(top, "add", "-A")
    _g(top, "commit", "-qm", "main")


def _tick(root, tid):
    path = root / OWNED
    path.write_text(path.read_text().replace(f"- [ ] {tid}", f"- [x] {tid}"))


def test_keep_ours_merges_when_a_pre_commit_hook_would_refuse(tmp_path):
    """The old `git merge -m` never ran pre-commit; the keep_ours merge commit must not
    start to, or a project hook would halt every wave with a half-merged tree."""
    top, root = _merge_repo(tmp_path)
    _lane_and_main(top, root,
                   lambda r: (_tick(r, "T001"), (r / "src/one.txt").write_text("x\n")),
                   lambda r: _tick(r, "T002"))
    hook = top / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    ok, detail = gitops.merge(root, "lane", "merge lane", keep_ours=(OWNED,))
    assert ok, detail
    head, merging, dirty = _state(top)
    assert not merging and not dirty
    assert (root / "src/one.txt").exists()
    assert "- [ ] T001" in (root / OWNED).read_text(), "the lane's tick is not merged"


def test_a_failure_after_no_commit_aborts_the_merge(tmp_path, monkeypatch):
    top, root = _merge_repo(tmp_path)
    _lane_and_main(top, root,
                   lambda r: (r / "src/one.txt").write_text("x\n"),
                   lambda r: _tick(r, "T002"))
    before = _state(top)
    real = gitops._git

    def failing(r, *args, **kw):
        if args[:1] == ("commit",):
            raise gitops.GitError("forced commit failure")
        return real(r, *args, **kw)

    monkeypatch.setattr(gitops, "_git", failing)
    ok, detail = gitops.merge(root, "lane", "merge lane", keep_ours=(OWNED,))
    monkeypatch.setattr(gitops, "_git", real)
    assert not ok and "forced commit failure" in detail[0]
    assert _state(top) == before, "HEAD unchanged, no MERGE_HEAD, clean tree"
    assert not (root / "src/one.txt").exists()


def test_keep_ours_works_when_the_project_is_a_subdirectory_of_the_repo(tmp_path):
    top, root = _merge_repo(tmp_path, subdir="app")
    _lane_and_main(top, root,
                   lambda r: (_tick(r, "T001"), (r / "src/one.txt").write_text("x\n")),
                   lambda r: _tick(r, "T002"))
    ok, detail = gitops.merge(root, "lane", "merge lane", keep_ours=(OWNED,))
    assert ok, detail
    assert not _state(top)[1] and not _state(top)[2]
    assert (root / OWNED).read_text() == "- [ ] T001 a\n- [x] T002 b\n"
    assert (root / "src/one.txt").exists()


def test_keep_ours_resolves_a_lane_deleting_the_owned_file(tmp_path):
    """modify/delete: the lane deletes tasks.md while main ticks it. Main's copy stands."""
    top, root = _merge_repo(tmp_path)
    _lane_and_main(top, root,
                   lambda r: ((r / OWNED).unlink(), (r / "src/one.txt").write_text("x\n")),
                   lambda r: _tick(r, "T002"))
    ok, detail = gitops.merge(root, "lane", "merge lane", keep_ours=(OWNED,))
    assert ok, detail
    assert (root / OWNED).read_text() == "- [ ] T001 a\n- [x] T002 b\n"
    assert not _state(top)[1] and not _state(top)[2]


def test_a_real_conflict_beside_the_owned_file_is_reported_and_aborts_cleanly(tmp_path):
    top, root = _merge_repo(tmp_path)
    _lane_and_main(top, root,
                   lambda r: (_tick(r, "T001"), (r / "src/shared.txt").write_text("lane\n")),
                   lambda r: (_tick(r, "T002"), (r / "src/shared.txt").write_text("main\n")))
    before = _state(top)
    ok, conflicted = gitops.merge(root, "lane", "merge lane", keep_ours=(OWNED,))
    assert not ok and conflicted == ["src/shared.txt"]
    gitops.merge_abort(root)  # what run_swarm does with a failed merge
    assert _state(top) == before
    assert (root / "src/shared.txt").read_text() == "main\n"
    assert (root / OWNED).read_text() == "- [ ] T001 a\n- [x] T002 b\n"


# ---------- interactive execution mode ----------

def _open_and_work(project, task_id, writes: dict[str, str]):
    """begin -> caller writes -> verify, the two-phase interactive contract."""
    from dkify.pipeline.interactive import begin_task, verify_task
    opened = begin_task(project, feature="001-x", task_id=task_id)
    for rel, content in writes.items():
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    return opened, verify_task(project, run_id=opened.run_id)


def test_interactive_green_commits_ticks_and_records(project):
    """From the snapshot onwards this IS the headless path, so it must land identically."""
    _gates_committed(project, "true")
    opened, outcome = _open_and_work(project, "T001", {"src/a.txt": "work"})
    assert outcome.status == "done"
    assert outcome.commit_sha
    assert (project / "src/a.txt").read_text() == "work"
    tasks = (project / ".dk/specs/001-x/tasks.md").read_text()
    assert "- [x] T001" in tasks
    record = Ledger(project).load(opened.run_id)
    assert record["outcome"] == "done"
    assert record["result"]["transport"] == "interactive"


def test_interactive_red_rolls_the_work_back(project):
    """THE test for the two-phase design.

    A null invoker that let the caller write first, then captured pre-state, would classify
    the task's own output as pre-existing — protected from the scoped rollback — and leave a
    failed gate reporting red with the work still on disk. `begin` takes the snapshot before
    the caller writes, so the rollback can see the difference.
    """
    _gates_committed(project, "false")
    opened, outcome = _open_and_work(project, "T001", {"src/a.txt": "should not survive"})
    assert outcome.status != "done"
    assert not (project / "src/a.txt").exists(), "failed gate left the work in the tree"
    tasks = (project / ".dk/specs/001-x/tasks.md").read_text()
    assert "- [x] T001" not in tasks, "a failed task must not be ticked"


def test_interactive_rollback_spares_preexisting_untracked(project):
    """The 8.6GB-corpus guard, still intact through the injected snapshot."""
    junk = project / "unrelated" / "big.bin"
    junk.parent.mkdir(parents=True, exist_ok=True)
    junk.write_text("a year of sitting there")
    _gates_committed(project, "false")
    _open_and_work(project, "T001", {"src/a.txt": "no"})
    assert junk.exists(), "rollback deleted a file that predated the task"
    assert junk.read_text() == "a year of sitting there"


def test_interactive_refuses_a_task_outside_the_verified_sequence(project):
    from dkify.pipeline.interactive import begin_task, InteractiveError
    with pytest.raises(InteractiveError, match="not a pending row"):
        begin_task(project, feature="001-x", task_id="T999")


def test_verify_without_begin_says_so(project):
    from dkify.pipeline.interactive import verify_task, InteractiveError
    with pytest.raises(InteractiveError, match="no interactive snapshot"):
        verify_task(project, run_id="dk-implement-never-opened")


def test_interactive_writes_a_readable_run_log_beside_the_spec(project):
    """sqlite stays authoritative; the jsonl is what a human and a PR can actually read."""
    from dkify.pipeline.interactive import runs_log
    _gates_committed(project, "true")
    opened, outcome = _open_and_work(project, "T001", {"src/a.txt": "work"})
    log = runs_log(project, "001-x")
    assert log.is_file(), "no runs.jsonl beside the spec"
    lines = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    assert len(lines) == 1
    rec = lines[0]
    assert rec["task_id"] == "T001"
    assert rec["outcome"] == "done"
    assert rec["transport"] == "interactive"
    assert rec["commit"] == outcome.commit_sha
    assert rec["run_id"] == opened.run_id


def test_interactive_run_log_is_append_only(project):
    """A second task appends; it does not rewrite what the first one recorded."""
    from dkify.pipeline.interactive import runs_log
    _gates_committed(project, "true")
    _open_and_work(project, "T001", {"src/a.txt": "one"})
    _open_and_work(project, "T002", {"src/b.txt": "two"})
    lines = [json.loads(l) for l in runs_log(project, "001-x").read_text().splitlines() if l.strip()]
    assert [r["task_id"] for r in lines] == ["T001", "T002"]


def test_interactive_run_log_records_a_failure_too(project):
    """A rolled-back task must leave a trace; a log that only shows successes is a lie."""
    from dkify.pipeline.interactive import runs_log
    _gates_committed(project, "false")
    _open_and_work(project, "T001", {"src/a.txt": "no"})
    lines = [json.loads(l) for l in runs_log(project, "001-x").read_text().splitlines() if l.strip()]
    assert len(lines) == 1
    assert lines[0]["outcome"] != "done"
    assert lines[0]["commit"] is None


VERIFY_TASKS = """## Phase 1 — Setup

- [ ] T001 [intent:verify] Establish a fact — `notes/finding.md`
"""


def test_interactive_verify_intent_needs_evidence(project):
    """A verify task produces a FINDING, not a change, so the engine demands evidence.

    Headless reads it from the agent's result envelope. Interactive has to be handed it —
    without this, every `[intent:verify]` task is rejected no matter what the caller
    actually established, which is what happened on the first real one (T011).
    """
    from dkify.pipeline.interactive import begin_task, verify_task
    (project / ".dk/specs/001-x/tasks.md").write_text(VERIFY_TASKS)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _gates_committed(project, "true")

    # no evidence -> rejected
    opened = begin_task(project, feature="001-x", task_id="T001")
    (project / "notes").mkdir(parents=True, exist_ok=True)
    (project / "notes/finding.md").write_text("what I found")
    assert verify_task(project, run_id=opened.run_id).status == "rejected"

    # same work, evidence supplied -> done
    opened = begin_task(project, feature="001-x", task_id="T001")
    outcome = verify_task(project, run_id=opened.run_id,
                          artifacts=["notes/finding.md"], note="established the fact")
    assert outcome.status == "done", outcome.detail


# ---------- executor advice ----------

def test_advice_refuses_swarm_for_a_one_task_wave():
    """A worktree, a branch and a merge commit to run one task is overhead with no upside."""
    from dkify.pipeline.advise import advise_waves
    a = advise_waves([["T045"]])[0]
    assert a.executor == "implement"
    assert "one task" in a.reason


def test_advice_picks_swarm_for_a_wide_independent_wave():
    from dkify.pipeline.advise import advise_waves, Rates
    a = advise_waves([["T014", "T016", "T017", "T032"]], rates=Rates())[0]
    assert a.executor == "swarm"
    assert "4 independent tasks" in a.reason


def test_advice_prefers_interactive_when_the_measured_rates_say_so():
    """The crossover is measured, not asserted: 4 x 60s serial beats one 420s swarm round."""
    from dkify.pipeline.advise import advise_waves, Rates
    rates = Rates(headless_s=420, interactive_s=60, headless_n=5, interactive_n=5)
    a = advise_waves([["T1", "T2", "T3", "T4"]], rates=rates, mode="interactive")[0]
    assert a.executor == "interactive"
    # ...and flips back when the tasks are heavy enough that parallelism wins
    rates.interactive_s = 200
    b = advise_waves([["T1", "T2", "T3", "T4"]], rates=rates, mode="interactive")[0]
    assert b.executor == "swarm"


def test_advice_never_picks_interactive_when_unattended():
    """Interactive occupies the calling session; an unattended run cannot use it at all."""
    from dkify.pipeline.advise import advise_waves, Rates
    rates = Rates(headless_s=420, interactive_s=10, headless_n=5, interactive_n=5)
    a = advise_waves([["T1", "T2"]], rates=rates, mode="interactive", unattended=True)[0]
    assert a.executor == "swarm"
    assert "unattended" in a.reason


def test_advice_costs_a_wave_by_its_slowest_member_not_the_sum():
    """Integration waits for the whole wave, so 4 tasks in 4 lanes cost ONE round, not four."""
    from dkify.pipeline.advise import advise_waves, Rates
    rates = Rates(headless_s=100, interactive_n=0, headless_n=5)
    one_round = advise_waves([["A", "B", "C", "D"]], rates=rates, max_workers=4)[0]
    two_rounds = advise_waves([["A", "B", "C", "D", "E"]], rates=rates, max_workers=4)[0]
    assert one_round.est_seconds == 100
    assert two_rounds.est_seconds == 200


def test_measured_rates_ignore_zero_length_spans(project):
    """A zero span is a clock artefact. Counting it drags a median toward instant and makes
    that transport win every comparison it should sometimes lose — which is exactly what a
    bug in the interactive ledger stamp did before it was caught."""
    from dkify.ledger import Ledger, Run, make_run_id, utc_now
    from dkify.pipeline.advise import observed_rates
    ledger = Ledger(project)
    now = utc_now()
    for _ in range(4):
        rid = make_run_id("dk-implement", "claude")
        ledger.save(Run(run_id=rid, command="dk-implement", kind="task", feature="001-x",
                        started_at=now, ended_at=now, outcome="done",
                        result={"transport": "interactive"}))
    rates = observed_rates(project)
    assert rates.interactive_n == 0, "zero-length spans were counted"

    # ...and sub-second spans are the same artefact wearing a decimal point.
    from datetime import timedelta
    for _ in range(4):
        ledger.save(Run(run_id=make_run_id("dk-implement", "claude"), command="dk-implement",
                        kind="task", feature="001-x", outcome="done",
                        started_at=now, ended_at=now + timedelta(milliseconds=3),
                        result={"transport": "interactive"}))
    assert observed_rates(project).interactive_n == 0, "sub-second spans were counted"


def test_advice_does_not_call_a_default_measured():
    """Borrowed authority stops people checking. A default must say it is assumed."""
    from dkify.pipeline.advise import advise_waves, Rates
    a = advise_waves([["T1", "T2"]], rates=Rates(), mode="interactive")[0]
    assert "measured" not in a.reason, a.reason
    assert "assumed" in a.reason
    b = advise_waves([["T1", "T2"]], mode="interactive",
                     rates=Rates(interactive_s=30, interactive_n=9, headless_n=9))[0]
    assert "measured 30s" in b.reason


def test_observed_rates_reads_full_records_not_the_index_summary(project):
    """`index()` carries no timestamps. Reading durations off it silently measures nothing."""
    from dkify.ledger import Ledger, Run, make_run_id, utc_now
    from dkify.pipeline.advise import observed_rates
    from datetime import timedelta
    ledger = Ledger(project)
    start = utc_now()
    for i in range(4):
        ledger.save(Run(run_id=make_run_id("dk-implement", "claude"), command="dk-implement",
                        kind="task", feature="001-x", outcome="done",
                        started_at=start, ended_at=start + timedelta(seconds=30),
                        result={"transport": "interactive"}))
    rates = observed_rates(project)
    assert rates.interactive_n == 4, "full records were not loaded"
    assert rates.interactive_s == 30


def test_implement_run_refuses_the_slow_path_in_interactive_mode(project):
    """`run` is headless. In an interactive project that is the wrong verb, and doing it
    silently makes the cost look like "dkify is slow" rather than a mis-chosen transport."""
    import yaml
    cfg = project / ".dk" / "config.yaml"
    body = yaml.safe_load(cfg.read_text()) or {}
    body["execution"] = {"mode": "interactive"}
    cfg.write_text(yaml.safe_dump(body))
    result = runner.invoke(app, ["implement", "run", "--agent", "claude"], terminal_width=160)
    assert result.exit_code == 2
    assert "dkify implement next" in result.stdout
    # ...and --headless is the documented way through
    forced = runner.invoke(app, ["implement", "run", "--agent", "claude", "--headless"],
                           terminal_width=160)
    assert "implement next" not in forced.stdout


def test_verify_resolves_the_single_open_run_without_an_id(project):
    from dkify.pipeline.interactive import begin_task
    _gates_committed(project, "true")
    opened = begin_task(project, feature="001-x", task_id="T001")
    (project / "src").mkdir(parents=True, exist_ok=True)
    (project / "src/a.txt").write_text("work")
    result = runner.invoke(app, ["implement", "verify"], terminal_width=160)
    assert result.exit_code == 0, result.stdout
    assert "T001" in result.stdout
    assert Ledger(project).load(opened.run_id)["outcome"] == "done"


def test_next_refuses_to_open_a_second_task_while_one_is_open(project):
    from dkify.pipeline.interactive import begin_task
    begin_task(project, feature="001-x", task_id="T001")
    result = runner.invoke(app, ["implement", "next"], terminal_width=160)
    assert result.exit_code == 1
    assert "already open" in result.stdout


def test_abandon_closes_a_run_that_will_never_be_verified(project):
    """`begin` opens; only `verify` closes. A begin called twice — or a session that died —
    otherwise leaves a run `running` forever and `next` refuses to open anything. That is a
    deadlock reachable by a typo, and it happened on a real feature."""
    from dkify.pipeline.interactive import begin_task, open_runs, abandon_task
    opened = begin_task(project, feature="001-x", task_id="T001")
    (project / "src").mkdir(parents=True, exist_ok=True)
    (project / "src/a.txt").write_text("half-finished")
    assert len(open_runs(project)) == 1

    abandon_task(project, opened.run_id, reason="changed my mind")
    assert open_runs(project) == []
    assert Ledger(project).load(opened.run_id)["outcome"] == "abandoned"
    # the tree is NOT touched: deciding the run is over is a different judgement from
    # deciding the work is rubbish
    assert (project / "src/a.txt").read_text() == "half-finished"
    # ...and `next` works again
    assert runner.invoke(app, ["implement", "next"], terminal_width=160).exit_code == 0


def test_verify_on_a_completed_task_explains_itself(project):
    """It used to raise an unhandled RefinementRequired traceback, which said nothing about
    what to do next."""
    from dkify.pipeline.interactive import begin_task
    _gates_committed(project, "true")
    stale = begin_task(project, feature="001-x", task_id="T001")
    # complete T001 through a different run, as an abandoned begin leaves behind
    second = begin_task(project, feature="001-x", task_id="T001")
    (project / "src").mkdir(parents=True, exist_ok=True)
    (project / "src/a.txt").write_text("work")
    runner.invoke(app, ["implement", "verify", "--run", second.run_id], terminal_width=160)

    result = runner.invoke(app, ["implement", "verify", "--run", stale.run_id], terminal_width=160)
    assert result.exit_code == 1
    assert "Traceback" not in result.stdout
    assert "abandon" in result.stdout


# ---------- #230: the runs log is dkify's, not the caller's ----------

def _track_runs_log_dirty(project):
    """The state a real project reaches: the log committed once, then appended to by the
    previous task's `verify` after its commit — so it is dirty when the next `begin` runs."""
    log = project / ".dk/specs/001-x/runs.jsonl"
    log.write_text("")
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "track the runs log"], cwd=project, capture_output=True)
    log.write_text('{"run_id": "previous"}\n')
    return log


def test_a_retried_verify_is_not_blocked_by_dkifys_own_runs_log(project):
    """#230. A rejected verify appends to runs.jsonl; the retry used to see that append as
    pre-existing user work and refuse with a tracked-work conflict naming dkify's own file."""
    from dkify.pipeline.interactive import begin_task, verify_task

    _gates_committed(project, "true")
    log = _track_runs_log_dirty(project)
    opened = begin_task(project, feature="001-x", task_id="T001")

    first = verify_task(project, run_id=opened.run_id)     # nothing written yet
    assert first.status == "rejected"

    (project / "src").mkdir(exist_ok=True)
    (project / "src/a.txt").write_text("work")
    second = verify_task(project, run_id=opened.run_id)

    assert second.status == "done", second.detail
    assert "conflict" not in (second.detail or "")
    assert log.read_text().count("\n") >= 3, "every attempt is still recorded"


def test_a_users_dirty_file_is_still_protected_across_a_retry(project):
    """The fix drops ONE path. A caller's own uncommitted edit, dirty at `begin` and changed
    before `verify`, must still be refused rather than swept into the task's commit."""
    from dkify.pipeline.interactive import begin_task, verify_task

    _gates_committed(project, "true")
    _track_runs_log_dirty(project)
    notes = project / "NOTES.md"
    notes.write_text("committed\n")
    subprocess.run(["git", "add", "NOTES.md"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "notes"], cwd=project, capture_output=True)
    notes.write_text("a human's uncommitted edit\n")

    opened = begin_task(project, feature="001-x", task_id="T001")
    (project / "src").mkdir(exist_ok=True)
    (project / "src/a.txt").write_text("work")
    notes.write_text("edited again mid-task\n")
    outcome = verify_task(project, run_id=opened.run_id)

    assert outcome.status == "failed"
    assert "NOTES.md" in outcome.detail
    assert ".dk/specs/001-x/runs.jsonl" not in outcome.detail


# ---------- #233: which agent an interactive run is recorded against ----------

def _set_agents(project, *agents):
    import yaml
    path = project / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    data["ai"] = list(agents)
    path.write_text(yaml.safe_dump(data))


def test_next_records_the_projects_only_agent_not_claude(project):
    _set_agents(project, "codex")
    result = runner.invoke(app, ["implement", "next", "--feature", "001-x"])
    assert result.exit_code == 0, result.output
    from dkify.pipeline.interactive import open_runs
    assert open_runs(project, "001-x")[0]["agent"] == "codex"


def test_next_refuses_to_guess_between_several_agents(project):
    _set_agents(project, "claude", "codex")
    result = runner.invoke(app, ["implement", "next", "--feature", "001-x"])
    assert result.exit_code == 1
    assert "Cannot tell which agent" in result.output
    from dkify.pipeline.interactive import open_runs
    assert open_runs(project, "001-x") == [], "nothing is opened on a refusal"


def test_an_explicit_agent_wins_and_a_typo_is_refused(project):
    _set_agents(project, "claude", "codex")
    typo = runner.invoke(app, ["implement", "begin", "--task", "T001", "--feature", "001-x",
                               "--agent", "codx"])
    assert typo.exit_code == 1
    assert "Unknown agent" in typo.output

    ok = runner.invoke(app, ["implement", "begin", "--task", "T001", "--feature", "001-x",
                             "--agent", "gemini"])
    assert ok.exit_code == 0, ok.output
    from dkify.pipeline.interactive import open_runs
    assert open_runs(project, "001-x")[0]["agent"] == "gemini"


def test_gates_receive_the_task_context(project, tmp_path_factory):
    """A gate that checks one task (a semantic gate, a scoped linter) needs to know WHICH
    task, which feature, and the revision the task started from. Gates got only PATH and
    DK_VENV, so the only way to find the task was to parse git state."""
    out = tmp_path_factory.mktemp("gate-env") / "env.txt"
    _gates_committed(project, f"env | grep '^DK_' > '{out}'")
    pre_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project,
                             capture_output=True, text=True, check=True).stdout.strip()

    _, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                    invoke=FakeAgent({"src/a.txt": "work\n"}))

    seen = dict(line.split("=", 1) for line in out.read_text().splitlines())
    assert outcomes[0].status == "done"
    assert seen["DK_TASK_ID"] == "T001"
    assert seen["DK_FEATURE"] == "001-x"
    assert seen["DK_PRE_SHA"] == pre_sha
    assert seen["DK_RUN_ID"] == outcomes[0].run_id


# ---------- PR5 final wave: status glyphs on the tick path, and rows behind held rows ----------

def _write_tasks(project, text: str) -> Path:
    path = project / ".dk" / "specs" / "001-x" / "tasks.md"
    path.write_text(text)
    return path


def test_an_in_progress_row_can_be_ticked(project):
    """I1. `pending_tasks` dispatches an unticked `⏳` row, so the tick path must be able
    to tick it — `_TASK_LINE` allowed nothing between `]` and the id, `mark_done` returned
    False, and the next walk dispatched the same task again."""
    path = _write_tasks(project, "- [ ] ⏳ T001 First — `src/a.txt`\n- [ ] T002 Second — `src/b.txt`\n")
    assert [t for t, _ in pending_tasks(project, "001-x")] == ["T001", "T002"]

    assert mark_done(project, "001-x", "T001")

    assert path.read_text() == "- [x] ⏳ T001 First — `src/a.txt`\n- [ ] T002 Second — `src/b.txt`\n"
    assert [t for t, _ in pending_tasks(project, "001-x")] == ["T002"]


def test_a_glyph_with_a_variation_selector_is_ticked_byte_safely(project):
    path = _write_tasks(project, "-  [ ]  ⏸️  T001 (deferred — hw) Held   \n")
    assert mark_done(project, "001-x", "T001"), "an explicit tick of a held row still lands"
    assert path.read_text() == "-  [x]  ⏸️  T001 (deferred — hw) Held   \n"
    assert mark_pending(project, "001-x", "T001")
    assert path.read_text() == "-  [ ]  ⏸️  T001 (deferred — hw) Held   \n"


def test_the_swarm_tick_path_ticks_an_in_progress_row(project):
    from dkify.pipeline.swarm import _tick_merged

    path = _write_tasks(project, "- [ ] ⏳ T001 First — `src/a.txt`\n")
    subprocess.run(["git", "commit", "-qam", "glyph"], cwd=project, capture_output=True)
    before = gitops.head_sha(project)

    _tick_merged(project, "001-x", "T001")

    assert path.read_text().startswith("- [x] ⏳ T001")
    assert gitops.head_sha(project) != before


def test_rows_that_need_a_held_row_are_not_pending_transitively(project):
    """I2. A held row never runs, so what needs it — directly or through another unticked
    row — waits with it; sequential implement dispatched them anyway."""
    _write_tasks(project, (
        "- [ ] ⏸ T005 (deferred — hw) Held — `src/e.txt`\n"
        "- [ ] T006 Free — `src/f.txt`\n"
        "- [x] T007 Done — `src/g.txt`\n"
        "- [ ] T008 [needs:T005] Behind — `src/h.txt`\n"
        "- [ ] T009 [needs:T008] Further behind — `src/i.txt`\n"
        "- [ ] T010 [needs:T007] Ticked dep is satisfied — `src/j.txt`\n"
        "- [ ] T011 Quotes `[needs:T005]` in prose — `src/k.txt`\n"
    ))
    assert [t for t, _ in pending_tasks(project, "001-x")] == ["T006", "T010", "T011"]


def test_a_ticked_held_row_releases_its_dependents(project):
    _write_tasks(project, (
        "- [x] ⏸ T005 Done after all — `src/e.txt`\n"
        "- [ ] T008 [needs:T005] Behind — `src/h.txt`\n"
    ))
    assert [t for t, _ in pending_tasks(project, "001-x")] == ["T008"]


@pytest.mark.parametrize("row, message", [
    ("- [ ] ⏸ T005 (deferred — hw) Held — `src/e.txt`\n", "T005 is deferred (⏸) — un-defer it first"),
    ("- [ ] ⛔ T005 Blocked — `src/e.txt`\n", "T005 is blocked (⛔) — unblock it first"),
])
def test_implement_run_refuses_an_explicit_held_task(project, row, message):
    """M1. `--task T005` on a held row used to be silently dropped (pending_tasks filters
    it), so the run said nothing useful. It refuses and says why."""
    _write_tasks(project, row + "- [ ] T006 Free — `src/f.txt`\n")
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--headless",
                                 "--feature", "001-x", "--task", "T005"])
    assert result.exit_code == 2, result.output
    assert message in " ".join(result.output.split())


def test_implement_run_refuses_an_explicit_task_behind_a_held_row(project):
    _write_tasks(project, (
        "- [ ] ⏸ T005 (deferred — hw) Held — `src/e.txt`\n"
        "- [ ] T008 [needs:T005] Behind — `src/h.txt`\n"
    ))
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--headless",
                                 "--feature", "001-x", "--task", "T008"])
    assert result.exit_code == 2, result.output
    assert "T008 waits on held row(s): T005 ⏸" in " ".join(result.output.split())


# ---------- DK-OS-v3: agent blockers note + engine blocker record, both land ----------

_BLOCKERS_REL = ".dk/specs/001-x/memory/blockers.md"


def _blockers_baseline(project) -> Path:
    _gates(project, "true")
    path = project / _BLOCKERS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Blockers\n- B009 — earlier\n")
    subprocess.run(["git", "add", "-A"], cwd=project, check=True)
    subprocess.run(["git", "commit", "-qm", "blockers baseline"], cwd=project, check=True)
    return path


class _NotingAgent(FakeAgent):
    """Writes its work AND appends its own line to its worktree's blockers.md."""

    def __call__(self, agent, command, *, project_root, **kwargs):
        path = Path(project_root) / _BLOCKERS_REL
        path.write_text(path.read_text() + "- B002–B007 verified\n")
        return super().__call__(agent, command, project_root=project_root, **kwargs)


def test_agent_and_engine_blocker_appends_both_land(project):
    """The live failure: the agent's own blockers.md line rode in its task commit while the
    engine recorded a blocker in MAIN's copy; both appended after B009 and the merge-back
    conflicted, so a green task 'did not land'. The union rule merges both."""
    path = _blockers_baseline(project)
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=_NotingAgent({"src/a.txt": "hello\n"}, blockers=["upstream flake noted"]))
    assert outcomes[0].status == "done", outcomes[0].detail
    text = path.read_text()
    assert "- B002–B007 verified" in text          # the agent's own edit survived
    # The engine's record survived, under a task-scoped id (#358).
    assert "T001-B001 — upstream flake noted" in text
    assert "<<<<<<<" not in text


def test_engine_bookkeeping_stays_out_of_the_task_commit(project):
    """Worktree mode: the engine records blockers in main (#305). The task's own commit
    carries the task's work and its tick, never the engine's blocker record."""
    _blockers_baseline(project)
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "hello\n"}, blockers=["upstream flake noted"]))
    assert outcomes[0].status == "done", outcomes[0].detail
    sha = outcomes[0].commit_sha
    files = subprocess.check_output(
        ["git", "show", "--name-only", "--format=", sha], cwd=project, text=True).split()
    assert "src/a.txt" in files
    assert _BLOCKERS_REL not in files


def test_the_blockers_commit_says_what_it_records(project):
    """It was 'dkify: record 001-x/T001 done' — a blocker line, titled as the task landing."""
    _blockers_baseline(project)
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "hello\n"}, blockers=["upstream flake noted"]))
    subjects = subprocess.check_output(
        ["git", "log", "--format=%s", "-n", "5"], cwd=project, text=True).splitlines()
    assert "dkify: record blockers for 001-x/T001" in subjects
    assert not any(s.startswith("dkify: record 001-x/T001") for s in subjects)


def _deferred_with_commit(project) -> tuple[str, str]:
    """A deferred task with a real diff: committed on its branch, worktree retained."""
    _gates_committed(project, "true")
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "partial\n"}, outcome="deferred",
                         blockers=["B011 external gate"]))
    assert outcomes[0].status == "deferred"
    assert outcomes[0].commit_sha
    return parent_id, outcomes[0].commit_sha


def test_recover_adopt_commit_accepts_a_task_id(project):
    """The recover table lists task ids, so a user passes one: resolve it to that task's
    commit rather than handing `T001` to `git cherry-pick`."""
    parent_id, sha = _deferred_with_commit(project)
    assert not (project / "src/a.txt").exists()
    result = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", "T001"])
    assert result.exit_code == 0, result.output
    assert (project / "src/a.txt").read_text() == "partial\n"
    assert sha[:8] in result.output


def test_recover_adopt_commit_still_accepts_a_sha(project):
    parent_id, sha = _deferred_with_commit(project)
    result = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", sha])
    assert result.exit_code == 0, result.output
    assert (project / "src/a.txt").read_text() == "partial\n"


def test_recover_adopt_commit_bad_value_is_a_clear_error(project):
    parent_id, _sha = _deferred_with_commit(project)
    result = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", "T999"])
    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "pass a task id from the table or a commit sha" in " ".join(result.output.split())


# ---------- #256: deferred work can come back; `recover --discard` really discards ----------


def _task_record(project, task_id: str, outcome: str, *, feature: str = "001-x",
                 at=None) -> str:
    """One `task` ledger row for `task_id`, written the way the engine writes one."""
    when = at or utc_now()
    run_id = make_run_id("dk-implement", "claude")
    Ledger(project).save(Run(
        run_id=run_id, command="dk-implement", kind="task", agent="claude",
        feature=feature, task_id=task_id, outcome=outcome,
        started_at=when, ended_at=when,
    ), export=False)
    return run_id


def _in_order(project, task_id: str, *outcomes: str) -> None:
    """Rows for `task_id`, one per outcome, each a second after the last."""
    from datetime import timedelta
    start = utc_now()
    for i, outcome in enumerate(outcomes):
        _task_record(project, task_id, outcome, at=start + timedelta(seconds=i))


@pytest.mark.parametrize("history, landed", [
    (("done",), True),
    (("deferred",), True),
    (("blocked",), True),
    (("done", "discarded"), False),
    (("deferred", "discarded"), False),
    (("deferred", "done"), True),
    (("discarded", "deferred"), True),
    # dkd's `record_retained` writes `interrupted` for a preserved worktree (#324).
    (("deferred", "interrupted"), False),
    (("done", "gate_failed"), False),
    # #252: a `--keep-going` skip is never landed, and a later landing still wins.
    (("dependency_unmet",), False),
    (("deferred", "dependency_unmet"), False),
    (("dependency_unmet", "done"), True),
])
def test_the_landed_filter_reads_the_latest_outcome(project, history, landed):
    """#256. The filter matched ANY row, so a `done` later discarded stayed landed forever.
    The latest record is the task's state."""
    from dkify.pipeline.implement import landed_task_ids

    _in_order(project, "T002", *history)
    assert ("T002" in landed_task_ids(project, "001-x")) is landed


def test_an_outcome_this_version_does_not_know_reads_as_not_landed(project):
    """A newer engine may write an outcome an older reader has never heard of. It must read
    as "not landed", never raise (see #300 for the version-skew risk)."""
    from dkify.pipeline.implement import landed_task_ids, latest_task_outcomes
    from dkify.store.runs import upsert_payload

    _task_record(project, "T002", "deferred")
    upsert_payload(project, {
        "run_id": "2099-01-01T00-00-00Z-dk-implement-ffffffffffff", "command": "dk-implement",
        "kind": "task", "feature": "001-x", "task_id": "T002",
        "outcome": "some_future_outcome",
        "started_at": "2099-01-01T00:00:00+00:00", "ended_at": "2099-01-01T00:00:00+00:00",
    }, source="test")
    assert latest_task_outcomes(project, "001-x")["T002"] == "some_future_outcome"
    assert "T002" not in landed_task_ids(project, "001-x")


def test_a_plain_resume_still_skips_deferred_and_blocked_tasks(project):
    """G5 is kept: deferring was the agent's decision, so a plain resume does not undo it."""
    _gates(project, "true")
    _task_record(project, "T001", "deferred")
    _task_record(project, "T002", "blocked")
    agent = FakeAgent(writes={"src/z.txt": "should not run\n"})
    skipped: list[str] = []
    implement_feature(project, agent="claude", feature="001-x", invoke=agent, skipped=skipped)
    assert agent.calls == []
    assert sorted(skipped) == ["T001", "T002"]


def test_rerun_reattempts_a_deferred_task_and_records_that_the_operator_asked(project):
    """#256 Expected 2. `rerun` re-attempts a named deferred task, and the ledger says the
    operator asked for it — on the batch and on the task's own record."""
    _gates(project, "true")
    _task_record(project, "T001", "deferred")
    agent = FakeAgent(writes={"src/a.txt": "now it lands\n"})
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], rerun=["T001"], invoke=agent,
    )
    assert len(agent.calls) == 1, "the named deferred task was not re-attempted"
    assert [o.status for o in outcomes] == ["done"]

    ledger = Ledger(project)
    requested = (ledger.load(parent_id) or {})["result"]["rerun"]
    assert [r["task_id"] for r in requested] == ["T001"]
    assert requested[0]["previous_outcome"] == "deferred"
    assert requested[0]["actor"]
    task = ledger.load(outcomes[0].run_id) or {}
    assert task["result"]["rerun"]["previous_outcome"] == "deferred"

    from dkify.pipeline.implement import landed_task_ids, latest_task_outcomes
    assert latest_task_outcomes(project, "001-x")["T001"] == "done"
    assert "T001" in landed_task_ids(project, "001-x")


def test_rerun_does_not_reopen_landed_work(project):
    """Re-running a task that is `done` is out of scope: `rerun` re-attempts deferred and
    blocked tasks only, and a done task is still skipped."""
    _gates(project, "true")
    _task_record(project, "T001", "done")
    agent = FakeAgent(writes={"src/a.txt": "again\n"})
    skipped: list[str] = []
    implement_feature(project, agent="claude", feature="001-x", only=["T001"], rerun=["T001"],
                      invoke=agent, skipped=skipped)
    assert agent.calls == []
    assert skipped == ["T001"]


def _captured_run(monkeypatch):
    received: list[dict] = []
    monkeypatch.setattr(
        "dkify.implement_cli.implement_feature",
        lambda *a, **kw: received.append(kw) or ("parent", []),
    )
    return received


@pytest.mark.parametrize("outcome", ["deferred", "blocked"])
def test_naming_a_deferred_task_refuses_and_names_the_flag(project, monkeypatch, outcome):
    """#256/#268. `--task T011` on a deferred task used to be skipped with a dim aside.
    Now it refuses, says why, and names `--rerun`. Nothing is dispatched."""
    _task_record(project, "T002", outcome)
    received = _captured_run(monkeypatch)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--task", "T002"])
    assert result.exit_code == 2, result.output
    text = " ".join(result.output.split())
    assert "T002" in text and outcome in text and "--rerun" in text
    assert received == []


def test_rerun_passes_the_named_tasks_to_the_engine(project, monkeypatch):
    _task_record(project, "T001", "done")  # T002 needs T001 (#335)
    _task_record(project, "T002", "deferred")
    received = _captured_run(monkeypatch)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude",
                                 "--task", "T002", "--rerun"])
    assert result.exit_code == 0, result.output
    assert received and received[0]["rerun"] == ["T002"]
    assert received[0]["only"] == ["T002"]


def test_rerun_without_a_named_task_is_refused(project, monkeypatch):
    """A plain resume never re-opens deferrals (G5); `--rerun` needs the tasks named."""
    received = _captured_run(monkeypatch)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--rerun"])
    assert result.exit_code == 2
    assert "--task" in result.output
    assert received == []


def test_naming_a_landed_task_warns_visibly(project, monkeypatch):
    """A `done` task named with `--task` is still skipped — re-running landed work is out
    of scope — but the skip is a warning now, not a dim aside."""
    _task_record(project, "T002", "done")
    _captured_run(monkeypatch)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--task", "T002"])
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert "warning" in text.lower()
    assert "T002" in text and "already landed" in text


def test_recover_discard_records_the_discard_and_the_task_is_pending_again(project):
    """#256 Expected 1. `recover --discard` removed the worktree and the branch but left the
    ledger saying `deferred`, so the task counted as landed with no code on the branch and
    no way back. It now appends a `discarded` record with actor and reason."""
    from dkify.pipeline.implement import landed_task_ids, latest_task_outcomes

    parent_id, _sha = _deferred_with_commit(project)
    assert "T001" in landed_task_ids(project, "001-x")
    before = Ledger(project).load(
        next(r["run_id"] for r in Ledger(project).children(parent_id)
             if r.get("task_id") == "T001")) or {}
    worktree, branch = Path(before["worktree"]), before["result"]["recovery"]["branch"]

    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001",
                                 "--reason", "the gate will never open"])
    assert result.exit_code == 0, result.output

    assert not worktree.exists()
    assert not subprocess.run(["git", "branch", "--list", branch], cwd=project,
                              capture_output=True, text=True).stdout.strip()
    assert latest_task_outcomes(project, "001-x")["T001"] == "discarded"
    assert "T001" not in landed_task_ids(project, "001-x")
    row = [r for r in Ledger(project).index()
           if r.get("task_id") == "T001" and r.get("outcome") == "discarded"]
    assert len(row) == 1
    record = Ledger(project).load(row[0]["run_id"]) or {}
    discard = record["result"]["discard"]
    assert discard["actor"] and discard["reason"] == "the gate will never open"
    assert discard["previous_outcome"] == "deferred"
    assert discard["branch"] == branch

    # ...and a plain resume now runs it.
    agent = FakeAgent(writes={"src/a.txt": "done properly\n"})
    skipped: list[str] = []
    implement_feature(project, agent="claude", feature="001-x", only=["T001"], invoke=agent,
                      skipped=skipped)
    assert skipped == [] and len(agent.calls) == 1


def test_recover_discard_without_a_reason_still_records_one(project):
    parent_id, _sha = _deferred_with_commit(project)
    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert result.exit_code == 0, result.output
    row = [r for r in Ledger(project).index() if r.get("outcome") == "discarded"]
    record = Ledger(project).load(row[0]["run_id"]) or {}
    assert record["result"]["discard"]["reason"]


def test_a_discard_is_not_recorded_as_an_error(project):
    """A deliberate operator action is not a failure: the reason lives in the result, and
    the store logs no error event for it."""
    from dkify.store.runs import error_rows

    parent_id, _sha = _deferred_with_commit(project)
    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001",
                                 "--reason", "not needed"])
    assert result.exit_code == 0, result.output
    row = [r for r in Ledger(project).index() if r.get("outcome") == "discarded"][0]
    record = Ledger(project).load(row["run_id"]) or {}
    assert not record.get("error")
    assert record["result"]["discard"]["reason"] == "not needed"
    assert not [e for e in error_rows(project) if e.get("run_id") == row["run_id"]]


def _retained(project, parent_id: str) -> tuple[Path, str]:
    record = Ledger(project).load(
        next(r["run_id"] for r in Ledger(project).children(parent_id)
             if r.get("task_id") == "T001")) or {}
    return Path(record["worktree"]), record["result"]["recovery"]["branch"]


def _discarded_rows(project) -> list[dict]:
    return [r for r in Ledger(project).index() if r.get("outcome") == "discarded"]


def test_a_discard_whose_work_is_already_gone_still_records_it(project):
    """#256 review. The reporter's worktree and branch were removed by the old `--discard`,
    which wrote no ledger row. Re-running it must not fail on the missing branch: work that
    is already gone counts as removed, and the `discarded` row is written."""
    parent_id, _sha = _deferred_with_commit(project)
    worktree, branch = _retained(project, parent_id)
    gitops.worktree_remove(project, worktree, force=True)
    gitops.branch_delete(project, branch)

    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert result.exit_code == 0, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "already" in result.output
    assert len(_discarded_rows(project)) == 1


def test_a_discard_that_cannot_remove_the_work_records_nothing_and_can_be_retried(project):
    """A locked worktree survives `git worktree remove --force` (once), and its branch
    cannot be deleted while it is checked out there. The discard must say what is left and
    how to clear it, exit 1 without a traceback, and write no row. After unlocking, the
    same command succeeds."""
    parent_id, _sha = _deferred_with_commit(project)
    worktree, branch = _retained(project, parent_id)
    subprocess.run(["git", "worktree", "lock", str(worktree)], cwd=project, check=True,
                   capture_output=True)

    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert result.exit_code == 1, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    text = " ".join(result.output.split())
    assert str(worktree.name) in text and "git worktree unlock" in text
    assert worktree.exists()
    assert _discarded_rows(project) == []

    subprocess.run(["git", "worktree", "unlock", str(worktree)], cwd=project, check=True,
                   capture_output=True)
    retry = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert retry.exit_code == 0, retry.output
    assert not worktree.exists()
    assert not subprocess.run(["git", "branch", "--list", branch], cwd=project,
                              capture_output=True, text=True).stdout.strip()
    assert len(_discarded_rows(project)) == 1


def test_status_and_the_landed_filter_agree(project):
    """#256 Expected 3. `implement status` counted a deferred-but-unticked task as pending
    while the run skipped it as landed. Both now read one function."""
    from dkify.pipeline.implement import runnable_tasks

    _task_record(project, "T002", "deferred")
    runnable, held = runnable_tasks(project, "001-x", pending_tasks(project, "001-x"))
    assert [tid for tid, _ in runnable] == ["T001"]
    assert held == {"T002": "deferred"}

    result = runner.invoke(app, ["implement", "status"])
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert "1 pending task(s)" in text
    assert "T002" in text and "deferred" in text and "--rerun" in text

    _task_record(project, "T002", "discarded")
    text = " ".join(runner.invoke(app, ["implement", "status"]).output.split())
    assert "2 pending task(s)" in text


def test_discarding_an_old_runs_work_does_not_reopen_a_task_that_moved_on(project):
    """PR #331 review (Bugbot). Latest-wins makes a discard the task's state, so discarding
    an OLD run's retained worktree after the task was re-run and landed would re-open it
    and a plain run would do the work again. The old worktree is still cleaned up, but the
    ledger is only moved when this run's record is still the task's latest."""
    from datetime import timedelta

    from dkify.pipeline.implement import landed_task_ids, latest_task_outcomes

    parent_id, _sha = _deferred_with_commit(project)
    worktree, branch = _retained(project, parent_id)
    _task_record(project, "T001", "done", at=utc_now() + timedelta(seconds=5))

    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert result.exit_code == 0, result.output
    assert not worktree.exists()
    assert _discarded_rows(project) == []
    assert latest_task_outcomes(project, "001-x")["T001"] == "done"
    assert "T001" in landed_task_ids(project, "001-x")
    assert "newer" in " ".join(result.output.split())


# ---------- #259: a rollback saves the attempt first, so recover can bring it back ----------


def _task_row(project, parent_id: str, task_id: str = "T001") -> dict:
    return Ledger(project).load(
        next(r["run_id"] for r in Ledger(project).children(parent_id)
             if r.get("task_id") == task_id)) or {}


def _git_out(project, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=project, capture_output=True, text=True,
                          check=True).stdout


def _gate_failed_with_work(project) -> tuple[str, dict]:
    """T001 writes real work (a new file, untracked until saved), then its gate fails."""
    _gates_committed(project, "false")
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "work the gate did not like\n"}))
    assert outcomes[0].status == "gate_failed", outcomes[0].detail
    return parent_id, _task_row(project, parent_id)


def test_a_gate_failure_saves_the_attempt_before_rolling_it_back(project):
    """#259. The gate failed for an environment reason, the scoped rollback deleted the
    implementation, and `recover` had nothing to adopt. The attempt is now committed to a
    ref first, and the ledger record says where."""
    parent_id, record = _gate_failed_with_work(project)
    recovery = record["result"]["recovery"]
    sha, ref = recovery["commit"], recovery["ref"]
    assert ref == f"refs/dkify/attempts/{record['run_id']}/T001"
    assert _git_out(project, "rev-parse", ref).strip() == sha
    assert _git_out(project, "show", f"{sha}:src/a.txt") == "work the gate did not like\n"
    # Pipeline state is not part of the attempt, and the branch/worktree are still named.
    files = _git_out(project, "show", "--name-only", "--format=", sha).split()
    assert files == ["src/a.txt"]
    assert recovery["branch"] and recovery["worktree"] == record["worktree"]
    # The main-tree guarantee is unchanged, and so is the rolled-back worktree.
    assert not (project / "src/a.txt").exists()
    assert not (Path(record["worktree"]) / "src/a.txt").exists()
    assert "- [ ] T001" in (project / ".dk/specs/001-x/tasks.md").read_text()


def test_the_saved_attempt_is_authored_by_the_pipeline_not_the_local_user(project):
    """#260 territory: the engine's own commits carry the pipeline identity."""
    _parent_id, record = _gate_failed_with_work(project)
    sha = record["result"]["recovery"]["commit"]
    who = _git_out(project, "show", "-s", "--format=%an <%ae>|%cn <%ce>|%B", sha)
    author, committer, body = who.split("|", 2)
    assert author == "Dkify by Data Kinetic <dkify@datakinetic.com>"
    assert committer == author
    assert f"Run-Id: {record['run_id']}" in body
    assert "Buy the ticket. Take the ride." in body


def test_recover_lists_and_adopts_a_gate_failed_attempt(project):
    """End to end: the gate fails, the work is saved, recover adopts it, the file is back."""
    parent_id, record = _gate_failed_with_work(project)
    sha = record["result"]["recovery"]["commit"]
    listing = runner.invoke(app, ["implement", "recover", parent_id])
    assert listing.exit_code == 0, listing.output
    text = " ".join(listing.output.split())
    assert "T001" in text and "gate_failed" in text and sha[:8] in text

    adopt = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", "T001"])
    assert adopt.exit_code == 0, adopt.output
    assert (project / "src/a.txt").read_text() == "work the gate did not like\n"
    assert sha[:8] in adopt.output


def test_an_agent_failure_saves_its_attempt_too(project):
    """Every outcome that rolls back saves first, not only gate_failed."""
    _gates_committed(project, "true")
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "half\n"}, outcome="model_error"))
    assert outcomes[0].status == "failed"
    record = _task_row(project, parent_id)
    sha = record["result"]["recovery"]["commit"]
    assert _git_out(project, "show", f"{sha}:src/a.txt") == "half\n"
    assert not (project / "src/a.txt").exists()


def test_an_attempt_that_changed_nothing_is_not_committed(project):
    """No empty commit, no ref; the record says there was nothing to save."""
    _gates_committed(project, "true")
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({}, outcome="model_error"))
    assert outcomes[0].status == "failed"
    record = _task_row(project, parent_id)
    recovery = record["result"]["recovery"]
    assert recovery["commit"] is None and recovery.get("ref") is None
    assert "nothing to save" in recovery["note"]
    assert not _git_out(project, "for-each-ref", "refs/dkify/attempts/").strip()


def test_a_save_that_fails_leaves_the_work_in_place(project, monkeypatch):
    """Saving comes first because the rollback destroys the only copy. When the save
    fails, the rollback does not run: the work stays in the retained tree."""
    def boom(*_a, **_kw):
        raise gitops.GitError("disk full")
    monkeypatch.setattr(gitops, "save_attempt", boom)
    parent_id, record = _gate_failed_with_work(project)
    assert "ATTEMPT NOT SAVED" in record["error"]
    assert "disk full" in record["result"]["recovery"]["error"]
    assert (Path(record["worktree"]) / "src/a.txt").exists()
    assert not (project / "src/a.txt").exists()


def test_discard_removes_the_saved_attempt_and_a_retry_is_safe(project):
    parent_id, record = _gate_failed_with_work(project)
    ref = record["result"]["recovery"]["ref"]
    result = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert result.exit_code == 0, result.output
    assert subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=project,
                          capture_output=True).returncode != 0
    assert not Path(record["worktree"]).exists()
    assert len(_discarded_rows(project)) == 1

    retry = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert retry.exit_code == 0, retry.output
    assert "already discarded" in " ".join(retry.output.split())
    assert len(_discarded_rows(project)) == 1


def test_interactive_gate_failure_saves_to_a_ref_before_the_scoped_rollback(project):
    """The in-place path (no worktree): the main tree is rolled back as before, and the
    work is on a ref that `recover <run>` can adopt from."""
    _gates_committed(project, "false")
    opened, outcome = _open_and_work(project, "T001", {"src/a.txt": "in place\n"})
    assert outcome.status == "gate_failed"
    assert not (project / "src/a.txt").exists()
    record = Ledger(project).load(opened.run_id) or {}
    recovery = record["result"]["recovery"]
    assert _git_out(project, "show", f"{recovery['commit']}:src/a.txt") == "in place\n"

    listing = runner.invoke(app, ["implement", "recover", opened.run_id])
    assert listing.exit_code == 0, listing.output
    assert recovery["commit"][:8] in listing.output
    adopt = runner.invoke(app, ["implement", "recover", opened.run_id, "--adopt-commit", "T001"])
    assert adopt.exit_code == 0, adopt.output
    assert (project / "src/a.txt").read_text() == "in place\n"


def test_interactive_discard_removes_the_saved_ref(project):
    _gates_committed(project, "false")
    opened, _outcome = _open_and_work(project, "T001", {"src/a.txt": "in place\n"})
    ref = (Ledger(project).load(opened.run_id) or {})["result"]["recovery"]["ref"]
    result = runner.invoke(app, ["implement", "recover", opened.run_id, "--discard", "T001"])
    assert result.exit_code == 0, result.output
    assert subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=project,
                          capture_output=True).returncode != 0
    assert len(_discarded_rows(project)) == 1
    retry = runner.invoke(app, ["implement", "recover", opened.run_id, "--discard", "T001"])
    assert retry.exit_code == 0, retry.output
    assert len(_discarded_rows(project)) == 1


def test_a_swarm_worker_that_fails_gates_can_be_adopted_by_its_run_id(project):
    """The swarm runs the same engine, so its gate-failed worker's attempt is saved too,
    and `recover <worker run id>` adopts it."""
    outcomes = _swarm_run(project, "false", writes={"src/a.txt": "hello\n"})
    worker = outcomes[0].workers[0]
    assert "gate_failed" in worker.detail
    assert not (project / "src/a.txt").exists()
    adopt = runner.invoke(app, ["implement", "recover", worker.run_id, "--adopt-commit", "T001"])
    assert adopt.exit_code == 0, adopt.output
    assert (project / "src/a.txt").read_text() == "hello\n"


# ---------- #259 fix round 1: the save follows D022, and discarded work is not offered ----------


def _rollback_config(project, **block) -> None:
    from dkify.config import read_config, write_config
    cfg = read_config(project)
    cfg["rollback"] = block
    write_config(project, cfg)
    subprocess.run(["git", "add", "-A"], cwd=project, check=True)
    subprocess.run(["git", "commit", "-qm", "rollback config"], cwd=project, check=True)


def test_save_attempt_takes_more_paths_than_fit_on_a_command_line(project):
    """25,000 paths on argv raised `OSError: Argument list too long`. They go on stdin."""
    base = gitops.head_sha(project)
    many = project / "many"
    many.mkdir()
    stem = "p" * 90
    paths = []
    for i in range(25_000):
        (many / f"{stem}{i:05d}").write_text("x")
        paths.append(f"many/{stem}{i:05d}")
    sha = gitops.save_attempt(project, base, "refs/dkify/attempts/test/T001", "save\n",
                              identity=("Dkify by Data Kinetic", "dkify@datakinetic.com"),
                              paths=paths)
    assert sha
    listed = _git_out(project, "ls-tree", "-r", "--name-only", sha, "many/").split()
    assert len(listed) == 25_000


def test_an_os_error_while_saving_is_recorded_not_raised(project, monkeypatch):
    """The engine caught only GitError: an OSError crashed it with no ledger row."""
    def boom(*_a, **_kw):
        raise OSError(7, "Argument list too long")
    monkeypatch.setattr(gitops, "save_attempt", boom)
    parent_id, record = _gate_failed_with_work(project)
    assert "ATTEMPT NOT SAVED" in record["error"]
    assert "Argument list too long" in record["result"]["recovery"]["error"]
    assert (Path(record["worktree"]) / "src/a.txt").exists()


def test_protected_paths_are_never_part_of_the_saved_attempt(project):
    """A multi-GB `_data/` corpus must not be copied into `.git/objects` and pinned by a ref."""
    _rollback_config(project, protected_paths=["_data/"])
    _gates_committed(project, "false")
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "work\n", "_data/corpus.bin": "big\n"}))
    assert outcomes[0].status == "gate_failed"
    sha = _task_row(project, parent_id)["result"]["recovery"]["commit"]
    assert _git_out(project, "show", "--name-only", "--format=", sha).split() == ["src/a.txt"]


def test_a_rollback_over_the_limits_saves_nothing_and_leaves_the_tree(project):
    """D022 decides once for both: a rollback that would refuse does not save either."""
    _rollback_config(project, max_files=1)
    _gates_committed(project, "false")
    parent_id, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent({"src/a.txt": "1\n", "src/b.txt": "2\n", "src/c.txt": "3\n"}))
    assert outcomes[0].status == "gate_failed"
    record = _task_row(project, parent_id)
    assert "ROLLBACK REFUSED" in record["error"]
    recovery = record["result"]["recovery"]
    assert recovery["commit"] is None and recovery["ref"] is None
    assert "refused" in recovery["note"]
    assert not _git_out(project, "for-each-ref", "refs/dkify/attempts/").strip()
    assert (Path(record["worktree"]) / "src/c.txt").exists()


def test_discarded_work_is_not_listed_or_adopted_and_a_retry_is_quiet(project):
    parent_id, _record = _gate_failed_with_work(project)
    assert runner.invoke(app, ["implement", "recover", parent_id,
                               "--discard", "T001"]).exit_code == 0

    listing = runner.invoke(app, ["implement", "recover", parent_id])
    assert listing.exit_code == 0, listing.output
    assert "T001" not in listing.output

    adopt = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", "T001"])
    assert adopt.exit_code == 1, adopt.output
    assert "discarded" in " ".join(adopt.output.split())
    assert not (project / "src/a.txt").exists()

    retry = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert retry.exit_code == 0, retry.output
    text = " ".join(retry.output.split())
    assert "already discarded" in text
    assert "retained work" not in text and "newer ledger record" not in text


def test_a_swarm_worker_discard_moves_task_state(project):
    """#427 round 6: a lane's `worker` record decides its task's state (latest wins), so
    discarding the lane's retained work records the discard and the task is pending."""
    from dkify.pipeline.implement import latest_task_outcomes

    outcomes = _swarm_run(project, "false", writes={"src/a.txt": "hello\n"})
    worker = outcomes[0].workers[0]
    assert latest_task_outcomes(project, "001-x")["T001"] == "gate_failed"
    result = runner.invoke(app, ["implement", "recover", worker.run_id, "--discard", "T001"])
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert "newer ledger record" not in text
    assert "the ledger now reads it as pending" in text
    assert latest_task_outcomes(project, "001-x")["T001"] == "discarded"


def test_recover_finds_a_saved_attempt_a_vendored_dkd_dropped_from_the_record(project):
    """An older dkd overwrote `result.recovery` with branch/worktree only, orphaning the
    ref. `recover` looks the ref up by run id instead."""
    from dkify.store.runs import upsert_payload

    parent_id, record = _gate_failed_with_work(project)
    sha = record["result"]["recovery"]["commit"]
    record["result"]["recovery"] = {"branch": record["result"]["recovery"]["branch"],
                                    "worktree": record["worktree"]}
    upsert_payload(project, record, source="test")

    listing = runner.invoke(app, ["implement", "recover", parent_id])
    assert sha[:8] in listing.output, listing.output
    adopt = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", "T001"])
    assert adopt.exit_code == 0, adopt.output
    assert (project / "src/a.txt").read_text() == "work the gate did not like\n"


def test_work_whose_branch_survives_its_worktree_is_still_offered(project):
    """#259 re-review. A deferred task's worktree can go (`git worktree remove`, a cleared
    `.dk/runs/`) while its branch — which holds the commit — stays. That work still exists:
    recover lists it and `--adopt-commit <task>` adopts it."""
    parent_id, sha = _deferred_with_commit(project)
    worktree, branch = _retained(project, parent_id)
    subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=project, check=True)
    assert gitops.branch_exists(project, branch)

    listing = runner.invoke(app, ["implement", "recover", parent_id])
    assert listing.exit_code == 0, listing.output
    assert "T001" in listing.output

    result = runner.invoke(app, ["implement", "recover", parent_id, "--adopt-commit", "T001"])
    assert result.exit_code == 0, result.output
    assert "adopted commit" in result.output


def test_retrying_the_discard_of_an_older_runs_work_says_it_is_already_discarded(project):
    """#259 re-review. Discarding an older run's leftovers after the task landed leaves the
    ledger alone; retrying it must say it was already discarded, not claim a second
    discard."""
    from datetime import timedelta

    parent_id, _sha = _deferred_with_commit(project)
    _task_record(project, "T001", "done", at=utc_now() + timedelta(seconds=5))
    first = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert first.exit_code == 0, first.output

    again = runner.invoke(app, ["implement", "recover", parent_id, "--discard", "T001"])
    assert again.exit_code == 0, again.output
    text = " ".join(again.output.split())
    assert "already discarded" in text
    assert "retained work" not in text


# ---------- #252: --keep-going never launches a task on top of an unlanded dependency ----------

DEP_TASKS = """## Phase 1 — Setup

- [ ] T001 First — `src/a.txt`
- [ ] T002 [needs:T001] Second — `src/b.txt`
- [ ] T003 Independent — `src/c.txt`
- [ ] T004 [needs:T002] Fourth — `src/d.txt`
"""

_DEP_OUTPUTS = {"T001": "src/a.txt", "T002": "src/b.txt", "T003": "src/c.txt",
                "T004": "src/d.txt", "T005": "src/e.txt"}


class _PerTaskAgent(FakeAgent):
    """Writes each task's declared output; `fail` maps a task id to the outcome it reports."""

    def __init__(self, fail: dict[str, str] | None = None):
        super().__init__()
        self.fail = fail or {}
        self.launched: list[str] = []

    def __call__(self, agent, command, *, project_root, arguments="", **kwargs):
        task_id = arguments.split()[1]
        self.launched.append(task_id)
        self.writes = {_DEP_OUTPUTS[task_id]: f"{task_id}\n"}
        self.outcome = self.fail.get(task_id, "done")
        return super().__call__(agent, command, project_root=project_root,
                                arguments=arguments, **kwargs)


def _dep_project(project, text: str = DEP_TASKS) -> None:
    from dkify.pipeline.refinement import certify_refinement

    _write_tasks(project, text)
    certify_refinement(project, "001-x", adopted=True)
    _gates(project, "true")
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "dependency tasks"], cwd=project, capture_output=True)


def _by_task(outcomes) -> dict:
    return {o.task_id: o for o in outcomes}


def test_keep_going_does_not_launch_a_task_whose_dependency_failed_in_this_batch(project):
    """#252. T002 needs T001; with --keep-going it ran on a HEAD without T001's work. It is
    now skipped with a reason naming T001, T004 (which needs T002) is skipped transitively,
    and T003, independent of the failure, still runs."""
    _dep_project(project)
    agent = _PerTaskAgent(fail={"T001": "model_error"})
    _parent, outcomes = implement_feature(
        project, agent="claude", feature="001-x", invoke=agent, stop_on_failure=False)

    assert agent.launched == ["T001", "T003"]
    got = _by_task(outcomes)
    assert [o.task_id for o in outcomes] == ["T001", "T002", "T003", "T004"]
    assert got["T001"].status == "failed"
    assert got["T002"].status == "dependency_unmet"
    # The batch knows why T001 failed; the reason says so rather than a generic "failed".
    assert got["T002"].detail == "waiting on T001 (model_error)"
    assert got["T002"].waiting_on == [("T001", "model_error")]
    assert got["T003"].status == "done"
    assert got["T004"].status == "dependency_unmet"
    assert "T001 (model_error)" in got["T004"].detail and "T002" in got["T004"].detail
    assert got["T002"].run_id and got["T002"].commit_sha is None
    # Never launched, so nothing was branched for it.
    assert not (project / ".dk" / "runs" / _parent / "worktrees" / "T002").exists()


def test_a_dependency_skip_is_recorded_as_not_landed_and_not_a_failure(project):
    """The skip is a ledger record (latest-wins reads it), it is NOT landed — so #256's
    "counted as landed forever" cannot recur — and it is not an error either."""
    from dkify.pipeline.implement import (
        DEPENDENCY_UNMET, HELD_OUTCOMES, LANDED_OUTCOMES, landed_task_ids,
        latest_task_outcomes,
    )

    _dep_project(project)
    parent, outcomes = implement_feature(
        project, agent="claude", feature="001-x",
        invoke=_PerTaskAgent(fail={"T001": "reviewer_rejected"}), stop_on_failure=False)

    assert DEPENDENCY_UNMET == "dependency_unmet"
    assert DEPENDENCY_UNMET not in LANDED_OUTCOMES and DEPENDENCY_UNMET not in HELD_OUTCOMES
    latest = latest_task_outcomes(project, "001-x")
    assert latest["T002"] == latest["T004"] == "dependency_unmet"
    assert not {"T002", "T004"} & landed_task_ids(project, "001-x")

    record = Ledger(project).load(_by_task(outcomes)["T002"].run_id) or {}
    assert record["kind"] == "task" and record["parent_run_id"] == parent
    assert not record.get("error")
    waiting = record["result"]["dependency_unmet"]["waiting_on"]
    assert waiting == [{"task_id": "T001", "outcome": "reviewer_rejected"}]
    # The store logs an error event only for error outcomes; a skip is not one.
    assert "- [ ] T002" in (project / ".dk/specs/001-x/tasks.md").read_text()


def test_a_plain_resume_picks_up_a_skipped_task_once_its_dependency_lands(project):
    _dep_project(project)
    implement_feature(project, agent="claude", feature="001-x",
                      invoke=_PerTaskAgent(fail={"T001": "model_error"}), stop_on_failure=False)

    agent = _PerTaskAgent()
    _parent, outcomes = implement_feature(project, agent="claude", feature="001-x", invoke=agent)
    assert agent.launched == ["T001", "T002", "T004"]
    assert all(o.status == "done" for o in outcomes)


def test_a_dependency_that_never_landed_before_this_batch_is_named(project):
    """The dependency need not fail in this batch: `--task T002 --keep-going` while T001's
    latest record is `reviewer_rejected` (or it has none) must not launch T002 either."""
    _dep_project(project)
    agent = _PerTaskAgent()
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T002"],
                                     invoke=agent, stop_on_failure=False)
    assert agent.launched == []
    assert outcomes[0].detail == "waiting on T001 (not landed)"

    _task_record(project, "T001", "reviewer_rejected")
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T002"],
                                     invoke=agent, stop_on_failure=False)
    assert agent.launched == []
    assert outcomes[0].detail == "waiting on T001 (reviewer_rejected)"


def test_a_deferred_dependency_is_not_landed_for_its_dependents(project):
    """A deferral counts as landed for the task itself (a plain run skips it), but its
    work did not land, so what needs it waits. `--rerun` brings the dependency back and,
    once it lands in the same batch, the dependent runs."""
    _dep_project(project)
    _task_record(project, "T001", "deferred")
    agent = _PerTaskAgent()
    waiting: dict = {}
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                     only=["T001", "T002"], invoke=agent, stop_on_failure=False,
                                     waiting=waiting)
    assert agent.launched == []
    # Waiting, not attempted and not recorded (#427 re-review).
    assert outcomes == []
    assert waiting == {"T002": [("T001", "deferred")]}

    _p, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                     only=["T001", "T002"], rerun=["T001"], invoke=agent,
                                     stop_on_failure=False)
    assert agent.launched == ["T001", "T002"]
    assert [o.status for o in outcomes] == ["done", "done"]


def test_a_ticked_dependency_with_no_task_record_is_landed(project):
    """Swarm ticks what it merges and writes `worker` records, and older projects ticked by
    hand: a ticked row is landed work whatever the ledger's `task` records say."""
    _dep_project(project, DEP_TASKS.replace("- [ ] T001", "- [x] T001"))
    _task_record(project, "T001", "gate_failed")  # an earlier failed attempt, then landed
    agent = _PerTaskAgent()
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T002"],
                                     invoke=agent, stop_on_failure=False)
    assert agent.launched == ["T002"]
    assert outcomes[0].status == "done"


def test_a_dependency_quoted_in_backticks_or_unknown_is_not_a_dependency(project):
    """The graph's reading of `[needs:]`, not a new regex: a quoted marker is prose, and an
    id that is not a task is the graph's diagnostic, not a reason to hold work forever."""
    _dep_project(project, "- [ ] T001 First — `src/a.txt`\n"
                          "- [ ] T005 Documents `[needs:T001]` [needs:T099] — `src/e.txt`\n")
    agent = _PerTaskAgent(fail={"T001": "model_error"})
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                     invoke=agent, stop_on_failure=False)
    assert agent.launched == ["T001", "T005"]


def test_without_keep_going_the_run_still_stops_at_the_first_failure(project):
    _dep_project(project)
    agent = _PerTaskAgent(fail={"T001": "model_error"})
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", invoke=agent)
    assert agent.launched == ["T001"]
    assert [o.status for o in outcomes] == ["failed"]
    assert "dependency_unmet" not in {r.get("outcome") for r in Ledger(project).index()}


def test_recover_does_not_offer_a_task_that_was_never_launched(project):
    """A skip retains nothing: `recover` does not list it, `--adopt-commit` says it was
    never launched, and discarding the failed dependency leaves the skip pending."""
    from dkify.pipeline.implement import latest_task_outcomes

    _dep_project(project)
    _gates_committed(project, "true")
    parent, outcomes = implement_feature(
        project, agent="claude", feature="001-x",
        invoke=_PerTaskAgent(fail={"T001": "deferred"}), stop_on_failure=False)
    assert _by_task(outcomes)["T002"].status == "dependency_unmet"

    listing = runner.invoke(app, ["implement", "recover", parent])
    assert listing.exit_code == 0, listing.output
    assert "T002" not in listing.output and "T004" not in listing.output

    adopt = runner.invoke(app, ["implement", "recover", parent, "--adopt-commit", "T002"])
    assert adopt.exit_code == 1
    assert "never launched" in " ".join(adopt.output.split())

    discard = runner.invoke(app, ["implement", "recover", parent, "--discard", "T002"])
    assert discard.exit_code == 1

    discard = runner.invoke(app, ["implement", "recover", parent, "--discard", "T001"])
    assert discard.exit_code == 0, discard.output
    latest = latest_task_outcomes(project, "001-x")
    assert latest["T001"] == "discarded" and latest["T002"] == "dependency_unmet"


def _skipped_batch(monkeypatch, dep_outcome: str) -> None:
    from dkify.pipeline.implement import TaskOutcome

    monkeypatch.setattr(
        "dkify.implement_cli.implement_feature",
        lambda *a, **kw: ("parent", [
            TaskOutcome("T001", "r1", dep_outcome, detail="nope"),
            TaskOutcome("T002", "r2", "dependency_unmet",
                        detail=f"waiting on T001 ({dep_outcome})",
                        waiting_on=[("T001", dep_outcome)]),
            TaskOutcome("T003", "r3", "done", commit_sha="abc12345"),
            TaskOutcome("T004", "r4", "dependency_unmet",
                        detail=f"waiting on T001 ({dep_outcome}), T002 (dependency_unmet)",
                        waiting_on=[("T001", dep_outcome), ("T002", "dependency_unmet")]),
        ]))


def test_the_summary_lists_skipped_tasks_with_reasons_and_the_resume_command(project, monkeypatch):
    _skipped_batch(monkeypatch, "reviewer_rejected")
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--keep-going",
                                 "--stage", "--allow-self-review"])
    assert result.exit_code == 1, result.output
    text = " ".join(result.output.split())
    assert "2 task(s) not launched" in text
    assert "T002 waiting on T001 (reviewer_rejected)" in text
    assert "Retry order: T001, then T002, T004" in text
    # Fix round 1: on its own line and never wrapped, so it survives copy-paste at 80
    # columns, and it keeps the flags the original run needs.
    command = ("dkify implement run --agent claude --feature 001-x --stage "
               "--allow-self-review --keep-going")
    assert command in result.output.splitlines()
    assert "--rerun" not in text


@pytest.mark.parametrize("held", ["deferred", "blocked"])
def test_a_held_dependency_is_named_with_rerun_before_the_resume(project, monkeypatch, held):
    """A plain resume never re-attempts a deferred or blocked task (G5), so "once T001
    lands, resume" would wait forever. The summary names `--task T001 --rerun` first."""
    _skipped_batch(monkeypatch, held)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--keep-going"])
    assert result.exit_code == 1, result.output
    lines = result.output.splitlines()
    rerun = "dkify implement run --agent claude --feature 001-x --task T001 --rerun"
    resume = "dkify implement run --agent claude --feature 001-x --keep-going"
    assert rerun in lines and resume in lines
    assert lines.index(rerun) < lines.index(resume)


def test_a_landed_dependency_satisfies_its_dependents_whatever_it_needs(project):
    """Fix round 1. T002 landed (before this fix, or by `--task` without --keep-going)
    although T001 is deferred. T002's work is on HEAD, so T003, which needs only T002, runs:
    the walk stops at a landed node."""
    _dep_project(project, "- [ ] T001 First — `src/a.txt`\n"
                          "- [ ] T002 [needs:T001] Second — `src/b.txt`\n"
                          "- [ ] T003 [needs:T002] Third — `src/c.txt`\n")
    _task_record(project, "T001", "deferred")
    _task_record(project, "T002", "done")
    agent = _PerTaskAgent()
    _p, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T003"],
                                     invoke=agent, stop_on_failure=False)
    assert agent.launched == ["T003"]
    assert [o.status for o in outcomes] == ["done"]


def test_swarm_keeps_new_agents_refused_when_a_second_ctrl_c_aborts_the_lane_drain(
    project, monkeypatch
):
    """#349 (Bugbot): a second Ctrl-C that aborts the lane pool's shutdown-wait must not
    lift the start-block while lanes may still be queued or escalating."""
    import concurrent.futures as cf

    from dkify.pipeline import swarm as swarm_mod
    from dkify.runtime import agent_process

    released: list[int] = []
    monkeypatch.setattr(agent_process, "release", lambda: released.append(1))
    monkeypatch.setattr(agent_process, "terminate_all", lambda *a, **k: None)

    class _AbortedDrain(cf.ThreadPoolExecutor):
        def shutdown(self, wait=True, **kw):
            super().shutdown(wait=True, **kw)
            raise KeyboardInterrupt

    monkeypatch.setattr(swarm_mod, "ThreadPoolExecutor", _AbortedDrain)
    # A wave of four independent tasks, so the lanes really run in a pool (a single task
    # runs without one).
    (project / ".dk/specs/001-x/tasks.md").write_text(WAVE_TASKS)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "wave tasks"], cwd=project, capture_output=True)
    _gates_committed(project, "true")
    from dkify.graph import build_graph, save_graph
    save_graph(project, build_graph(project))

    with pytest.raises(KeyboardInterrupt):
        swarm_mod.run_swarm(project, agent="claude", feature="001-x", max_workers=4,
                            invoke=ConcurrencyProbe())
    assert released == []


# ---------- #260: every engine commit carries the attribution author and trailer ----------

def test_task_deferred_and_merge_commits_carry_the_attribution_trailer(project):
    """#260. The task commit and the deferred commit had the Dkify author but no trailer,
    and `dkify: merge …` was authored by the local git user with no trailer at all. Every
    commit the engine makes now ends with `attribution.trailer()` and names
    `attribution.identity()` as its author. Subjects are `<id>: <description>`, without the
    repeated id or markers, cut at a word boundary."""
    from dkify import attribution

    _gates(project, "true")
    tasks = project / ".dk/specs/001-x/tasks.md"
    long_row = ("- [ ] T001 [US1] [US3] Implement `adopt_feature()` and its helpers so "
                "that every adoptable directory is found — `src/a.txt`")
    tasks.write_text(TASKS.replace("- [ ] T001 First thing — `src/a.txt`", long_row))
    subprocess.run(["git", "commit", "-qam", "long row"], cwd=project, capture_output=True)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "recertify"], cwd=project, capture_output=True)

    implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                      invoke=FakeAgent(writes={"src/a.txt": "a\n"}))
    implement_feature(project, agent="claude", feature="001-x", only=["T002"],
                      invoke=FakeAgent(writes={"src/b.txt": "half\n"}, outcome="deferred"))

    def log(fmt: str, *extra: str) -> list[str]:
        # --all: a deferred commit stays on its retained task branch; only `done` merges.
        out = subprocess.run(["git", "log", "--all", f"--format={fmt}%x00", *extra], cwd=project,
                             capture_output=True, text=True, check=True).stdout
        return [e.strip("\n") for e in out.split("\0") if e.strip()]

    identity = attribution.identity(project)
    trailer = attribution.trailer(project)
    subjects = log("%s")
    task_subject = next(s for s in subjects if s.startswith("T001:"))
    deferred_subject = next(s for s in subjects if s.startswith("T002:"))
    merge_subject = next(s for s in subjects if s.startswith("dkify: merge"))
    assert task_subject.startswith("T001: Implement `adopt_feature()`")
    assert "[US1]" not in task_subject and "T001: T001" not in task_subject
    assert len(task_subject) <= 72 and not task_subject.endswith("adoptab")
    assert deferred_subject.endswith("(deferred)") and len(deferred_subject) <= 72
    for subject in (task_subject, deferred_subject, merge_subject):
        body = next(b for b in log("%an <%ae>%n%B") if subject in b)
        assert body.splitlines()[0] == identity, subject
        assert body.rstrip().endswith(trailer), subject


# ---------- #358: blocker ids are unique across a wave's lanes ----------

class BlockerLane(PipelineLane):
    """Each lane reports its OWN "B002", with a different meaning, and an id-less note —
    what T003 and T004 did in DK-OS-v3 Stage 0."""

    MEANING = {"T001": "candyman access (Resolved)",
               "T002": "verbatim-vendored Python vs gates",
               "T003": "fixture drift"}

    def __call__(self, agent, command, *, project_root, arguments="", **kwargs):
        completed = super().__call__(agent, command, project_root=project_root,
                                     arguments=arguments, **kwargs)
        task_id = arguments.split()[1]
        completed.run.blockers = [f"B002 {self.MEANING[task_id]}", f"{task_id} follow-up note"]
        Ledger(Path(project_root)).save(completed.run)
        return completed


def test_parallel_lanes_never_share_a_blocker_id(project):
    """#358. Three lanes in one wave each report `B002` with a different meaning, plus an
    id-less note. Numbering per file kept the first lane's B002 and dropped the rest as
    "already present"; the ids are now task-scoped (`T002-B002`), so every meaning lands
    in blockers.md, each id-less note gets its own id, and nothing collides."""
    from dkify.pipeline.swarm import run_swarm

    _pipeline_wave(project)
    parent, waves = run_swarm(project, agent="claude", feature="001-x", max_workers=4,
                              invoke=BlockerLane())
    assert [w.status for w in waves[0].workers] == ["merged"] * 3, waves[0].workers

    text = (project / ".dk/specs/001-x/memory/blockers.md").read_text()
    for tid, meaning in BlockerLane.MEANING.items():
        assert f"- {tid}-B002 {meaning}" in text, text
        assert f"- {tid}-B001 — {tid} follow-up note" in text, text
    ids = [line.split()[1] for line in text.splitlines() if line.startswith("- T")]
    assert len(ids) == len(set(ids)) == 6, text

    # Idempotent per (task, id): recording the same notes again adds nothing.
    from dkify.pipeline.implement import record_blockers
    assert record_blockers(project, "001-x", ["B002 fixture drift"], "T003") == 0


def test_task_scoped_blocker_lines_survive_a_union_merge(project):
    """#358, the merge half. Two lanes writing blockers.md in their own worktrees, each
    with its own B002: `merge=union` keeps both lines because the task prefix makes them
    different lines — not one id with one meaning."""
    from dkify.pipeline.implement import record_blockers

    memory = project / ".dk/specs/001-x/memory/blockers.md"
    memory.parent.mkdir(parents=True, exist_ok=True)
    memory.write_text("# Blockers\n")
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "blockers"], cwd=project, capture_output=True)
    for tid, note in (("T003", "B002 candyman access (Resolved)"),
                      ("T004", "B002 verbatim-vendored Python vs gates")):
        subprocess.run(["git", "branch", f"lane-{tid}"], cwd=project, check=True)
        wt = project.parent / f"wt-{tid}"
        subprocess.run(["git", "worktree", "add", "-q", str(wt), f"lane-{tid}"],
                       cwd=project, check=True)
        record_blockers(wt, "001-x", [note], tid)
        subprocess.run(["git", "commit", "-qam", f"{tid} blocker"], cwd=wt, check=True)
    for tid in ("T003", "T004"):
        ok, conflicts = gitops.merge(project, f"lane-{tid}", f"merge {tid}")
        assert ok, conflicts
    text = memory.read_text()
    assert "- T003-B002 candyman access (Resolved)" in text
    assert "- T004-B002 verbatim-vendored Python vs gates" in text


# ---------- #362: swarm prints the run ids recover needs, and recover takes a swarm id ----------

class FailingLane(PipelineLane):
    """T002's agent fails for a model reason; the other lanes land."""

    def __call__(self, agent, command, *, project_root, arguments="", **kwargs):
        completed = super().__call__(agent, command, project_root=project_root,
                                     arguments=arguments, **kwargs)
        if arguments.split()[1] == "T002":
            completed.run.outcome = "model_error"
            completed.run.error = "scripted failure"
            Ledger(Path(project_root)).save(completed.run)
        return completed


def test_swarm_summary_names_the_run_ids_and_recover_accepts_the_swarm_id(project, monkeypatch):
    """#362. `dkify implement recover <swarm-run-id>` said "No implement run", and the swarm
    table never printed the lane's implement run id that recover did accept. The table now
    prints each lane's run id and the swarm id, and recover resolves the swarm id to its
    lanes: it lists the failed lane and can discard it."""
    import functools
    from dkify.pipeline import swarm as swarm_mod

    _pipeline_wave(project)
    monkeypatch.setattr("dkify.implement_cli.run_swarm",
                        functools.partial(swarm_mod.run_swarm, invoke=FailingLane()))
    result = runner.invoke(app, ["swarm", "run", "--agent", "claude", "--feature", "001-x"])
    assert result.exit_code == 1, result.output

    swarm = next(r for r in Ledger(project).index() if r.get("command") == "dk-swarm")
    lanes = {r["task_id"]: r["run_id"] for r in Ledger(project).index()
             if r.get("kind") == "worker"}
    lines = [line.strip() for line in result.output.splitlines()]
    # Whole ids on lines of their own, whatever the terminal width.
    assert f"swarm run: {swarm['run_id']}" in lines, result.output
    for tid, run_id in lanes.items():
        assert f"{tid} run: {run_id}" in lines, result.output
    assert f"Retained work: dkify implement recover {swarm['run_id']}" in lines
    lane = {"run_id": lanes["T002"]}

    listed = runner.invoke(app, ["implement", "recover", swarm["run_id"]],
                           env={"COLUMNS": "400"})
    assert listed.exit_code == 0, listed.output
    assert "T002" in listed.output and "model_error" in listed.output

    worktree = Path(Ledger(project).load(lane["run_id"])["worktree"])
    assert worktree.exists()
    gone = runner.invoke(app, ["implement", "recover", swarm["run_id"], "--discard", "T002"])
    assert gone.exit_code == 0, gone.output
    assert not worktree.exists()


# ---------- #335: a named task whose dependency has not landed is not launched ----------

@pytest.mark.parametrize("dep_state, remedy", [
    (None, "dkify implement run --task T001"),
    ("reviewer_rejected", "dkify implement run --task T001"),
    ("deferred", "dkify implement run --task T001 --rerun"),
])
def test_naming_a_task_whose_dependency_has_not_landed_refuses(project, monkeypatch,
                                                                dep_state, remedy):
    """#335. `dkify implement run --task T002` launched T002 while T001, which it needs,
    had not landed: the #252 guard ran only under --keep-going. It now refuses before any
    dispatch, names the dependency and why, and prints what to run instead."""
    if dep_state:
        _task_record(project, "T001", dep_state)
    received = _captured_run(monkeypatch)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--task", "T002"],
                           env={"COLUMNS": "200"})
    assert result.exit_code == 2, result.output
    text = " ".join(result.output.split())
    assert f"T002 needs T001 ({dep_state or 'not landed'})" in text, text
    assert remedy in text
    assert "--task T001 --task T002" in text
    assert received == []


def test_naming_a_task_with_its_dependency_or_after_it_landed_runs(project, monkeypatch):
    """Naming the dependency in the same command is fine (the batch runs it first), and so
    is a dependency whose latest record is `done` or whose row is ticked."""
    received = _captured_run(monkeypatch)
    both = runner.invoke(app, ["implement", "run", "--agent", "claude",
                               "--task", "T001", "--task", "T002"])
    assert both.exit_code == 0, both.output
    _task_record(project, "T001", "done")
    alone = runner.invoke(app, ["implement", "run", "--agent", "claude", "--task", "T002"])
    assert alone.exit_code == 0, alone.output
    assert [r["only"] for r in received] == [["T001", "T002"], ["T002"]]


def test_the_engine_does_not_launch_a_named_task_on_an_unlanded_dependency(project):
    """The engine enforces it too, without --keep-going, for any caller: T002 gets a
    `dependency_unmet` record and its agent never runs."""
    agent = FakeAgent(writes={"src/b.txt": "b\n"})
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                       only=["T002"], invoke=agent)
    assert agent.calls == []
    assert [(o.task_id, o.status, o.detail) for o in outcomes] == [
        ("T002", "dependency_unmet", "waiting on T001 (not landed)")]


def test_a_plain_run_does_not_launch_a_task_behind_a_deferred_dependency(project):
    """A plain resume skips the deferred T001 (G5) and used to launch T002 on top of the
    missing work. T002 now waits: not launched, not recorded, reported."""
    _task_record(project, "T001", "deferred")
    agent = FakeAgent(writes={"src/b.txt": "b\n"})
    waiting: dict = {}
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", invoke=agent,
                                       waiting=waiting)
    assert agent.calls == []
    assert outcomes == [] and waiting == {"T002": [("T001", "deferred")]}


# ---------- #267: a wrapped row's declared outputs are enforced ----------

def test_a_wrapped_rows_declared_output_is_enforced(project):
    """#267 (09-24). The engine passed the check a row's FIRST line only, so a row whose
    declaration clause wrapped declared nothing and any diff satisfied it. A task that
    wrote something else is now rejected for not touching what its row declares."""
    tasks = project / ".dk/specs/001-x/tasks.md"
    tasks.write_text(TASKS.replace(
        "- [ ] T001 First thing — `src/a.txt`",
        "- [ ] T001 First thing, described at enough length that the formatter wrapped\n"
        "  the declaration clause onto the next line — `src/a.txt`"))
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _gates_committed(project, "true")

    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                       invoke=FakeAgent(writes={"src/elsewhere.txt": "x\n"}))
    assert outcomes[0].status == "rejected", outcomes[0].detail
    assert "declared output(s) not touched: src/a.txt" in outcomes[0].detail

    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                       invoke=FakeAgent(writes={"src/a.txt": "a\n"}))
    assert outcomes[0].status == "done", outcomes[0].detail


# ---------- #427 review: recover lists only what is recoverable, and adoption lands ----------

def test_recover_swarm_lists_only_unmerged_lanes_and_refuses_a_merged_one(project, monkeypatch):
    """`recover <swarm-id>` listed merged lanes (dead worktree paths), and `--adopt-commit`
    on a merged lane left the repository mid-cherry-pick."""
    import functools
    from dkify.pipeline import swarm as swarm_mod

    _pipeline_wave(project)
    monkeypatch.setattr("dkify.implement_cli.run_swarm",
                        functools.partial(swarm_mod.run_swarm, invoke=FailingLane()))
    runner.invoke(app, ["swarm", "run", "--agent", "claude", "--feature", "001-x"])
    swarm = next(r for r in Ledger(project).index() if r.get("command") == "dk-swarm")

    listed = runner.invoke(app, ["implement", "recover", swarm["run_id"]],
                           env={"COLUMNS": "300"})
    assert listed.exit_code == 0, listed.output
    rows = [line for line in listed.output.splitlines() if " T00" in line]
    assert [r.split()[1] for r in rows] == ["T002"], listed.output

    adopt = runner.invoke(app, ["implement", "recover", swarm["run_id"], "--adopt-commit", "T001"])
    assert adopt.exit_code == 1
    assert "already landed" in adopt.output
    assert not (project / ".git" / "CHERRY_PICK_HEAD").exists()


def test_a_failed_cherry_pick_is_aborted(project):
    sha = gitops.head_sha(project)
    (project / "clash.txt").write_text("one\n")
    gitops.commit(project, "one", author="T <t@e>")
    theirs = gitops.head_sha(project)
    subprocess.run(["git", "reset", "-q", "--hard", sha], cwd=project, check=True)
    (project / "clash.txt").write_text("two\n")
    gitops.commit(project, "two", author="T <t@e>")
    with pytest.raises(gitops.GitError, match="aborted"):
        gitops.cherry_pick(project, theirs)
    assert not (project / ".git" / "CHERRY_PICK_HEAD").exists()
    assert (project / "clash.txt").read_text() == "two\n"


def test_adopting_a_dependency_records_it_as_landed(project):
    """#335 escape: `recover --adopt-commit` wrote no ledger record or tick, so an adopted
    T001 stayed "not landed" and `--task T002` was refused forever."""
    from dkify.pipeline.implement import latest_task_outcomes

    _gates(project, "false")
    parent, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                         invoke=FakeAgent(writes={"src/a.txt": "a\n"}))
    assert outcomes[0].status == "gate_failed"
    refused = runner.invoke(app, ["implement", "run", "--agent", "claude", "--task", "T002"],
                            env={"COLUMNS": "300"})
    assert refused.exit_code == 2 and "--adopt-commit" in refused.output

    _gates(project, "true")
    subprocess.run(["git", "commit", "-qam", "gates"], cwd=project, capture_output=True)
    adopted = runner.invoke(app, ["implement", "recover", parent, "--adopt-commit", "T001"])
    assert adopted.exit_code == 0, adopted.output
    assert latest_task_outcomes(project, "001-x")["T001"] == "done"
    assert "- [x] T001" in (project / ".dk/specs/001-x/tasks.md").read_text()
    from dkify.pipeline.implement import named_task_unmet
    assert named_task_unmet(project, "001-x", "T002") == []


def test_blocker_references_and_lowercase_are_not_rewritten(project):
    """#427 review. "still blocked by B001" became a new `T005-B001`, and "Python 3 b2"
    became "T006-b2". Only a note's OWN leading id is scoped; a reference to a recorded
    blocker is kept verbatim, once, with no new id."""
    from dkify.pipeline.implement import record_blockers

    path = project / ".dk/specs/001-x/memory/blockers.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Blockers\n\n## B001 — legacy creds (2026-09-01)\n**Status**: Active\n")
    assert record_blockers(project, "001-x", ["still blocked by B001 (legacy creds)"], "T005") == 1
    assert record_blockers(project, "001-x", ["still blocked by B001 (legacy creds)"], "T005") == 0
    assert record_blockers(project, "001-x", ["Python 3 b2 build fails"], "T006") == 1
    # The same legacy blocker, repeated (same id, same text), is that blocker.
    assert record_blockers(project, "001-x", ["B001 — legacy creds (2026-09-01)"], "T007") == 0
    text = path.read_text()
    assert "- still blocked by B001 (legacy creds)" in text
    assert "T005-B001" not in text
    assert "- T006-B001 — Python 3 b2 build fails" in text and "T006-b2" not in text


def test_a_subject_keeps_markdown_link_text():
    from dkify.pipeline.implement import commit_subject

    subject = commit_subject("T001", "- [ ] T001 Wire [the webhook](http://x/y) and `arr[0]` — `src/a.py`")
    assert subject == "T001: Wire the webhook and `arr[0]`"


def test_a_bare_reference_resolves_to_the_tasks_scoped_blocker(project):
    """#427 re-review. After `B001 creds` was stored as `T004-B001`, "still blocked by
    B001" from T004 became a NEW blocker `T004-B002`. Inside T004's scope a bare `B001`
    names `T004-B001` when that exists, so it is a reference: kept once, no new id."""
    from dkify.pipeline.implement import record_blockers

    path = project / ".dk/specs/001-x/memory/blockers.md"
    ids: list[str] = []
    assert record_blockers(project, "001-x", ["B001 creds missing"], "T004", ids) == 1
    assert ids == ["T004-B001"]
    ids = []
    assert record_blockers(project, "001-x", ["still blocked by B001"], "T004", ids) == 1
    assert ids == ["T004-B001"]
    assert record_blockers(project, "001-x", ["still blocked by B001"], "T004") == 0
    # The reference was written scoped, so the scoped spelling is the same line (round 3).
    assert record_blockers(project, "001-x", ["still blocked by T004-B001"], "T004") == 0
    text = path.read_text()
    assert "T004-B002" not in text
    assert text.count("- T004-B001 creds missing") == 1


def test_the_deferred_record_names_only_ids_blockers_md_holds(project):
    """Bugbot Low on 491217b. The deferred error prefixed every `B###` with the task id,
    so a reference to a legacy `B001` was quoted as `T001-B001` — an id blockers.md never
    held. The record quotes the ids `record_blockers` recorded or resolved."""
    path = project / ".dk/specs/001-x/memory/blockers.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Blockers\n\n## B001 — legacy creds\n")
    _gates_committed(project, "true")
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(outcome="deferred",
                         blockers=["still blocked by B001", "B007 webhook switchover"]))
    assert outcomes[0].status == "deferred"
    text = path.read_text()
    assert outcomes[0].detail.startswith("deferred — B001, T001-B007;")
    for blocker_id in ("B001", "T001-B007"):
        assert blocker_id in text
    assert "T001-B001" not in text


# ---------- #427 re-review round 3: a reference never costs a blocker ----------

def _blockers(project):
    return project / ".dk/specs/001-x/memory/blockers.md"


def test_repeating_a_reference_resolves_to_the_scoped_id(project):
    """Repro 1. "still blocked by B001" was written verbatim, its bare `B001` then counted
    as a defined blocker, and repeating the reference resolved to `B001`, not T004-B001."""
    from dkify.pipeline.implement import record_blockers

    record_blockers(project, "001-x", ["B001 creds missing"], "T004")
    for _ in range(2):
        ids: list[str] = []
        record_blockers(project, "001-x", ["still blocked by B001"], "T004", ids)
        assert ids == ["T004-B001"]
    text = _blockers(project).read_text()
    assert text.count("- still blocked by T004-B001") == 1
    assert "by B001" not in text


def test_a_new_blocker_is_not_dropped_because_its_number_appears_elsewhere(project):
    """Repro 2. After T004's reference line put a bare `B001` in the file, T005's own new
    "B001 disk full on runner" was taken for an existing legacy blocker and dropped — the
    agent's note is the only copy. It is recorded as T005-B001."""
    from dkify.pipeline.implement import record_blockers

    record_blockers(project, "001-x", ["B001 creds missing"], "T004")
    record_blockers(project, "001-x", ["still blocked by B001"], "T004")
    ids: list[str] = []
    assert record_blockers(project, "001-x", ["B001 disk full on runner"], "T005", ids) == 1
    assert ids == ["T005-B001"]
    assert "- T005-B001 disk full on runner" in _blockers(project).read_text()


def test_a_legacy_bare_definition_still_counts_as_existing(project):
    from dkify.pipeline.implement import record_blockers

    path = _blockers(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Blockers\n\n- B001 — legacy creds\n")
    ids: list[str] = []
    assert record_blockers(project, "001-x", ["still blocked by B001"], "T004", ids) == 1
    assert ids == ["B001"]
    assert record_blockers(project, "001-x", ["B001 — legacy creds"], "T004") == 0
    assert record_blockers(project, "001-x", ["B001 something else entirely"], "T006") == 1
    text = path.read_text()
    assert "- still blocked by B001" in text and "- T006-B001 something else entirely" in text


def test_a_mention_in_prose_defines_no_blocker(project):
    """A bare number in someone else's prose never makes another scope's blocker a repeat."""
    from dkify.pipeline.implement import record_blockers

    path = _blockers(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Blockers\n\n- see B003 in the old tracker, not here\n")
    ids: list[str] = []
    assert record_blockers(project, "001-x", ["B003 flaky DNS"], "T008", ids) == 1
    assert ids == ["T008-B003"]


# ---------- #435: a partial declared-output change lands with a recorded warning ----------

PARTIAL_TASKS = """## Phase 1 — Setup

- [ ] T088 Wire the optional variable — `src/config.ts`, `test/support/env.ts`
"""


def _partial_project(project, row: str = PARTIAL_TASKS) -> None:
    (project / ".dk/specs/001-x/tasks.md").write_text(row)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _gates_committed(project, "true")


def test_a_row_touching_one_of_two_declared_outputs_lands_with_a_warning(project, monkeypatch):
    """#435, the T088/T107 shape. `test/support/env.ts` needed no change (the variable is
    optional), the gate is green, so the row lands. The unchanged output is recorded on the
    run and shown by `implement run` and `implement status`."""
    import functools

    _partial_project(project)
    monkeypatch.setattr("dkify.implement_cli.implement_feature", functools.partial(
        implement_feature, invoke=FakeAgent(writes={"src/config.ts": "export {}\n"})))
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--feature", "001-x",
                                 "--headless"], env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    warning = "T088 landed; declared but unchanged: test/support/env.ts"
    assert f"warning: {warning}" in result.output

    rows = [r for r in Ledger(project).index() if r.get("task_id") == "T088"]
    assert [r.get("outcome") for r in rows] == ["done"]
    record = Ledger(project).load(rows[0]["run_id"]) or {}
    assert record["result"]["untouched_declared"] == ["test/support/env.ts"]
    assert "- [x] T088" in (project / ".dk/specs/001-x/tasks.md").read_text()

    status = runner.invoke(app, ["implement", "status", "--feature", "001-x"],
                           env={"COLUMNS": "200"})
    assert status.exit_code == 0, status.output
    assert f"warning: {warning}" in status.output


def test_a_partial_change_outcome_carries_the_untouched_outputs(project):
    _partial_project(project)
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T088"],
                                       invoke=FakeAgent(writes={"src/config.ts": "x\n"}))
    assert outcomes[0].status == "done", outcomes[0].detail
    assert outcomes[0].untouched_declared == ["test/support/env.ts"]
    assert outcomes[0].detail == "T088 landed; declared but unchanged: test/support/env.ts"


def test_a_row_touching_every_declared_output_lands_without_a_warning(project):
    _partial_project(project)
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T088"],
        invoke=FakeAgent(writes={"src/config.ts": "x\n", "test/support/env.ts": "y\n"}))
    assert outcomes[0].status == "done", outcomes[0].detail
    assert outcomes[0].untouched_declared == [] and outcomes[0].detail == ""
    record = Ledger(project).load(outcomes[0].run_id) or {}
    assert "untouched_declared" not in (record.get("result") or {})


def test_a_row_touching_none_of_its_declared_outputs_is_still_rejected(project):
    """#435 keeps G3: two declared outputs, neither touched, is the wrong work."""
    _partial_project(project)
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T088"],
                                       invoke=FakeAgent(writes={"src/other.ts": "x\n"}))
    assert outcomes[0].status == "rejected"
    assert ("declared output(s) not touched: src/config.ts, test/support/env.ts"
            in outcomes[0].detail)


def test_a_partial_change_whose_gate_fails_does_not_land(project):
    """The warning path is not a bypass: the full gate still decides."""
    (project / ".dk/specs/001-x/tasks.md").write_text(PARTIAL_TASKS)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _gates_committed(project, "false")
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T088"],
                                       invoke=FakeAgent(writes={"src/config.ts": "x\n"}))
    assert outcomes[0].status == "gate_failed"
    assert outcomes[0].untouched_declared == []


def test_a_docs_row_is_unchanged_by_the_partial_rule(project):
    """A docs row never had its declared outputs enforced; it still lands without a warning."""
    _partial_project(project, "- [ ] T001 [kind:docs] Document it — `README.md`, `docs/x.md`\n")
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                       invoke=FakeAgent(writes={"README.md": "# ok\n"}))
    assert outcomes[0].status == "done", outcomes[0].detail
    assert outcomes[0].untouched_declared == []


class _EvidenceAgent(FakeAgent):
    def __init__(self, artifacts: list[str], **kwargs):
        super().__init__(**kwargs)
        self.artifacts = artifacts

    def __call__(self, *args, **kwargs):
        completed = super().__call__(*args, **kwargs)
        completed.run.result = {"artifacts": self.artifacts} if self.artifacts else {}
        Ledger(kwargs["project_root"]).save(completed.run)
        return completed


@pytest.mark.parametrize("artifacts, expected", [(["notes/finding.md"], "done"), ([], "rejected")])
def test_a_verify_row_is_unchanged_by_the_partial_rule(project, artifacts, expected):
    """A verify row is judged by its evidence, not its declared outputs: with evidence it
    lands (no warning), without it is rejected for the evidence, as before."""
    _partial_project(project, VERIFY_TASKS.replace("`notes/finding.md`",
                                                   "`notes/finding.md`, `notes/more.md`"))
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"],
        invoke=_EvidenceAgent(artifacts, writes={"notes/finding.md": "found\n"}))
    assert outcomes[0].status == expected, outcomes[0].detail
    assert outcomes[0].untouched_declared == []
    if expected == "rejected":
        assert "verify task produced no evidence" in outcomes[0].detail
