"""The gated implement engine, the swarm, and the stage parser nothing used to call.

`/dk.implement`'s entire verification was "after implementing a logical group of tasks,
run available validation: linting (if configured), type checking (if configured), tests
(if configured)" — with no consequence attached either way. A task that broke the build
was left in the tree with `[x]` beside it in tasks.md.

Meanwhile the distributor had exactly the right cycle — pre-sha, gates, commit on green,
rollback on red — and it was off by default and reachable only from another command.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gitops
from dkify.pipeline.gates import GateSpec, load_gates, passed, run_all
from dkify.pipeline.implement import implement_feature, mark_done, pending_tasks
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
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, capture_output=True)
    return tmp_path


def _gates(project, *specs: str) -> None:
    body = "gates:\n" + "".join(
        f"  - name: g{i}\n    command: {c!r}\n    must_exit: 0\n    timeout_s: 30\n"
        for i, c in enumerate(specs)
    )
    (project / ".dk" / "gates.yaml").write_text(body if specs else "gates: []\n")


@dataclass
class _Completed:
    run: Run


class FakeAgent:
    """Writes files, then reports. Stands in for a real headless agent."""

    def __init__(self, writes: dict[str, str] | None = None, outcome: str = "done"):
        self.writes = writes or {}
        self.outcome = outcome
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
            error=None if self.outcome in ("done", "blocked") else "scripted failure",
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

    assert gitops.head_sha(project) == good_sha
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
Run `/dk.stage exec` to start Stage 2.
"""


def test_the_stage_file_is_parsed_rather_than_eyeballed(project):
    """`read-stage-status.sh` was written to emit this as JSON so a model would not have
    to parse markdown line by line — and no command ever called it."""
    d = project / ".dk" / "specs" / "001-x"
    (d / "stage-status.md").write_text(STAGE_STATUS)
    status = read_stage_status(d)
    assert status.current_stage == 2
    assert status.pipeline_state == "in-progress"
    assert status.next_action.startswith("Run `/dk.stage exec`")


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
    """THE DEFECT. `dk.swarm` told the agent: "Stage all tracked and untracked files…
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
    body = (project / ".dk" / "commands" / "dk.implement.md").read_text()
    assert "dkify implement run" in body
    assert "stage-status.md" in body
    assert "/dk.stage close" in body
    assert "Never commit" in body


def test_dk_swarm_no_longer_tells_the_agent_to_commit_the_users_tree(project):
    body = (project / ".dk" / "commands" / "dk.swarm.md").read_text()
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
    """`dk.swarm` used to merge a task's work and leave its row reading `[ ]`.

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
    _gates(project, "true")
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


def test_a_rollback_preserves_untracked_pipeline_artifacts(project):
    """SEV-1 regression. The feature-002 rollout's rollback ran `git clean -fd`, which
    deleted the untracked spec/plan/tasks/graph/memory that an EARLIER pipeline phase
    wrote but never committed — the pipeline effectively deleted its own plan. A red
    task's rollback must restore tracked changes and remove only the files that task
    created, leaving pre-existing untracked pipeline state intact."""
    project_dir = Path(project)
    # An untracked pipeline artifact from a prior phase (never committed, like dk.auto
    # leaves spec/graph/memory).
    artifact = project_dir / ".dk" / "specs" / "002-z" / "memory" / "context.md"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text("## prior phase wrote this uncommitted\n")
    assert artifact.exists()

    _gates(project_dir, "false")  # red gate forces the rollback
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"],
        invoke=FakeAgent(writes={"src/broken.txt": "broken\n"}),
    )
    assert outcomes[0].status == "gate_failed"
    assert not (project_dir / "src" / "broken.txt").exists(), "task's own file must be cleaned"
    assert artifact.exists(), "untracked pipeline artifact was destroyed by rollback"


def test_a_blocked_task_is_deferred_not_ticked_and_not_committed(project):
    """SEV-3. T021-T030 recorded `done` when the agents had deliberately stopped on the
    open G2 gate (B002-B011) — the ledger said done, the tree said not. An agent that
    reports blocked (external gate) must be recorded `deferred`, leave tasks.md unticked,
    and make no commit — re-running won't change anything until the gate does."""
    project_dir = Path(project)
    _gates(project_dir, "true")
    agent = FakeAgent(writes={"src/maybe.txt": "exploratory\n"}, outcome="blocked")
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "deferred"
    assert "- [ ] T001" in (project_dir / ".dk" / "specs" / "001-x" / "tasks.md").read_text(), \
        "a deferred task must not be ticked done"
    # nothing was committed by the deferred task
    tip = subprocess.run(["git", "log", "--oneline", "-1"], cwd=project_dir,
                         capture_output=True, text=True).stdout
    assert "T001" not in tip
    # ledger records the parent as deferred, not blocked
    rec = Ledger(project_dir).load(_rid) or {}
    assert rec.get("outcome") == "deferred"
