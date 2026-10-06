"""`dkify auto` — the pipeline runner that replaces a 12KB prompt.

`dk-auto` used to be a single prompt with copies of `/dk-specify`, `/dk-clarify`,
`/dk-plan`, `/dk-tasks` and `/dk-analyze` inlined into it. Three defects followed from
that shape, and these tests pin the fix for each:

  * a fix to `dk-plan.md` never reached it            -> it delegates now
  * nothing ever "returned" from a phase, so no resume -> the ledger IS the state
  * the audit trail lived in memory until the last step -> written per phase
"""

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import PipelineError, load_pipeline, run_pipeline
from dkify.pipeline.auto import adopt_feature, reconcile_phase
from tests.fixtures import overlay

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch, scaffold_factory):
    scaffold_factory(profile="dev", agents=("claude",), distributor="on",
                     destination=tmp_path)
    return tmp_path


# ---------- a scriptable stand-in for the real invoker ----------

@dataclass
class _Completed:
    run: Run


class FakeInvoker:
    """Records what was asked for, and returns whatever the test scripted.

    Injected rather than monkeypatched onto subprocess, so a test can assert on the
    ORDER of phases and on the arguments each was handed — which is the contract the
    orchestrator actually has.
    """

    def __init__(self, outcomes=None, artifacts=None, analyze_payloads=None):
        self.outcomes = outcomes or {}
        self.artifacts = artifacts or {}
        self.calls: list[tuple[str, str]] = []
        #: What each dk-analyze call reports, popped per call. The default is the explicit
        #: all-clear `loop_until: no_high` requires — an absent list never passes.
        self.analyze_payloads = list(analyze_payloads or [])

    def __call__(self, agent, command, *, project_root, arguments="", model=None,
                 budget_usd=None, parent_run_id=None, **kwargs):
        self.calls.append((command, arguments))
        outcome = self.outcomes.get(command, "done")
        # Some tests script a command to fail once and then succeed.
        if isinstance(outcome, list):
            outcome = outcome.pop(0) if outcome else "done"
        files = self.artifacts.get(command)
        outputs = {"dk-specify": ("spec.md", "# Feature\n"),
                   "dk-clarify": ("spec.md", "# Feature\n## Clarifications\nAccepted decisions.\n"),
                   "dk-plan": ("plan.md", "# Plan\nBuild and test.\n"),
                   "dk-tasks": ("tasks.md", "- [ ] T001 Build the feature — `src/app.py`\n")}
        if command in outputs:
            name, text = outputs[command]
            feature = arguments if command != "dk-specify" and arguments else "001-auto"
            files = files or [f".dk/specs/{feature}/{name}"]
            for rel in files:
                target = Path(project_root) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
        run = Run(
            run_id=make_run_id(command, agent),
            command=command,
            kind="phase",
            parent_run_id=parent_run_id,
            agent=agent,
            started_at=utc_now(),
            ended_at=utc_now(),
            outcome=outcome,
            files_touched=files or [],
            error="scripted failure" if outcome not in ("done", "blocked") else None,
        )
        if command == "dk-analyze":
            run.result["payload"] = (self.analyze_payloads.pop(0) if self.analyze_payloads
                                     else {"findings": []})
        Ledger(project_root).save(run)
        return _Completed(run=run)


def _commands(invoker):
    return [c for c, _ in invoker.calls]


# ---------- the declaration ----------

def test_the_pipeline_ships_and_parses(project):
    pipeline = load_pipeline(project)
    assert [p.command for p in pipeline.phases] == [
        "dk-specify", "dk-clarify", "dk-plan", "dk-tasks", "dk-graph", "dk-analyze"
    ]


def test_specify_is_declared_non_idempotent_and_guarded(project):
    """It runs `create-new-feature.sh`, which increments the feature number and cuts a
    branch unconditionally. The old prompt's protection was the sentence "Run this script
    exactly once" — which a retry cannot honour and a resume cannot know about."""
    specify = load_pipeline(project).phases[0]
    assert specify.command == "dk-specify"
    assert specify.idempotent is False
    assert specify.guard == "feature_absent"


def test_an_unknown_on_fail_is_refused(project):
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.write_text(yaml.dump({"phases": [{"command": "dk-plan", "on_fail": "shrug"}]}))
    with pytest.raises(PipelineError, match="on_fail"):
        load_pipeline(project)


def test_a_phase_without_a_command_is_refused(project):
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.write_text(yaml.dump({"phases": [{"on_fail": "abort"}]}))
    # The registry names the key path rather than the phase index alone, so
    # this asserts more than the old "phases[0] has no command" did (T020).
    with pytest.raises(PipelineError, match=r"phases\[0\]\.command"):
        load_pipeline(project)


# ---------- the 2026-09-19 break (T002, fixed in Phase 1 T013/T017) ----------
#
# This arrived in Phase 0 carrying `xfail(strict=True)` and failing on
# `assert '' == 'brief.md'`. Phase 1 gave `phases[].command` the `command-id`
# type, the assertion started passing, the strict marker turned that into a red
# suite, and the marker came off. That sequence is the evidence the fix is real.

def test_a_dotted_pipeline_declaration_still_reaches_specify_with_the_brief(project):
    """A project scaffolded before the 2.5.1 rename degrades in silence.

    `dkify` renamed every command from `dk.specify` to `dk-specify` and shipped no
    migration, so a 2.4-era `.dk/pipelines/auto.yaml` still says `dk.specify` on
    disk. `load_pipeline` stores that string verbatim, and `run_pipeline` then
    asks `phase.command == "dk-specify"` to decide who gets the brief
    (`pipeline/auto.py`). The equality is False, so specify is handed
    `feature or ""` — the empty string.

    Nothing raises. Every phase reports `done`. The brief the user wrote is
    simply never delivered, and both `dkify check` and `dkify doctor` pass clean.
    That is what was observed on 2026-09-19.
    """
    overlay("dotted_auto", project)
    inv = FakeInvoker()
    run_pipeline(project, agent="claude", brief="brief.md", invoke=inv)

    # The damage first, asserted by position so the failure shows the value that
    # was actually handed over rather than a KeyError on a spelling. Today this
    # is `""`: the brief the user wrote, silently replaced with nothing.
    specify_command, specify_arguments = inv.calls[0]
    assert specify_arguments == "brief.md"

    # And the cause: the loader owns normalizing a legacy spelling, so what the
    # invoker is asked to run is the canonical id regardless of what is on disk.
    assert specify_command == "dk-specify"
    assert _commands(inv) == [
        "dk-specify", "dk-clarify", "dk-plan", "dk-tasks", "dk-graph", "dk-analyze"
    ]


def test_a_dotted_declaration_is_normalized_and_reported_not_silently_accepted(project):
    """FR-006: accepted, rewritten, and never silent about it.

    Normalizing without reporting would trade one silent failure for another —
    the project would keep working and nobody would ever learn their `auto.yaml`
    is two spellings behind. The record is structured rather than printed so
    `doctor` can report it (T032) and `upgrade` can rewrite the file (T070)
    without re-reading it.
    """
    overlay("dotted_auto", project)
    with pytest.warns(DeprecationWarning, match="pre-2.5.1 spelling"):
        pipeline = load_pipeline(project)

    assert [d.old for d in pipeline.deprecations] == [
        "dk.specify", "dk.clarify", "dk.plan", "dk.tasks", "dk.graph", "dk.analyze"
    ]
    first = pipeline.deprecations[0]
    assert first.new == "dk-specify"
    assert first.where.key == "phases[0].command"
    assert first.where.rel == ".dk/pipelines/auto.yaml"


def test_an_unresolvable_command_is_refused_with_the_closest_match(project):
    """D102: a dotted id is old, a misspelled one names nothing.

    `dk-speciffy` survives `normalize_command()` — it is well-formed — and is
    absent from the catalog. Accepting it is how a phase gets dispatched to an
    agent with no such command. The closest match is in the message because
    "unknown command" without it sends the reader back to `dkify profile show`.
    """
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.write_text(yaml.dump({"phases": [{"command": "dk-speciffy"}]}))

    with pytest.raises(PipelineError) as caught:
        load_pipeline(project)
    message = str(caught.value)
    assert "phases[0].command" in message
    assert "dk-speciffy" in message
    assert "dk-specify" in message


# ---------- running ----------

def test_every_phase_runs_in_order(project):
    inv = FakeInvoker()
    _rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert _commands(inv) == [
        "dk-specify", "dk-clarify", "dk-plan", "dk-tasks", "dk-graph", "dk-analyze"
    ]
    assert all(o.status == "done" for o in outcomes)


def test_the_brief_reaches_specify_and_the_feature_reaches_the_rest(project):
    """Each phase re-reads the spec dir. That re-read is not waste — it is what makes the
    handoff a durable contract rather than context carried in one session's head."""
    inv = FakeInvoker(artifacts={"dk-specify": [".dk/specs/003-thing/spec.md"]})
    run_pipeline(project, agent="claude", brief="brief.md", invoke=inv)
    args = dict(inv.calls)
    assert args["dk-specify"] == "brief.md"
    assert args["dk-plan"] == "003-thing"


def test_abort_stops_the_run(project):
    inv = FakeInvoker(outcomes={"dk-tasks": "model_error"})
    _rid, outcomes = run_pipeline(project, agent="claude", invoke=inv)
    assert "dk-analyze" not in _commands(inv)
    assert [o.status for o in outcomes][-1] == "failed"


def test_continue_does_not_stop_the_run(project):
    inv = FakeInvoker(outcomes={"dk-clarify": "model_error"})
    run_pipeline(project, agent="claude", invoke=inv)
    assert "dk-plan" in _commands(inv), "a `continue` phase aborted before the next phase"
    assert "dk-analyze" not in _commands(inv), "failed clarification cannot certify executable tasks"


def test_retry_tries_again_then_moves_on(project):
    inv = FakeInvoker(outcomes={"dk-plan": ["model_error", "done"]})
    run_pipeline(project, agent="claude", invoke=inv)
    assert _commands(inv).count("dk-plan") == 2


def test_a_blocked_phase_halts_and_never_becomes_parent_success(project):
    """A command that stopped and said why has done something more useful than one that
    produced a partial result."""
    inv = FakeInvoker(outcomes={"dk-clarify": "blocked"})
    _rid, outcomes = run_pipeline(project, agent="claude", invoke=inv)
    assert [o.status for o in outcomes if o.phase.command == "dk-clarify"] == ["blocked"]
    assert "dk-analyze" not in _commands(inv)
    assert Ledger(project).load(_rid)["outcome"] == "blocked"


def test_dry_run_spends_nothing(project):
    inv = FakeInvoker()
    _rid, outcomes = run_pipeline(project, agent="claude", dry_run=True, invoke=inv)
    assert inv.calls == []
    assert all(o.status == "skipped" for o in outcomes)
    assert _rid == ""
    assert Ledger(project).index() == []
    assert not Ledger(project).root.exists()


def test_a_real_run_is_not_marked_dry(project):
    inv = FakeInvoker(outcomes={"dk-tasks": "model_error"})
    _rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    rec = Ledger(project).load(_rid) or {}
    assert rec.get("dry_run") is False
    index = [r for r in Ledger(project).index() if r["run_id"] == _rid][0]
    assert index.get("dry_run") in (False, 0, None), index


def test_completed_skips_dry_run_rows(project):
    """#44. `_completed()` drives resume; a dry-run row must never count as a real
    completion. Today a dry-run parent has no children, so this guard is what carries the
    property of the RECORD rather than of child-counting luck."""
    from dkify.pipeline.auto import _completed

    ledger = Ledger(project)
    parent = make_run_id("dk-auto", "claude")
    ledger.save(Run(
        run_id=parent, command="dk-auto", kind="command", agent="claude",
        started_at=utc_now(), ended_at=utc_now(),
    ))
    for cmd, dry in (("dk-specify", False), ("dk-clarify", True)):
        ledger.save(Run(
            run_id=make_run_id(cmd, "claude"), command=cmd, kind="phase",
            parent_run_id=parent, agent="claude", outcome="done",
            started_at=utc_now(), ended_at=utc_now(), dry_run=dry,
        ))
    completed = _completed(ledger, parent)
    assert completed == {"dk-specify"}, \
        f"a dry-run child must not count as completed: {completed}"


# ---------- the record, and resuming from it ----------

def test_each_phase_is_recorded_as_it_happens(project):
    """THE DEFECT. The old command held its audit JSON in memory and wrote it at the very
    end, so a session that died at phase four left four phases of artifacts and no record.
    """
    inv = FakeInvoker(outcomes={"dk-tasks": "model_error"})
    run_id, _ = run_pipeline(project, agent="claude", invoke=inv)

    ledger = Ledger(project)
    recorded = [r["command"] for r in ledger.children(run_id)]
    assert recorded == ["dk-specify", "dk-clarify", "dk-plan", "dk-tasks"]
    assert ledger.load(run_id) is not None


def test_resume_continues_from_the_first_incomplete_phase(project):
    inv = FakeInvoker(outcomes={"dk-tasks": "model_error"})
    run_id, _ = run_pipeline(project, agent="claude", invoke=inv)

    resumed = FakeInvoker()
    _rid, outcomes = run_pipeline(project, agent="claude", resume_run_id=run_id, invoke=resumed)

    assert _commands(resumed) == ["dk-tasks", "dk-graph", "dk-analyze"]
    skipped = [o.phase.command for o in outcomes if o.status == "skipped"]
    assert "dk-plan" in skipped


def test_a_completed_phase_is_not_repeated_on_resume(project):
    inv = FakeInvoker(
        outcomes={"dk-plan": "model_error"},
        artifacts={"dk-specify": [".dk/specs/001-first/spec.md"]},
    )
    run_id, _ = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)

    resumed = FakeInvoker()
    _rid, outcomes = run_pipeline(project, agent="claude", resume_run_id=run_id, invoke=resumed)

    assert "dk-specify" not in _commands(resumed)
    assert next(o.detail for o in outcomes if o.phase.command == "dk-specify") == \
        "already completed in this run"


def test_failed_specify_with_valid_feature_artifact_resumes_without_repeating(project):
    """THE CASE THE GUARD EXISTS FOR, and the one a completion check cannot catch.

    `dk-specify` runs `create-new-feature.sh`, which increments the feature number and
    cuts a branch — and it does that BEFORE the rest of the phase can fail. So a specify
    that errors halfway has still created `.dk/specs/001-first/` and a branch. Resuming
    on the strength of "it did not complete" would cut a second one.

    The old prompt's entire protection here was a comment reading "Run this script exactly
    once", which a retry cannot honour and a resume cannot know about.
    """
    inv = FakeInvoker(
        outcomes={"dk-specify": "model_error"},
        artifacts={"dk-specify": [".dk/specs/001-first/spec.md"]},
    )
    run_id, _ = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert _commands(inv) == ["dk-specify"], "abort did not stop the run"

    resumed = FakeInvoker()
    run_pipeline(project, agent="claude", resume_run_id=run_id, invoke=resumed)
    assert "dk-specify" not in _commands(resumed)
    assert _commands(resumed)[0] == "dk-clarify"
    assert dict(resumed.calls)["dk-plan"] == "001-first"


def test_resuming_an_unknown_run_is_refused(project):
    with pytest.raises(PipelineError, match="no run"):
        run_pipeline(project, agent="claude", resume_run_id="nope", invoke=FakeInvoker())


def test_reconcile_verifies_artifact_and_records_audit(project):
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"})
    run_id, _ = run_pipeline(project, agent="claude", invoke=inv)
    attempt = reconcile_phase(project, run_id, "plan", "done", "reviewed generated plan", actor="tester")
    record = Ledger(project).load(attempt)
    assert record["outcome"] == "done"
    assert record["result"]["reconciliations"][-1]["actor"] == "tester"
    assert json.loads(Ledger(project).run_path(attempt).read_text())["outcome"] == "done"


def test_reconcile_refuses_success_without_required_artifact(project):
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"}, artifacts={"dk-plan": ["notes.txt"]})
    run_id, _ = run_pipeline(project, agent="claude", invoke=inv)
    with pytest.raises(PipelineError, match="required plan.md"):
        reconcile_phase(project, run_id, "plan", "done", "looks fine", actor="tester")


# ---------- the CLI ----------

def test_auto_show_prints_the_declaration(project):
    result = runner.invoke(app, ["auto", "show"])
    assert result.exit_code == 0, result.output
    assert "dk-specify" in result.output
    assert "feature_absent" in result.output


def test_auto_dry_run_lists_the_phases(project):
    result = runner.invoke(app, ["auto", "run", "brief.md", "--agent", "claude", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "dk-tasks" in result.output


def test_auto_dry_run_suggests_no_next_step(project):
    """#343: nothing was specified or planned, so no hand-off is offered."""
    result = runner.invoke(app, ["auto", "run", "brief.md", "--agent", "claude", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "preview only" in result.output
    assert "Next:" not in result.output
    assert "Run without --dry-run to start." in result.output


def test_auto_status_reports_a_run(project):
    inv = FakeInvoker(outcomes={"dk-tasks": "model_error"})
    run_id, _ = run_pipeline(project, agent="claude", invoke=inv)
    result = runner.invoke(app, ["auto", "status", run_id])
    assert result.exit_code == 0, result.output
    assert "dk-specify" in result.output
    assert "remaining" in result.output
    assert "dkify auto resume" in result.output


class _Observer(FakeInvoker):
    """Looks at the run from outside while dk-plan is in flight: `auto status`, and a
    concurrent `auto resume` of the same run."""

    def __call__(self, agent, command, **kwargs):
        if command == "dk-plan" and not hasattr(self, "status"):
            rid = kwargs["parent_run_id"]
            Ledger(kwargs["project_root"]).save(Run(
                run_id=make_run_id(command, agent), command=command, kind="phase", agent=agent,
                parent_run_id=rid, started_at=utc_now()))
            self.status = runner.invoke(app, ["auto", "status", rid])
            second = FakeInvoker()
            try:
                run_pipeline(kwargs["project_root"], agent=agent, resume_run_id=rid, invoke=second)
            except PipelineError as exc:
                self.refused = str(exc)
            self.second_calls = second.calls
        return super().__call__(agent, command, **kwargs)


def test_status_of_a_live_run_says_running_and_offers_no_resume(project):
    """#344: while the pipeline is in a phase, status must not read it as a dead run and
    hand out a resume that starts a second agent on the same phase."""
    inv = _Observer()
    rid, _ = run_pipeline(project, agent="claude", brief="b", invoke=inv)
    out = inv.status.output
    assert inv.status.exit_code == 0, out
    header = out.strip().splitlines()[0]
    assert "running" in header and "001-auto" in header
    assert "no_result" not in out
    assert "dkify auto resume" not in out
    assert f"run {rid} is live (pid" in " ".join(out.split())
    assert "is live" in inv.refused
    assert inv.second_calls == []


def test_a_status_probe_takes_no_lock_and_never_refuses_a_resume(project, monkeypatch):
    """#415 review: `owner()` probed with a shared flock, and a resume taking the lock at
    that moment was refused as if the run were live (44 of 2000 in the reviewer's run)."""
    import fcntl
    import multiprocessing
    from dkify.pipeline import liveness
    run_dir = project / ".dk/runs/R"
    liveness.release(liveness.acquire(run_dir, "R"))

    assert liveness.owner(run_dir) is None
    stop = multiprocessing.Event()
    prober = multiprocessing.Process(target=_probe_forever, args=(str(run_dir), stop))
    prober.start()
    try:
        for _ in range(300):
            liveness.release(liveness.acquire(run_dir, "R"))
    finally:
        stop.set()
        prober.join()


def _stale_record(run_dir, **fields):
    import os
    import socket
    run_dir.mkdir(parents=True, exist_ok=True)
    record = {"run_id": "R", "pid": os.getpid(), "host": socket.gethostname(), **fields}
    (run_dir / "pipeline.lock").write_text(json.dumps(record))


@pytest.mark.parametrize("fields", [{}, {"host": "Skeletor"}], ids=["reused-live-pid", "other-hostname"])
def test_a_stale_record_nobody_locks_is_not_live(project, fields):
    """#415 review round 2: the flock decides. A record left by a SIGKILLed run whose pid
    is now a live, unrelated process (here: this one), or whose hostname has drifted,
    must not make the run live: that refused every later run, reconcile and adopt."""
    from dkify.pipeline import liveness
    run_dir = project / ".dk/runs/R"
    _stale_record(run_dir, **fields)
    assert liveness.owner(run_dir) is None
    liveness.release(liveness.acquire(run_dir, "R"))


def test_a_held_lock_is_live_and_the_refusal_says_how_to_recover(project):
    from dkify.pipeline import liveness
    run_dir = project / ".dk/runs/R"
    held = liveness.acquire(run_dir, "R")
    try:
        import os
        assert liveness.owner(run_dir)["pid"] == os.getpid()
        with pytest.raises(liveness.RunIsLive, match="lsof .*pipeline.lock"):
            liveness.acquire(run_dir, "R")
    finally:
        liveness.release(held)


def _probe_forever(run_dir, stop):
    from dkify.pipeline import liveness
    while not stop.is_set():
        liveness.owner(Path(run_dir))


def test_owner_follows_the_holder_process(project):
    """Live while the holder runs, released or SIGKILLed means not live."""
    import signal
    import sys
    from dkify.pipeline import liveness
    run_dir = project / ".dk/runs/R"
    child = subprocess.Popen(
        [sys.executable, "-c", "import sys,time; from pathlib import Path; from dkify.pipeline import liveness;"
         f"h=liveness.acquire(Path({str(run_dir)!r}),'R'); print('held', flush=True); time.sleep(60)"],
        stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held"
        assert liveness.owner(run_dir)["pid"] == child.pid
    finally:
        child.send_signal(signal.SIGKILL)
        child.wait()
    assert liveness.owner(run_dir) is None
    liveness.release(liveness.acquire(run_dir, "R"))   # a dead holder's lock is free


def test_reconcile_and_adopt_refuse_a_live_run(project):
    from dkify.pipeline import liveness
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"})
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    held = liveness.acquire(Ledger(project).run_dir(rid), rid)
    try:
        with pytest.raises(PipelineError, match="is live"):
            reconcile_phase(project, rid, "plan", "done", "r", actor="t")
        with pytest.raises(PipelineError, match="is live"):
            adopt_feature(project, rid, "001-auto", reason="r", actor="t")
    finally:
        liveness.release(held)
    reconcile_phase(project, rid, "plan", "done", "r", actor="t")


class _Concurrent(FakeInvoker):
    """Starts a second walk in the same working tree while the first is going: from the
    first phase's `start` (a resume has not reopened its parent yet, the window the
    per-run check missed) when used as `on_phase`, else while dk-plan is in flight."""

    def __init__(self, second):
        super().__init__()
        self.second = second
        self.refused = None
        self.second_calls = None

    def __call__(self, agent, command, **kwargs):
        if command == "dk-plan":
            self.start_second(kwargs["project_root"])
        return super().__call__(agent, command, **kwargs)

    def start_second(self, root):
        if self.second_calls is not None:
            return
        inv = FakeInvoker()
        try:
            self.second(root, inv)
        except PipelineError as exc:
            self.refused = str(exc)
        self.second_calls = inv.calls


def _dead_run(project):
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b", invoke=_KilledClarify())
    return Ledger(project).latest(command="dk-auto")["run_id"]


@pytest.mark.parametrize("first,second", [("run", "run"), ("run", "resume"), ("resume", "resume")])
def test_one_walk_per_working_tree(project, first, second):
    """#415 review (Bugbot): two walkers in one working tree — run and run, run and a
    resume, a resume and a resume — never overlap. The second is refused before it reads
    or writes anything, and the first carries on."""
    dead = _dead_run(project)
    other = _dead_run(project)
    if second == "run":
        start_second = lambda root, inv: run_pipeline(root, agent="claude", brief="b2", invoke=inv)
    else:
        start_second = lambda root, inv: run_pipeline(root, agent="claude", resume_run_id=other, invoke=inv)
    inv = _Concurrent(start_second)
    runs_before = {r["run_id"] for r in Ledger(project).index()}
    early = lambda phase, status: inv.start_second(project) if status == "start" else None
    if first == "run":
        run_pipeline(project, agent="claude", brief="b", invoke=inv, on_phase=early)
    else:
        run_pipeline(project, agent="claude", resume_run_id=dead, invoke=inv, on_phase=early)

    assert inv.second_calls == []
    assert "one pipeline runs per working tree" in inv.refused and "is live" in inv.refused
    new_parents = [r for r in Ledger(project).index()
                   if r["run_id"] not in runs_before and r["command"] == "dk-auto"]
    assert len(new_parents) == (1 if first == "run" else 0)
    assert Ledger(project).load(other)["outcome"] == "interrupted"   # the refused resume left it alone
    run_pipeline(project, agent="claude", resume_run_id=other, invoke=FakeInvoker())   # free again


def test_reconcile_and_adopt_wait_for_the_working_trees_walk(project):
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"})
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    walk = _Concurrent(lambda root, _inv: reconcile_phase(root, rid, "plan", "done", "r", actor="t"))
    run_pipeline(project, agent="claude", brief="b", invoke=walk)
    assert "one pipeline runs per working tree" in walk.refused


class _StaleThenPlan(FakeInvoker):
    def __call__(self, agent, command, **kwargs):
        if command == "dk-plan" and not hasattr(self, "status"):
            ledger, rid = Ledger(kwargs["project_root"]), kwargs["parent_run_id"]
            for cmd in ("dk-clarify", "dk-plan"):   # a killed clarify left open, then plan in flight
                ledger.save(Run(run_id=make_run_id(cmd, agent), command=cmd, kind="phase", agent=agent,
                                parent_run_id=rid, started_at=utc_now()))
            self.status = runner.invoke(app, ["auto", "status", rid])
        return super().__call__(agent, command, **kwargs)


def test_only_the_phase_in_flight_reads_running(project):
    """Bugbot on #415: an older attempt left open is interrupted, not running."""
    inv = _StaleThenPlan()
    run_pipeline(project, agent="claude", brief="b", invoke=inv)
    rows = {m.group(1): line for line in inv.status.output.splitlines()
            if (m := re.match(r"\W*(dk-[a-z]+)\b", line))}
    assert "interrupted" in rows["dk-clarify"] and "running" not in rows["dk-clarify"]
    assert "running" in rows["dk-plan"]


def test_an_explicit_columns_is_honoured_off_a_terminal(project, monkeypatch):
    from dkify import auto_cli
    runner.invoke(app, ["auto", "show"], env={"COLUMNS": "100"})
    assert auto_cli.console.width == 100
    monkeypatch.delenv("COLUMNS", raising=False)
    runner.invoke(app, ["auto", "show"])
    assert auto_cli.console.width == auto_cli._PIPED_WIDTH


def test_a_dead_run_reads_interrupted_and_resumes_exactly_once(project):
    """#344: a run whose process is gone shows its open phase as interrupted and offers
    resume; while one resume holds the run, a second is refused."""
    from dkify.pipeline import liveness
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b", invoke=_KilledClarify())
    rid = Ledger(project).latest(command="dk-auto")["run_id"]
    status = runner.invoke(app, ["auto", "status", rid])
    assert status.exit_code == 0
    assert "interrupted" in status.output
    assert "no_result" not in status.output
    assert f"dkify auto resume {rid}" in status.output

    held = liveness.acquire(Ledger(project).run_dir(rid), rid)
    try:
        with pytest.raises(PipelineError, match="is live"):
            run_pipeline(project, agent="claude", resume_run_id=rid, invoke=FakeInvoker())
        assert Ledger(project).load(rid)["outcome"] == "interrupted"   # untouched
    finally:
        liveness.release(held)
    resumed = FakeInvoker()
    run_pipeline(project, agent="claude", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-clarify"
    assert liveness.owner(Ledger(project).run_dir(rid)) is None


class _Priced(FakeInvoker):
    def __call__(self, agent, command, **kwargs):
        completed = super().__call__(agent, command, **kwargs)
        completed.run.cost_actual_usd = 0.41
        completed.run.model_id = "model-x"
        Ledger(kwargs["project_root"]).save(completed.run)
        return completed


_CM = {"name": "context-mode", "version": "1.0.169", "patch_sha": None}
_OTHER = {"name": "other", "version": "2", "patch_sha": "abc"}


class _Counted(FakeInvoker):
    """Each phase reports v3 counts; dk-clarify's adapter sees no cache (None)."""

    def __call__(self, agent, command, **kwargs):
        from dkify.ledger import TokenUsage

        completed = super().__call__(agent, command, **kwargs)
        cached = None if command == "dk-clarify" else 10
        completed.run.tokens = TokenUsage(prompt=1, completion=2, thinking=None,
                                          cache_read=cached, cache_write=cached and 3)
        completed.run.compactions = [{"at": "2026-10-06T00:00:00+00:00", "trigger": "auto",
                                      "tokens_before": 9, "tokens_after": 1}]
        completed.run.extensions = {"dk-specify": [_OTHER], "dk-plan": [_CM, _OTHER],
                                    "dk-tasks": [_CM]}.get(command, [])
        Ledger(kwargs["project_root"]).save(completed.run)
        return completed


def test_the_parent_rolls_up_five_counts_nulls_compactions_and_unions_extensions(project):
    """FR-006 / B13. All five counts sum under the existing `None → 0` rule, the parent's
    compactions are null whatever its children observed, and extensions are the ordered,
    de-duplicated union of the children's."""
    inv = _Counted()
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    ledger = Ledger(project)
    # Engine-written children (graph refresh, certification) carry no tokens: `None → 0`.
    n = len(inv.calls)
    cached = n - sum(1 for command, _ in inv.calls if command == "dk-clarify")
    assert n > 1 and cached < n

    parent = ledger.load(rid)
    assert parent["tokens"]["prompt"] == n
    assert parent["tokens"]["completion"] == 2 * n
    assert parent["tokens"]["thinking"] == 0
    assert parent["tokens"]["cache_read"] == 10 * cached
    assert parent["tokens"]["cache_write"] == 3 * cached
    assert parent["compactions"] is None
    assert parent["extensions"] == [_OTHER, _CM]


def test_run_output_is_usable_in_a_log(project, monkeypatch):
    """#347: off a terminal, each phase prints its outcome, run id and spend as it
    finishes, the run ends with a total, and no run id is truncated at 80 columns."""
    monkeypatch.setattr("dkify.auto_cli.run_pipeline",
                        lambda *a, **k: run_pipeline(*a, **{**k, "invoke": _Priced()}))
    result = runner.invoke(app, ["auto", "run", "--agent", "claude", "A brief"], env={"COLUMNS": "80"})
    assert result.exit_code == 0, result.output
    rid = Ledger(project).latest(command="dk-auto")["run_id"]
    phases = {p.command for p in load_pipeline(project).phases}
    children = {r["command"]: r["run_id"] for r in Ledger(project).children(rid) if r["command"] in phases}
    assert set(children) == phases
    lines = result.output.splitlines()
    for command, child in children.items():
        assert any(re.search(rf"\bdone\s+{command}\s+{re.escape(child)}\s+\$0\.4100\s+model-x", line)
                   for line in lines), (command, result.output)
    assert f"spend: ${0.41 * len(children):.4f}" in result.output

    status = runner.invoke(app, ["auto", "status", rid], env={"COLUMNS": "80"})
    assert status.exit_code == 0
    for child in children.values():
        assert child in status.output, status.output


def test_auto_requires_explicit_agent(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    initialized = runner.invoke(app, ["init", "a", "--ai", "codex", "--no-git", "--profile", "dev"])
    assert initialized.exit_code == 0, initialized.output
    result = runner.invoke(app, ["auto", "run", "b.md"])
    assert result.exit_code == 2
    plain = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    assert "Missing option '--agent'" in plain


# ---------- the command body ----------

def test_dk_auto_no_longer_inlines_other_command_bodies(project):
    """THE DEFECT THIS PHASE EXISTS FOR. The body carried copies of five other commands,
    so editing `dk-plan.md` did not change what `/dk-auto` did."""
    from dkify.command_bodies import body as command_body
    body = command_body(project, "dk-auto").text
    assert len(body) < 5000, f"dk-auto is {len(body)} chars; it was 12166 because of the copies"
    assert "dkify auto run" in body
    # The tell-tale headings of the inlined phases
    for heading in ("### Phase 1: SPECIFY", "### Phase 3: PLAN", "### Phase 5: ANALYZE"):
        assert heading not in body, f"still carries an inlined phase: {heading}"


def test_dk_auto_tells_the_agent_not_to_run_the_unguarded_script(project):
    from dkify.command_bodies import body as command_body
    body = command_body(project, "dk-auto").text
    assert "create-new-feature.sh" in body
    assert "Never run" in body


# [NOLOG] Failed phase resume must retain the actual input without exporting it.
def test_resume_restores_private_brief_before_specify(project):
    class NoResult:
        def __init__(self): self.calls = []
        def __call__(self, agent, command, **kwargs):
            self.calls.append(kwargs["arguments"])
            run = Run(run_id=make_run_id(command, agent), command=command,
                      parent_run_id=kwargs["parent_run_id"], outcome="no_result")
            Ledger(project).save(run)
            return _Completed(run)
    first = NoResult()
    brief = 'Multiline brief\n"quoted": {{ template }}'
    rid, _ = run_pipeline(project, agent="goose", brief=brief, invoke=first)
    saved = Ledger(project).run_dir(rid) / "pipeline-input.json"
    assert saved.stat().st_mode & 0o777 == 0o600
    assert brief not in str(Ledger(project).load(rid))
    second = NoResult()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=second)
    assert second.calls == [brief]


def test_legacy_resume_requires_explicit_brief(project):
    rid = make_run_id("dk-auto", "goose")
    Ledger(project).save(Run(run_id=rid, command="dk-auto"))
    def never(*args, **kwargs):
        pytest.fail("Missing brief must be refused before a child starts")
    with pytest.raises(PipelineError, match="--brief"):
        run_pipeline(project, agent="goose", resume_run_id=rid, invoke=never)
    fake = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, brief="Recovered brief", invoke=fake)
    assert fake.calls[0] == ("dk-specify", "Recovered brief")


def test_no_result_feature_stub_is_not_recreated_on_resume(project):
    def partial(agent, command, **kwargs):
        stub = project / ".dk/specs/009-partial/spec.md"
        stub.parent.mkdir(parents=True)
        stub.write_text("# Unfinished specification")
        run = Run(run_id=make_run_id(command, agent), command=command,
                  parent_run_id=kwargs["parent_run_id"], outcome="no_result")
        Ledger(project).save(run)
        return _Completed(run)
    rid, _ = run_pipeline(project, agent="goose", brief="Original", invoke=partial)
    def never(*args, **kwargs):
        pytest.fail("Must not start another non-idempotent specify")
    with pytest.raises(PipelineError, match="unacknowledged prior work"):
        run_pipeline(project, agent="goose", resume_run_id=rid, invoke=never)
    assert (project / ".dk/specs/009-partial/spec.md").read_text() == "# Unfinished specification"


def test_legacy_uncertainty_cannot_be_blessed_by_repeated_resume(project):
    rid = make_run_id("dk-auto", "goose")
    Ledger(project).save(Run(run_id=rid, command="dk-auto"))
    Ledger(project).save(Run(run_id=make_run_id("dk-specify", "goose"),
                             command="dk-specify", parent_run_id=rid, outcome="no_result"))
    def never(*args, **kwargs): pytest.fail("Unknown original boundary cannot be replayed")
    for _ in range(2):
        with pytest.raises(PipelineError, match="unacknowledged prior work"):
            run_pipeline(project, agent="goose", resume_run_id=rid, brief="Original", invoke=never)


@pytest.mark.parametrize("on_fail", ["retry", "continue"])
def test_uncertain_specify_stops_retries_loops_and_later_phases(project, on_fail):
    (project / ".dk/pipelines/auto.yaml").write_text(yaml.safe_dump({"phases": [
        {"command": "dk-specify", "on_fail": on_fail, "max_retries": 3,
         "loop_until": "done", "max_loops": 3}, {"command": "dk-plan"}]}))
    fake = FakeInvoker(outcomes={"dk-specify": "no_result"})
    rid, outcomes = run_pipeline(project, agent="goose", brief="Original", invoke=fake)
    assert _commands(fake) == ["dk-specify"]
    assert outcomes[0].status == "blocked"
    assert Ledger(project).load(rid)["outcome"] == "blocked"


@pytest.mark.parametrize("resume", [False, True])
def test_cli_blocked_boundary_exits_unsuccessfully(project, monkeypatch, resume):
    from dkify.pipeline.auto import Phase, PhaseOutcome
    def blocked(*args, **kwargs):
        if resume:
            assert kwargs["brief"] == "Recovered brief"
        return "pipeline-id", [PhaseOutcome(Phase("dk-specify"), "child", "blocked", "Needs reconciliation")]
    monkeypatch.setattr("dkify.auto_cli.run_pipeline", blocked)
    args = (["auto", "resume", "pipeline-id", "--brief", "Recovered brief", "--agent", "claude"]
            if resume else ["auto", "run", "Brief", "--agent", "claude"])
    result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert "Needs reconciliation" in result.output
    assert "Next:" not in result.output


def test_brief_survives_interruption_before_child_completion(project):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="goose", brief="Survives interruption", invoke=interrupted)
    rid = Ledger(project).latest(command="dk-auto")["run_id"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert resumed.calls[0] == ("dk-specify", "Survives interruption")


def test_status_lists_blocked_phase_as_remaining(project):
    rid = make_run_id("dk-auto", "goose")
    Ledger(project).save(Run(run_id=rid, command="dk-auto", outcome="blocked"))
    Ledger(project).save(Run(run_id=make_run_id("dk-specify", "goose"),
                             command="dk-specify", parent_run_id=rid, outcome="blocked"))
    result = runner.invoke(app, ["auto", "status", rid])
    assert result.exit_code == 0
    assert "dk-specify" in result.output.split("remaining:")[1]

# User feedback #121, #125–128: reproduce the actual blocked → hollow done boundary.
class BoundaryInvoker(FakeInvoker):
    def __init__(self, resolve=False, findings=False):
        super().__init__()
        self.resolve = resolve
        self.findings = findings
        self.bodies = []

    def __call__(self, agent, command, **kwargs):
        self.bodies.append(kwargs.get("body", ""))
        completed = super().__call__(agent, command, **kwargs)
        run = completed.run
        if command == "dk-clarify":
            run.result["summary"] = "What defines verifier independence?"
            if not self.resolve:
                run.outcome = "blocked"
                run.blockers = ["Choose an independent reviewer before planning."]
            else:
                from dkify.pipeline.clarification import unresolved
                prior = unresolved(Ledger(kwargs["project_root"]), kwargs["parent_run_id"])
                run.result["payload"] = {"questions_resolved": 1, "resolved_blockers": [prior["run_id"]]}
                path = kwargs["project_root"] / ".dk/specs/001-auto/spec.md"
                path.write_text(path.read_text() + "\nQ: What defines verifier independence?\nA: A different reviewer agent.\n")
                if self.findings:
                    run.outcome = "done_with_findings"
            Ledger(kwargs["project_root"]).save(run)
        return completed


def test_blocked_boundary_reaches_parent_cli_and_feature_memory(project, monkeypatch):
    inv = BoundaryInvoker()
    rid, outcomes = run_pipeline(project, agent="claude", invoke=inv)
    assert "verifier independence" in outcomes[-1].detail
    parent = Ledger(project).load(rid)
    assert "verifier independence" in parent["blockers"][0]
    child = Ledger(project).load(outcomes[-1].run_id)
    assert ".dk/specs/001-auto/memory/blockers.md" in child["result"]["artifacts"]
    assert "## Clarifications" in (project / ".dk/specs/001-auto/spec.md").read_text()
    for rel in ("memory/context.md", "memory/blockers.md", "memory/changelog.md", "spec.md"):
        assert "verifier independence" in (project / ".dk/specs/001-auto" / rel).read_text()
    status = runner.invoke(app, ["auto", "status", rid], terminal_width=160)
    assert status.exit_code == 0
    assert "verifier independence" in status.stdout
    assert "--answer" in status.stdout
    assert "dkify_mode: auto" in inv.bodies[1]


# ---------- decisions: auto | human (#243) ----------

def _set_yaml(path, update):
    data = yaml.safe_load(path.read_text()) or {}
    update(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def _clarify_body(inv):
    return next(body for (command, _), body in zip(inv.calls, inv.bodies) if command == "dk-clarify")


def test_decisions_human_gives_clarify_the_interactive_body(project):
    """`decisions: human` in config.yaml selects dk-clarify's Interactive mode, and every
    answer is to be recorded as a user answer; `auto` (the default) is unchanged."""
    _set_yaml(project / ".dk/config.yaml", lambda d: d.update(decisions="human"))
    inv = BoundaryInvoker()
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    body = _clarify_body(inv)
    assert "\ndkify_mode: interactive\n" in body and "\ndkify_mode: auto\n" not in body
    assert "record their actual answer as a user answer" in body
    clarify = [r for r in Ledger(project).children(rid) if r["command"] == "dk-clarify"][-1]
    assert Ledger(project).load(clarify["run_id"])["result"]["decisions"] == "human"

    inv = BoundaryInvoker(resolve=True)
    run_pipeline(project, agent="claude", resume_run_id=rid, answer="A different reviewer", invoke=inv)
    body = _clarify_body(inv)
    assert '"user_answer": "A different reviewer"' in body
    assert "record it as a user\nanswer, never as an autonomous assumption" in body


def test_a_phase_override_beats_config_and_the_run_flag_beats_both(project, monkeypatch):
    """Precedence: `--ask/--no-ask` for the run (kept across resumes), then the phase's
    `decisions` in auto.yaml, then config.yaml."""
    def clarify_human(d):
        for phase in d["phases"]:
            if phase["command"] == "dk-clarify":
                phase["decisions"] = "human"
    _set_yaml(project / ".dk/pipelines/auto.yaml", clarify_human)
    inv = BoundaryInvoker()
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    assert "\ndkify_mode: interactive\n" in _clarify_body(inv)
    assert "decisions: human" in " ".join(runner.invoke(app, ["auto", "show"]).output.split())

    seen = []
    def recorded(*a, **k):
        inv = BoundaryInvoker()
        seen.append(inv)
        return run_pipeline(*a, **{**k, "invoke": inv})
    monkeypatch.setattr("dkify.auto_cli.run_pipeline", recorded)
    runner.invoke(app, ["auto", "run", "--agent", "claude", "--no-ask", "A brief"])
    assert "\ndkify_mode: auto\n" in _clarify_body(seen[-1])
    rid = Ledger(project).latest(command="dk-auto")["run_id"]
    runner.invoke(app, ["auto", "resume", rid, "--agent", "claude"])
    assert "\ndkify_mode: auto\n" in _clarify_body(seen[-1])       # the run's choice holds
    runner.invoke(app, ["auto", "resume", rid, "--agent", "claude", "--ask"])
    assert "\ndkify_mode: interactive\n" in _clarify_body(seen[-1])


def test_decisions_on_a_phase_that_asks_nothing_is_refused(project):
    def plan_human(d):
        for phase in d["phases"]:
            if phase["command"] == "dk-plan":
                phase["decisions"] = "human"
    _set_yaml(project / ".dk/pipelines/auto.yaml", plan_human)
    with pytest.raises(PipelineError, match="applies only to dk-clarify"):
        load_pipeline(project)


def test_decisions_is_declared_so_a_typo_is_reported(project):
    from dkify.config import ConfigError, load
    _set_yaml(project / ".dk/config.yaml", lambda d: d.update(decisions="human"))
    assert load(".dk/config.yaml", project).data["decisions"] == "human"
    _set_yaml(project / ".dk/config.yaml", lambda d: d.update(decisions="interactive"))
    with pytest.raises(ConfigError, match="decisions"):
        load(".dk/config.yaml", project)


def test_hollow_clarify_resume_cannot_close_prior_boundary(project):
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    inv = FakeInvoker()
    _, outcomes = run_pipeline(project, agent="claude", resume_run_id=rid, invoke=inv)
    assert outcomes[-1].status == "blocked"
    assert "dk-plan" not in _commands(inv)
    assert "verifier independence" in Ledger(project).load(rid)["blockers"][0]
    # The persisted child is blocked too: a second resume cannot skip this guard.
    assert Ledger(project).children(rid)[-1]["outcome"] == "blocked"
    child = Ledger(project).load(Ledger(project).children(rid)[-1]["run_id"])
    assert child["result"]["reported_outcome"] == "blocked"


def test_resume_certifies_when_a_blocked_phase_boundary_was_closed(project):
    """The documented resume workflow must be able to certify.

    `dk-specify` can report `blocked` while writing a perfectly good spec.md. On resume the
    `feature_absent` guard skips it WITHOUT writing a new ledger row — auto.py records
    `PhaseOutcome(phase, None, "skipped", ...)` and the None means no run is saved — so its
    only row under that parent stays `blocked`. Requiring a literal `done` row per phase
    therefore made every resumed pipeline permanently uncertifiable: `dk-tasks` failed with
    "no ordered successful specify -> clarify -> plan -> tasks evidence" while spec.md,
    plan.md and tasks.md all existed on disk.

    A boundary a later phase explicitly closed is not an open failure — but an unclosed one
    still is, which is the first half of this test.
    """
    from dkify.pipeline.refinement import certify_refinement, RefinementRequired
    from dkify.ledger import Ledger, Run, make_run_id, utc_now

    # A real pipeline first, purely to lay down the artifacts certification hashes.
    run_pipeline(project, agent="claude", invoke=FakeInvoker())
    ledger = Ledger(project)

    def pipeline_rows(closing_payload):
        """One parent whose dk-specify is blocked; clarify optionally closes that boundary."""
        parent = make_run_id("dk-auto", "dkify")
        specify_id = make_run_id("dk-specify", "dkify")
        for command in ("dk-specify", "dk-clarify", "dk-plan", "dk-tasks"):
            ledger.save(Run(
                run_id=specify_id if command == "dk-specify" else make_run_id(command, "dkify"),
                command=command, kind="phase", feature="001-auto", parent_run_id=parent,
                started_at=utc_now(), ended_at=utc_now(),
                outcome="blocked" if command == "dk-specify" else "done",
                result=({"payload": {"questions_resolved": 3,
                                     "resolved_blockers": [specify_id]}}
                        if command == "dk-clarify" and closing_payload else {})))
        return parent

    # Nothing closed the boundary — still a failure.
    with pytest.raises(RefinementRequired, match="ordered successful"):
        certify_refinement(project, "001-auto", parent_run_id=pipeline_rows(False))

    # dk-clarify closed that exact run, with the evidence `unresolved()` demands.
    certify_refinement(project, "001-auto", parent_run_id=pipeline_rows(True))


def test_done_with_findings_closes_the_boundary_like_done(project):
    """A phase that resolves a boundary AND reports findings must still close it.

    `done_with_findings` is a success at every other decision in `auto.py` — it commits
    pipeline artifacts, pops the retained clarification answer, and counts toward
    certification. It was the one status that left `memory/blockers.md` and `spec.md`
    saying `## Pending boundary`, so the markdown contradicted the ledger that had just
    recorded the boundary resolved, and no command existed to reconcile them.
    """
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    blockers = (project / ".dk/specs/001-auto/memory/blockers.md").read_text()
    assert "Pending boundary" in blockers, "precondition: the first run leaves a boundary"

    _, outcomes = run_pipeline(project, agent="claude", resume_run_id=rid,
                               answer="Use a different reviewer agent",
                               invoke=BoundaryInvoker(resolve=True, findings=True))
    assert any(o.status == "done_with_findings" for o in outcomes)

    blockers = (project / ".dk/specs/001-auto/memory/blockers.md").read_text()
    assert "Resolved boundary" in blockers
    assert "Pending boundary" not in blockers
    spec = (project / ".dk/specs/001-auto/spec.md").read_text()
    assert "Pending boundary" not in spec
    assert not Ledger(project).load(rid)["blockers"]


def test_answer_reaches_retry_and_recorded_resolution_allows_plan(project):
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    inv = BoundaryInvoker(resolve=True)
    _, outcomes = run_pipeline(project, agent="claude", resume_run_id=rid,
                               answer="Use a different reviewer agent", invoke=inv)
    assert "Use a different reviewer agent" in inv.bodies[0]
    assert "dk-plan" in _commands(inv)
    assert all(o.status in ("done", "skipped") for o in outcomes)
    assert not Ledger(project).load(rid)["blockers"]
    blockers = (project / ".dk/specs/001-auto/memory/blockers.md").read_text()
    assert "Resolved boundary" in blockers
    import json
    retained = json.loads((Ledger(project).run_dir(rid) / "pipeline-input.json").read_text())
    assert "clarification_answer" not in retained


def test_memory_projection_preserves_manual_notes_and_real_newlines(project):
    from dkify.pipeline.clarification import project_memory
    memory = project / ".dk/specs/001-auto/memory"
    memory.mkdir(parents=True)
    (memory / "context.md").write_text("# Context\nManual constraint: keep compatibility.\n")
    project_memory(project, "001-auto", "parent", "dk-clarify", "child", "blocked", "Question?")
    project_memory(project, "001-auto", "parent", "dk-clarify", "child", "blocked", "Question?")
    assert "Manual constraint" in (memory / "context.md").read_text()
    text = (memory / "changelog.md").read_text()
    assert text.count("## dk-clarify: blocked") == 1
    assert "\\n" not in text


def test_memory_projection_refuses_symlink_escape(project, tmp_path_factory):
    from dkify.pipeline.clarification import project_memory
    outside = tmp_path_factory.mktemp("outside-memory")
    feature = project / ".dk/specs/001-auto"
    feature.mkdir(parents=True)
    (feature / "memory").symlink_to(outside, target_is_directory=True)
    project_memory(project, "001-auto", "parent", "dk-clarify", "child", "blocked", "Question?")
    assert list(outside.iterdir()) == []


def test_raw_done_after_interruption_does_not_bypass_parent_validation(project):
    from dkify.pipeline.auto import _completed
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    prior = Ledger(project).children(rid)[-1]
    forged = Run(run_id=make_run_id("dk-clarify", "claude"), command="dk-clarify", agent="claude",
                 parent_run_id=rid, outcome="done", started_at=utc_now(),
                 result={"payload": {"questions_resolved": 1, "resolved_blockers": [prior["run_id"]]}})
    Ledger(project).save(forged)
    assert "dk-clarify" not in _completed(Ledger(project), rid)


def test_later_block_does_not_erase_original_question(project):
    from dkify.pipeline.clarification import detail, unresolved
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    prior = unresolved(Ledger(project), rid)
    later = Run(run_id=make_run_id("dk-clarify", "claude"), command="dk-clarify", agent="claude",
                parent_run_id=rid, outcome="blocked", started_at=utc_now(), blockers=["Another unresolved question"])
    Ledger(project).save(later)
    pending = unresolved(Ledger(project), rid)
    assert pending["run_id"] == prior["run_id"]
    assert "verifier independence" in detail(pending)
    assert "Another unresolved question" in detail(pending)


class _KilledClarify(FakeInvoker):
    """Clarify's process dies with SIGKILL: its row was saved at start and never closed."""

    def __call__(self, agent, command, **kwargs):
        if command != "dk-clarify":
            return super().__call__(agent, command, **kwargs)
        self.calls.append((command, kwargs.get("arguments", "")))
        Ledger(kwargs["project_root"]).save(Run(
            run_id=make_run_id(command, agent), command=command, kind="phase", agent=agent,
            parent_run_id=kwargs["parent_run_id"], started_at=utc_now()))
        raise KeyboardInterrupt()


def test_a_killed_clarify_is_not_an_unresolved_boundary(project):
    """#345: a clarify with no `ended_at` and no result asked nothing. Resume re-runs
    clarify and carries on; it does not demand an answer to an empty boundary."""
    from dkify.pipeline.clarification import unresolved
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b", invoke=_KilledClarify())
    rid = Ledger(project).latest(command="dk-auto")["run_id"]
    assert unresolved(Ledger(project), rid) is None

    resumed = FakeInvoker()
    _, outcomes = run_pipeline(project, agent="claude", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[:2] == ["dk-clarify", "dk-plan"]
    assert all(o.status in ("done", "skipped") for o in outcomes), outcomes


def test_reconcile_clears_a_stale_clarify_boundary_and_can_name_an_attempt(project):
    """#345: `reconcile --outcome done` used to report success while `_completed()` still
    left clarify pending, because an earlier attempt stayed the boundary."""
    from dkify.pipeline.auto import _completed
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    run_pipeline(project, agent="claude", resume_run_id=rid, invoke=BoundaryInvoker())
    first, second = [r["run_id"] for r in Ledger(project).children(rid) if r["command"] == "dk-clarify"]

    result = runner.invoke(app, ["auto", "reconcile", rid, "--phase", "dk-clarify", "--attempt", first,
                                 "--outcome", "done", "--reason", "answered out of band"])
    assert result.exit_code == 0, result.output
    assert Ledger(project).load(first)["result"]["reconciliations"][-1]["reason"] == "answered out of band"
    assert Ledger(project).load(second)["outcome"] == "blocked"
    assert "dk-clarify" not in _completed(Ledger(project), rid)

    reconcile_phase(project, rid, "dk-clarify", "done", "answered out of band", actor="tester")
    assert "dk-clarify" in _completed(Ledger(project), rid)
    resumed = FakeInvoker()
    run_pipeline(project, agent="claude", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-plan"


def test_reconcile_refuses_an_attempt_that_is_not_the_phases(project):
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    with pytest.raises(PipelineError, match="no dk-clarify attempt nope"):
        reconcile_phase(project, rid, "dk-clarify", "done", "r", actor="t", attempt="nope")


def test_answer_not_implicitly_reused_on_next_attempt(project):
    rid, _ = run_pipeline(project, agent="claude", invoke=BoundaryInvoker())
    run_pipeline(project, agent="claude", resume_run_id=rid, answer="private answer", invoke=BoundaryInvoker())
    inv = BoundaryInvoker()
    run_pipeline(project, agent="claude", resume_run_id=rid, invoke=inv)
    assert '"operator_answer": null' in inv.bodies[0]
    assert "private answer" not in inv.bodies[0]


def test_memory_updates_shipped_stage_heading(project):
    from dkify.pipeline.clarification import project_memory
    path = project / ".dk/specs/001-auto/memory/context.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Feature\n\n## Current Stage\n\nplan\n\n## Important Context\n\nKeep me.\n")
    project_memory(project, "001-auto", "p", "dk-clarify", "c", "blocked", "Question?")
    text = path.read_text()
    assert "\nplan\n" not in text
    assert "Keep me." in text


def test_preflight_refusal_closes_parent_with_actionable_boundary(project):
    from dkify.agents.runtime import UnsupportedInvocation
    def refused(*args, **kwargs):
        raise UnsupportedInvocation("Configure goose.provider and goose.model")
    rid, outcomes = run_pipeline(project, agent="goose", invoke=refused)
    assert outcomes[-1].status == "blocked"
    parent = Ledger(project).load(rid)
    assert parent["outcome"] == "blocked"
    assert "goose.provider" in parent["blockers"][0]
    assert "no agent process started" in outcomes[-1].detail


# ---------- adopt: a feature an interrupted specify left behind (#244) ----------

def _interrupted_specify(project, feature="001-partial"):
    """Specify dies after create-new-feature.sh made the directory and written its
    stub spec.md, before any result: the ledger holds a `no_result` attempt with no
    feature and no files. `create-new-feature.sh:125-132` always writes this stub
    (`# Feature: <name>`, the description, `*Generated by dk on ...*`) before the
    agent does anything, so this is what an interrupted specify really leaves behind
    -- not an absent spec.md."""
    def partial(agent, command, **kwargs):
        feature_dir = project / ".dk/specs" / feature
        feature_dir.mkdir(parents=True)
        (feature_dir / "spec.md").write_text(
            f"# Feature: {feature}\n\nOriginal\n\n---\n\n"
            f"*Generated by dk on {utc_now().isoformat()}*\n"
        )
        run = Run(run_id=make_run_id(command, agent), command=command,
                  parent_run_id=kwargs["parent_run_id"], outcome="no_result")
        Ledger(project).save(run)
        return _Completed(run)
    rid, _ = run_pipeline(project, agent="goose", brief="Original", invoke=partial)
    return rid


def _spec_attempts(project, rid):
    ledger = Ledger(project)
    return [ledger.load(r["run_id"]) for r in ledger.children(rid) if r["command"] == "dk-specify"]


def test_adopt_then_resume_starts_at_clarify_and_creates_no_second_feature(project):
    """The #244 dead end, end to end. Without adopt, resume refuses ("unacknowledged
    prior work") and reconcile cannot see the hand-written spec."""
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Hand-written spec\n\n## Summary\n\nWritten by hand.\n")

    adopted = adopt_feature(project, rid, ".dk/specs/001-partial",
                            reason="specify was interrupted; spec written by hand", actor="tester")

    # spec.md proves specify, not clarify: a spec with no Clarifications section
    # leaves clarify for resume to run.
    assert adopted == ["dk-specify"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert "dk-specify" not in _commands(resumed)
    assert _commands(resumed)[0] == "dk-clarify"
    assert dict(resumed.calls)["dk-clarify"] == "001-partial"
    assert sorted(p.name for p in (project / ".dk/specs").iterdir()) == ["001-partial"]


def test_adopt_writes_the_feature_into_the_interrupted_attempt_with_an_audit(project):
    rid = _interrupted_specify(project)
    spec = project / ".dk/specs/001-partial/spec.md"
    spec.write_text("# Hand-written spec\n\n## Summary\n\nWritten by hand.\n")

    adopt_feature(project, rid, "001-partial", reason="hand-written", actor="tester")

    [attempt] = _spec_attempts(project, rid)
    assert attempt["outcome"] == "done"
    assert attempt["result"]["payload"]["feature"] == "001-partial"
    audit = attempt["result"]["reconciliations"][-1]
    assert audit["actor"] == "tester"
    assert audit["reason"] == "hand-written"
    assert audit["outcome"] == "done"
    assert audit["artifact"] == ".dk/specs/001-partial/spec.md"
    assert audit["sha256"] == hashlib.sha256(spec.read_bytes()).hexdigest()
    # The projection is repaired, as reconcile does.
    assert json.loads(Ledger(project).run_path(attempt["run_id"]).read_text())["outcome"] == "done"


def test_adopt_creates_an_audited_attempt_when_specify_never_started(project):
    rid = make_run_id("dk-auto", "goose")
    Ledger(project).save(Run(run_id=rid, command="dk-auto"))
    feature = project / ".dk/specs/004-manual"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n\n## Summary\n\nWritten by hand.\n")

    assert adopt_feature(project, rid, ".dk/specs/004-manual", reason="manual", actor="tester") == ["dk-specify"]

    [attempt] = _spec_attempts(project, rid)
    assert attempt["result"]["reported_outcome"] == "adopted"
    assert attempt["result"]["payload"]["feature"] == "004-manual"
    assert attempt["result"]["reconciliations"][-1]["actor"] == "tester"
    # #244 finding 3: one instant for both, not a fresh `utc_now()` per field -- a
    # freshly created adopted attempt must never look like it ended before it started.
    assert attempt["started_at"] == attempt["ended_at"]


def test_adopt_stops_at_the_first_missing_artifact(project):
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build\n")   # plan.md is missing

    adopted = adopt_feature(project, rid, "001-partial", reason="hand-written", actor="tester")

    assert adopted == ["dk-specify", "dk-clarify"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-plan"


def test_adopt_walks_every_present_artifact_and_leaves_graph_to_resume(project):
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "plan.md").write_text("# Plan\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build the feature — `src/app.py`\n")

    adopted = adopt_feature(project, rid, "001-partial", reason="all by hand", actor="tester")

    # graph.json lives in .dk/graph/, never in the feature directory, so adoption
    # always stops before dk-graph.
    assert adopted == ["dk-specify", "dk-clarify", "dk-plan", "dk-tasks"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-graph"


def test_adopt_twice_records_nothing_new(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n\n## Summary\n\nWritten by hand.\n")
    adopt_feature(project, rid, "001-partial", reason="first", actor="tester")

    assert adopt_feature(project, rid, "001-partial", reason="again", actor="tester") == []
    [attempt] = _spec_attempts(project, rid)
    assert [a["reason"] for a in attempt["result"]["reconciliations"]] == ["first"]


def test_adopt_refuses_a_different_feature_than_the_run_recorded(project):
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"},
                      artifacts={"dk-specify": [".dk/specs/001-first/spec.md"]})
    rid, _ = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    other = project / ".dk/specs/002-other"
    other.mkdir(parents=True)
    (other / "spec.md").write_text("# Other\n\n## Summary\n\nWritten by hand.\n")

    with pytest.raises(PipelineError, match="already has feature 001-first"):
        adopt_feature(project, rid, "002-other", reason="wrong one", actor="tester")


def test_adopt_does_not_close_an_unresolved_clarify_boundary(project):
    rid = make_run_id("dk-auto", "goose")
    ledger = Ledger(project)
    ledger.save(Run(run_id=rid, command="dk-auto"))
    ledger.save(Run(run_id=make_run_id("dk-specify", "goose"), command="dk-specify",
                    parent_run_id=rid, outcome="done", ended_at=utc_now(),
                    files_touched=[".dk/specs/003-open/spec.md"]))
    ledger.save(Run(run_id=make_run_id("dk-clarify", "goose"), command="dk-clarify",
                    parent_run_id=rid, outcome="blocked", ended_at=utc_now(),
                    blockers=["Which reviewer?"]))
    feature = project / ".dk/specs/003-open"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n")
    (feature / "plan.md").write_text("# Plan\n")

    result = adopt_feature(project, rid, "003-open", reason="try to skip", actor="tester")

    assert result == []
    assert result.stopped_at == "dk-clarify"
    assert "blocked" in result.reason.lower()


def test_adopt_stops_at_a_blocked_phase_instead_of_overriding_it(project):
    """Reviewer's probe (#244 finding 2): specify was adopted, resume ran clarify to
    done, plan then failed, and tasks came back `blocked` from `certify_refinement`
    even though it wrote tasks.md. The operator hand-writes plan.md and adopts again.
    `dk-plan` is fair to recover -- it merely failed -- but `dk-tasks` is `blocked` by
    a certification gate, and tasks.md existing on disk must never silently answer
    that gate's question. Adoption must stop at dk-tasks, not flip it to done."""
    rid = make_run_id("dk-auto", "goose")
    ledger = Ledger(project)
    ledger.save(Run(run_id=rid, command="dk-auto"))
    ledger.save(Run(run_id=make_run_id("dk-specify", "goose"), command="dk-specify",
                    parent_run_id=rid, outcome="done", ended_at=utc_now(),
                    files_touched=[".dk/specs/001-partial/spec.md"]))
    ledger.save(Run(run_id=make_run_id("dk-clarify", "goose"), command="dk-clarify",
                    parent_run_id=rid, outcome="done", ended_at=utc_now(),
                    files_touched=[".dk/specs/001-partial/spec.md"]))
    ledger.save(Run(run_id=make_run_id("dk-plan", "goose"), command="dk-plan",
                    parent_run_id=rid, outcome="failed", ended_at=utc_now(),
                    result={"summary": "model_error"}))
    tasks_run_id = make_run_id("dk-tasks", "goose")
    ledger.save(Run(run_id=tasks_run_id, command="dk-tasks",
                    parent_run_id=rid, outcome="blocked", ended_at=utc_now(),
                    result={"summary": "blocked by certify_refinement"},
                    files_touched=[".dk/specs/001-partial/tasks.md"]))
    feature = project / ".dk/specs/001-partial"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build\n")
    (feature / "plan.md").write_text("# Plan\n")   # the operator hand-writes this

    result = adopt_feature(project, rid, "001-partial", reason="recover plan", actor="tester")

    assert result == ["dk-plan"]
    assert result.stopped_at == "dk-tasks"
    assert "blocked" in result.reason.lower()
    assert "certify_refinement" in result.reason
    tasks_attempt = ledger.load(tasks_run_id)
    assert tasks_attempt["outcome"] == "blocked"


def test_adopt_ends_silently_past_the_last_adoptable_phase_even_if_dk_graph_is_blocked(project):
    """The blocked-phase guard exists to protect an operator's answer to a question
    dk-clarify/dk-plan/dk-tasks asked -- it has no business firing for dk-graph, which
    is outside `_ADOPTABLE` and never adopted at all. Once every adoptable phase is
    done, adoption must end the same way `_adoptable_artifact`'s docstring says it
    always does for graph and beyond: silently, with nothing to report -- not stop and
    report dk-graph as blocked (#244 follow-up)."""
    rid = make_run_id("dk-auto", "goose")
    ledger = Ledger(project)
    ledger.save(Run(run_id=rid, command="dk-auto"))
    for command in ("dk-specify", "dk-clarify", "dk-plan", "dk-tasks"):
        ledger.save(Run(run_id=make_run_id(command, "goose"), command=command,
                        parent_run_id=rid, outcome="done", ended_at=utc_now(),
                        files_touched=[".dk/specs/001-partial/spec.md"]))
    ledger.save(Run(run_id=make_run_id("dk-graph", "goose"), command="dk-graph",
                    parent_run_id=rid, outcome="blocked", ended_at=utc_now(),
                    result={"summary": "blocked by something unrelated to adoption"}))
    feature = project / ".dk/specs/001-partial"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")

    result = adopt_feature(project, rid, "001-partial", reason="nothing left to adopt", actor="tester")

    assert result == []
    assert result.stopped_at is None
    assert result.reason is None


@pytest.mark.parametrize("spelling", ["001-partial", ".dk/specs/001-partial", ".dk/specs/001-partial/", "absolute"])
def test_adopt_accepts_a_name_a_relative_path_or_an_absolute_path(project, spelling):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n\n## Summary\n\nWritten by hand.\n")
    feature_dir = str(project / ".dk/specs/001-partial") if spelling == "absolute" else spelling

    assert adopt_feature(project, rid, feature_dir, reason="r", actor="tester") == ["dk-specify"]


def test_adopt_refuses_a_symlinked_feature(project, tmp_path_factory):
    rid = _interrupted_specify(project)
    outside = tmp_path_factory.mktemp("elsewhere")
    (outside / "spec.md").write_text("# Not ours\n")
    (project / ".dk/specs/002-link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(PipelineError, match="symlink"):
        adopt_feature(project, rid, ".dk/specs/002-link", reason="r", actor="tester")
    assert _spec_attempts(project, rid)[0]["outcome"] == "no_result"


@pytest.mark.parametrize("where", ["outside", "dotdot", "nested"])
def test_adopt_refuses_a_path_not_directly_under_specs(project, tmp_path_factory, where):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    outside = tmp_path_factory.mktemp("outside")
    (outside / "spec.md").write_text("# Not ours\n")
    (project / ".dk/specs/001-partial/memory").mkdir()
    (project / ".dk/specs/001-partial/memory/spec.md").write_text("# Nested\n")
    feature_dir = {"outside": str(outside),
                   "dotdot": ".dk/specs/../../elsewhere",
                   "nested": ".dk/specs/001-partial/memory"}[where]

    with pytest.raises(PipelineError, match="directly under .dk/specs/"):
        adopt_feature(project, rid, feature_dir, reason="r", actor="tester")
    assert _spec_attempts(project, rid)[0]["outcome"] == "no_result"


def test_adopt_refuses_a_typo_and_creates_nothing(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")

    with pytest.raises(PipelineError, match="no feature directory .dk/specs/001-partail"):
        adopt_feature(project, rid, ".dk/specs/001-partail", reason="r", actor="tester")
    assert not (project / ".dk/specs/001-partail").exists()
    assert _spec_attempts(project, rid)[0]["outcome"] == "no_result"


def test_adopt_refuses_a_feature_with_no_spec_file(project):
    rid = make_run_id("dk-auto", "goose")
    Ledger(project).save(Run(run_id=rid, command="dk-auto"))
    (project / ".dk/specs/001-partial").mkdir(parents=True)   # directory exists, spec.md was never written

    with pytest.raises(PipelineError, match="has no spec.md"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")


def test_adopt_refuses_an_empty_spec(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("   \n")

    with pytest.raises(PipelineError, match="spec.md is empty; write the spec before adopting"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")


def test_adopt_refuses_the_untouched_specify_stub(project):
    """create-new-feature.sh (templates/scripts/create-new-feature.sh:125-132) always
    writes a stub spec.md -- `# Feature: <name>`, the description, and a
    `*Generated by dk on ...*` trailer -- before the agent does anything. That stub
    being on disk is not proof /dk-specify ran; it is what an interrupted specify
    really leaves behind (#244 finding 1)."""
    rid = _interrupted_specify(project)   # writes exactly that stub, untouched

    with pytest.raises(PipelineError, match="still the stub create-new-feature.sh generated"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")


@pytest.mark.parametrize("spec_text", [
    "# Login feature\n\nUsers can log in...\n- must hash passwords\n",
    "# Login\n\n# Requirements\n...\n# Acceptance criteria\n...\n",
])
def test_adopt_accepts_a_real_spec_without_a_double_hash_heading(project, spec_text):
    """The old stub check treated any spec.md without a `## ` heading as a stub, which
    refused real hand-written specs that use `#` sub-headings or plain bullet lists
    instead of `## ` sections. Only the untouched create-new-feature.sh stub -- first
    non-blank line `# Feature: ...`, last non-blank line `*Generated by dk on ...*` --
    is a stub now; anything else is a real spec (#244 follow-up)."""
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text(spec_text)

    adopted = adopt_feature(project, rid, "001-partial", reason="hand-written", actor="tester")

    assert adopted == ["dk-specify"]


def test_adopt_still_refuses_a_stub_with_one_extra_line_inserted(project):
    """Inserting a line of real content between the stub's header and trailer must not
    smuggle it past the stub check: only the first and last non-blank lines decide,
    and this text still opens with `# Feature: ...` and closes with the generated
    trailer, so it is still exactly the case the check exists to catch."""
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text(
        f"# Feature: 001-partial\n\nOriginal\n\nOne more real sentence about scope.\n\n---\n\n"
        f"*Generated by dk on {utc_now().isoformat()}*\n"
    )

    with pytest.raises(PipelineError, match="still the stub create-new-feature.sh generated"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")


@pytest.mark.parametrize("reason", ["", "   "])
def test_adopt_requires_a_reason(project, reason):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")

    with pytest.raises(PipelineError, match="non-empty reason"):
        adopt_feature(project, rid, "001-partial", reason=reason, actor="tester")


@pytest.mark.parametrize("kind", ["missing", "not-a-pipeline"])
def test_adopt_refuses_an_unknown_run(project, kind):
    rid = "nope"
    if kind == "not-a-pipeline":
        rid = make_run_id("dk-plan", "goose")
        Ledger(project).save(Run(run_id=rid, command="dk-plan"))
    feature = project / ".dk/specs/001-partial"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n")

    with pytest.raises(PipelineError, match=f"no dk-auto pipeline run {rid}"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")


def test_adopt_never_adopts_a_stray_graph_json_in_the_feature_directory(project):
    """graph.json belongs in .dk/graph/. One left in the feature directory is not proof
    the graph phase ran, and adopting it would let resume skip a graph that does not exist."""
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "plan.md").write_text("# Plan\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build the feature — `src/app.py`\n")
    (feature / "graph.json").write_text("{}\n")

    adopted = adopt_feature(project, rid, "001-partial", reason="all by hand", actor="tester")

    assert adopted == ["dk-specify", "dk-clarify", "dk-plan", "dk-tasks"]
    assert not [r for r in Ledger(project).children(rid) if r["command"] == "dk-graph"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-graph"


def test_resume_after_interrupted_specify_names_adopt_as_the_fix(project):
    rid = _interrupted_specify(project)
    def never(*args, **kwargs):
        pytest.fail("Must not start another non-idempotent specify")
    with pytest.raises(PipelineError, match=rf"dkify auto adopt {rid} --feature"):
        run_pipeline(project, agent="goose", resume_run_id=rid, invoke=never)


def test_interrupted_specify_outcome_names_adopt(project):
    def partial(agent, command, **kwargs):
        (project / ".dk/specs/001-partial").mkdir(parents=True)
        run = Run(run_id=make_run_id(command, agent), command=command,
                  parent_run_id=kwargs["parent_run_id"], outcome="no_result")
        Ledger(project).save(run)
        return _Completed(run)
    rid, outcomes = run_pipeline(project, agent="goose", brief="Original", invoke=partial)
    assert outcomes[0].status == "blocked"
    assert f"dkify auto adopt {rid} --feature" in outcomes[0].detail


def test_cli_adopt_records_the_invoking_user(project, monkeypatch):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n\n## Summary\n\nWritten by hand.\n")
    monkeypatch.setattr("getpass.getuser", lambda: "operator")

    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", ".dk/specs/001-partial",
                                 "--reason", "spec written by hand"])

    out = " ".join(result.output.split())   # Rich wraps at the terminal width
    assert result.exit_code == 0, result.output
    assert "adopted dk-specify" in out
    assert f"dkify auto resume {rid}" in out
    [attempt] = _spec_attempts(project, rid)
    assert attempt["result"]["reconciliations"][-1]["actor"] == "operator"


def test_cli_adopt_explains_the_stop_reason_instead_of_saying_nothing_new(project):
    """#244 finding 5: the hand-written spec has no `## Clarifications` section, so
    adoption always stops at dk-clarify. The operator still has work to do there --
    that is not "nothing new" -- so the second call must say why it stopped."""
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n\n## Summary\n\nWritten by hand.\n")
    args = ["auto", "adopt", rid, "--feature", "001-partial", "--reason", "hand-written"]
    assert runner.invoke(app, args).exit_code == 0

    result = runner.invoke(app, args)

    out = " ".join(result.output.split())
    assert result.exit_code == 0
    assert "Nothing new to adopt" not in out
    assert "stopped at dk-clarify" in out
    assert "Clarifications" in out
    assert "dkify auto reconcile" in out


def test_cli_adopt_still_says_nothing_new_once_every_adoptable_phase_is_recorded(project):
    """Once specify/clarify/plan/tasks are all recorded, adoption always stops before
    dk-graph -- by design, never adopted -- and that genuinely is nothing new."""
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "plan.md").write_text("# Plan\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build\n")
    args = ["auto", "adopt", rid, "--feature", "001-partial", "--reason", "hand-written"]
    assert runner.invoke(app, args).exit_code == 0

    result = runner.invoke(app, args)

    assert result.exit_code == 0
    assert "Nothing new to adopt" in " ".join(result.output.split())


def test_status_reports_an_adopted_existing_attempt_as_adopted_not_a_run(project):
    """#244 finding 6: adopting the interrupted specify attempt flips it to `done`,
    but no agent process ran it. `auto status` must say `adopted`, not blank."""
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n\n## Summary\n\nWritten by hand.\n")
    adopt_feature(project, rid, "001-partial", reason="hand-written", actor="tester")

    [attempt] = _spec_attempts(project, rid)
    assert attempt["result"]["reported_outcome"] == "adopted"
    assert attempt["result"]["summary"]

    result = runner.invoke(app, ["auto", "status", rid])
    out = " ".join(result.output.split())
    assert result.exit_code == 0, result.output
    assert "adopted" in out


def test_adopt_says_what_it_walked_and_records_the_feature_on_the_run(project):
    """#350 items 1 and 2: adopting past the named feature is announced, with the
    artifact behind each phase, and the parent (the status header) gets the feature."""
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "plan.md").write_text("# Plan\n")

    help_text = " ".join(runner.invoke(app, ["auto", "adopt", "--help"]).output.split())
    assert "every following phase whose artifact is already in the feature directory" in help_text
    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", "001-partial", "--reason", "by hand"])

    out = " ".join(result.output.split())
    assert result.exit_code == 0, result.output
    assert "dk-plan (.dk/specs/001-partial/plan.md)" in out
    assert "every phase whose artifact is already present" in out
    assert Ledger(project).load(rid)["feature"] == "001-partial"
    header = runner.invoke(app, ["auto", "status", rid]).output.strip().splitlines()[0]
    assert "001-partial" in header


def test_reconcile_and_adopt_are_told_apart_and_a_run_attempt_is_not_called_agentless(project):
    """#350 item 3 and its follow-ups: status says `reconciled` for a reconciled phase and
    `adopted` for an adopted one; the ledger records which action; an adopted attempt an
    agent really started is never described as "no agent process ran"; and resume's
    skip line agrees with status."""
    inv = FakeInvoker(outcomes={"dk-plan": "model_error", "dk-tasks": "model_error"})
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    plan = reconcile_phase(project, rid, "plan", "done", "reviewed the plan", actor="tester")
    assert Ledger(project).load(plan)["result"]["reconciliations"][-1]["action"] == "reconcile"

    adopt_feature(project, rid, "001-auto", reason="tasks written by the agent", actor="tester")
    tasks = [r for r in Ledger(project).children(rid) if r["command"] == "dk-tasks"][-1]
    summary = Ledger(project).load(tasks["run_id"])["result"]["summary"]
    assert "no agent process ran" not in summary
    assert "tasks written by the agent" in summary

    status = runner.invoke(app, ["auto", "status", rid])
    rows = {m.group(1): line for line in status.output.splitlines()
            if (m := re.match(r"\W*(dk-[a-z]+)\b", line))}
    assert "reconciled" in rows["dk-plan"] and "adopted" not in rows["dk-plan"]
    assert "adopted" in rows["dk-tasks"]

    _, outcomes = run_pipeline(project, agent="claude", resume_run_id=rid, invoke=FakeInvoker())
    skipped = {o.phase.command: o.detail for o in outcomes if o.status == "skipped"}
    assert "reconciled by an operator" in skipped["dk-plan"]
    assert "adopted by an operator" in skipped["dk-tasks"]


def test_cli_adopt_requires_reason(project):
    rid = _interrupted_specify(project)
    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", ".dk/specs/001-partial"])
    assert result.exit_code == 2
    assert "Missing option '--reason'" in result.output


def test_cli_adopt_reports_a_typo_and_exits_nonzero(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", ".dk/specs/001-partail",
                                 "--reason", "r"])
    assert result.exit_code == 1
    assert "Nothing was adopted" in " ".join(result.output.split())
    assert not (project / ".dk/specs/001-partail").exists()


# ---------- checkpoint commits (#351) ----------

def _git(project, *args):
    return subprocess.run(["git", *args], cwd=project, capture_output=True, text=True).stdout


@pytest.fixture
def no_git_identity(monkeypatch):
    """A machine with no git identity, as on a CI runner: no global or system config, and
    no guessing one from the hostname (which macOS git does and Linux git will not)."""
    import os
    base = int(os.environ.get("GIT_CONFIG_COUNT", "0") or 0)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv(f"GIT_CONFIG_KEY_{base}", "user.useConfigOnly")
    monkeypatch.setenv(f"GIT_CONFIG_VALUE_{base}", "true")
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(base + 1))


class _TagsPlan(FakeInvoker):
    """dk-plan adds a principle tag, as the real one does, without reporting the file."""

    def __call__(self, agent, command, **kwargs):
        if command == "dk-plan":
            tags = Path(kwargs["project_root"]) / ".dk/tags.yaml"
            tags.write_text(tags.read_text() + "\n# plan: added a tag\n")
        return super().__call__(agent, command, **kwargs)


def test_checkpoints_name_the_phase_and_commit_only_what_the_pipeline_wrote(project, no_git_identity):
    """#351 items 1, 3 and the follow-up: each checkpoint names its phase and run, covers
    `.dk/tags.yaml`, and leaves a user's unrelated file under `.dk/plans/` alone."""
    wip = project / ".dk/plans/my-notes.md"
    wip.write_text("unrelated work in progress\n")
    rid, _ = run_pipeline(project, agent="claude", invoke=_TagsPlan())

    log = _git(project, "log", "--format=%B%x00")
    plan = next(m for m in log.split("\0") if "checkpoint dk-plan artifacts" in m)
    assert f"Pipeline: {rid}" in plan and "Phase run: " in plan
    assert "checkpoint dk-specify artifacts" in log
    tracked = _git(project, "ls-files").split()
    assert ".dk/specs/001-auto/plan.md" in tracked and ".dk/specs/001-auto/tasks.md" in tracked
    assert ".dk/tags.yaml" in tracked
    assert ".dk/plans/my-notes.md" not in tracked
    assert "# plan: added a tag" in _git(project, "show", "HEAD:.dk/tags.yaml")


def test_reconcile_and_adopt_checkpoint_what_they_verified(project, no_git_identity):
    """#351 item 2: a phase recovered by an operator is protected like one that finished."""
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"})
    rid, _ = run_pipeline(project, agent="claude", invoke=inv)
    assert ".dk/specs/001-auto/plan.md" not in _git(project, "ls-files").split()

    reconcile_phase(project, rid, "plan", "done", "reviewed the plan", actor="tester")
    assert ".dk/specs/001-auto/plan.md" in _git(project, "ls-files").split()
    assert "checkpoint dk-plan (reconciled) artifacts" in _git(project, "log", "-1", "--format=%s")

    other = _interrupted_specify(project, feature="002-partial")
    (project / ".dk/specs/002-partial/spec.md").write_text("# Spec\n\n## Summary\n\nBy hand.\n")
    assert adopt_feature(project, other, "002-partial", reason="by hand", actor="tester") == ["dk-specify"]
    assert ".dk/specs/002-partial/spec.md" in _git(project, "ls-files").split()
    assert "checkpoint dk-specify (adopted) artifacts" in _git(project, "log", "-1", "--format=%s")


def test_a_failed_checkpoint_is_reported_not_swallowed(project, capsys):
    """#351 item 4: a checkpoint that cannot commit warns, and the phase still succeeds."""
    hook = project / ".git/hooks/pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\necho refused by hook >&2\nexit 1\n")
    hook.chmod(0o755)
    _, outcomes = run_pipeline(project, agent="claude", invoke=FakeInvoker())
    assert all(o.status in ("done", "skipped") for o in outcomes)
    err = capsys.readouterr().err
    assert "dkify auto: warning: checkpoint after dk-specify was not committed" in err


def _wip_repo(project):
    """A committed baseline, then the user's uncommitted work next to a phase's output."""
    (project / "src").mkdir(exist_ok=True)
    (project / "src/app.py").write_text("v1\n")
    (project / ".dk/specs/001-x").mkdir(parents=True)
    (project / ".dk/specs/001-x/spec.md").write_text("# Spec\n")
    (project / ".dk/plans/notes.md").write_text("notes v1\n")
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"],
                   cwd=project, capture_output=True)
    (project / "src/app.py").write_text("user WIP\n")
    (project / "src/new_wip.py").write_text("untracked WIP\n")
    (project / ".dk/plans/notes.md").write_text("user notes WIP\n")
    (project / ".dk/specs/001-x/plan.md").write_text("# Plan\n")


@pytest.mark.parametrize("reported", [
    ["src/app.py"], ["src/new_wip.py"], ["src"], [".dk/plans/notes.md"], [".dk"], [".dk/specs/001-x"],
])
def test_a_checkpoint_never_commits_the_users_work_in_progress(project, no_git_identity, reported):
    """#415 review: whatever a phase reports, a checkpoint stages only reported files in
    its feature directory (plus tags.yaml and the graph), never a directory's contents,
    and never the user's modified, untracked or `.dk/plans/` work."""
    from dkify.pipeline.auto import _commit_pipeline_artifacts
    _wip_repo(project)
    _commit_pipeline_artifacts(project, phase="dk-plan", run_id="p1", pipeline_id="P", feature="001-x",
                               reported=[*reported, ".dk/specs/001-x/plan.md"])
    committed = _git(project, "show", "--name-only", "--format=", "HEAD").split()
    assert ".dk/specs/001-x/plan.md" in committed
    assert not [p for p in committed if p.startswith(("src/", ".dk/plans/"))], committed
    status = _git(project, "status", "--porcelain")
    assert " M src/app.py" in status and "?? src/new_wip.py" in status and " M .dk/plans/notes.md" in status


class _SilentPlan(FakeInvoker):
    """dk-plan writes plan.md and reports nothing, as an agent may."""

    def __call__(self, agent, command, **kwargs):
        completed = super().__call__(agent, command, **kwargs)
        if command == "dk-plan":
            completed.run.files_touched = []
            Ledger(kwargs["project_root"]).save(completed.run)
        return completed


def test_a_phases_own_artifact_is_checkpointed_even_unreported(project, no_git_identity):
    """#415 review round 2: plan.md is protected because it is plan's artifact, not
    because the agent remembered to list it."""
    run_pipeline(project, agent="claude", invoke=_SilentPlan())
    plan_commit = _git(project, "log", "--format=%H", "--grep", "checkpoint dk-plan artifacts").split()[0]
    assert ".dk/specs/001-auto/plan.md" in _git(project, "show", "--name-only", "--format=", plan_commit).split()


def test_a_checkpoint_keeps_the_users_committer_and_falls_back_only_without_one(project, no_git_identity):
    """#415 review round 2: attribution mandates the author; the committer is the user's
    when git has one, and the project's identity only where git has none."""
    from dkify.pipeline.auto import _commit_pipeline_artifacts
    _wip_repo(project)
    _commit_pipeline_artifacts(project, phase="dk-plan", run_id="p1", pipeline_id="P", feature="001-x",
                               commands=("dk-plan",))
    assert _git(project, "log", "-1", "--format=%an|%cn|%ce").strip() == \
        "Dkify by Data Kinetic|Dkify by Data Kinetic|dkify@datakinetic.com"

    subprocess.run(["git", "config", "user.name", "Alice"], cwd=project)
    subprocess.run(["git", "config", "user.email", "alice@example.com"], cwd=project)
    (project / ".dk/specs/001-x/plan.md").write_text("# Plan v2\n")
    _commit_pipeline_artifacts(project, phase="dk-plan", run_id="p2", pipeline_id="P", feature="001-x",
                               commands=("dk-plan",))
    assert _git(project, "log", "-1", "--format=%an|%cn|%ce").strip() == \
        "Dkify by Data Kinetic|Alice|alice@example.com"


def test_a_checkpoint_without_git_warns_instead_of_crashing(project, monkeypatch, capsys):
    from dkify.pipeline.auto import _commit_pipeline_artifacts
    monkeypatch.setenv("PATH", "/nonexistent")
    _commit_pipeline_artifacts(project, phase="dk-plan", run_id="p1", pipeline_id="P", feature=None)
    assert "checkpoint after dk-plan was not committed" in capsys.readouterr().err


class _UnreportedGraph(FakeInvoker):
    def __call__(self, agent, command, **kwargs):
        if command == "dk-graph":
            from dkify.graph import build_graph, save_graph
            save_graph(kwargs["project_root"], build_graph(kwargs["project_root"]))
        return super().__call__(agent, command, **kwargs)


def test_the_graph_phase_checkpoints_the_graph_it_wrote(project, no_git_identity):
    """Bugbot on #415: graph.json lives outside the feature directory and a fresh graph
    is never stale, so the graph checkpoint itself must commit it, reported or not."""
    run_pipeline(project, agent="claude", invoke=_UnreportedGraph())
    assert ".dk/graph/graph.json" in _git(project, "ls-files").split()
    assert "checkpoint dk-graph artifacts" in _git(project, "log", "--format=%s")


# ---------- loop_until: no_high reads dk.findings.v1 (DK-OS item 20) ----------

def _analyze(outcomes):
    return next(o for o in outcomes if o.phase.command == "dk-analyze")


def test_analyze_without_a_findings_report_never_passes_no_high(project):
    inv = FakeInvoker(analyze_payloads=[{}, {}])
    rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    calls = [a for c, a in inv.calls if c == "dk-analyze"]
    assert len(calls) == 2
    assert not calls[0].endswith("--fix") and calls[1].endswith("--fix")
    assert _analyze(outcomes).status == "blocked"
    assert "payload.findings" in _analyze(outcomes).detail
    assert Ledger(project).load(rid)["outcome"] == "blocked"


def test_a_high_finding_loops_once_with_fix_then_passes(project):
    inv = FakeInvoker(analyze_payloads=[{"findings": [{"id": "A1", "severity": "high"}]},
                                        {"findings": []}])
    rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert _commands(inv).count("dk-analyze") == 2
    assert _analyze(outcomes).status == "done"
    assert Ledger(project).load(rid)["outcome"] == "done"


def test_medium_findings_pass_as_done_with_findings(project):
    inv = FakeInvoker(analyze_payloads=[{"findings": [{"id": "A2", "severity": "medium"}]}])
    rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert _commands(inv).count("dk-analyze") == 1
    assert _analyze(outcomes).status == "done_with_findings"
    record = Ledger(project).load(_analyze(outcomes).run_id)
    assert record["result"]["loop_until"]["met"] is True


def test_an_external_critical_finding_blocks_even_a_clean_model_report(project):
    class Jev(FakeInvoker):
        def __call__(self, agent, command, **kwargs):
            if command == "dk-analyze":
                d = Path(kwargs["project_root"]) / ".dk/specs/001-auto/findings"
                d.mkdir(parents=True, exist_ok=True)
                (d / "jev.json").write_text(json.dumps({
                    "schema": "dk.findings.v1", "source": "jev",
                    "findings": [{"id": "TS9", "severity": "critical"}]}))
            return super().__call__(agent, command, **kwargs)

    _, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=Jev())
    assert _analyze(outcomes).status == "blocked" and "TS9" in _analyze(outcomes).detail


def test_an_agent_reported_done_with_findings_is_still_gated(project):
    class SelfReported(FakeInvoker):
        def __call__(self, agent, command, **kwargs):
            completed = super().__call__(agent, command, **kwargs)
            if command == "dk-analyze":
                completed.run.outcome = "done_with_findings"
            return completed

    inv = SelfReported(analyze_payloads=[{"findings": [{"id": "A1", "severity": "critical"}]}] * 2)
    _, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert _analyze(outcomes).status == "blocked" and "A1" in _analyze(outcomes).detail


def test_external_findings_with_nothing_high_never_approve_or_skip_analyze(project):
    """Findings may BLOCK but never APPROVE (DK-OS-v3 T004: Jev passed what the judge
    caught). A clean external document written BEFORE analyze runs neither skips the
    analyze invocation nor stands in for its report: without payload.findings the phase
    still blocks, and the pipeline's outcome is not approved."""
    d = project / ".dk/specs/001-auto/findings"
    d.mkdir(parents=True, exist_ok=True)
    (d / "jev.json").write_text(json.dumps({
        "schema": "dk.findings.v1", "source": "jev",
        "findings": [{"id": "TS1", "severity": "low"}]}))
    inv = FakeInvoker(analyze_payloads=[{}, {}])
    rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert _commands(inv).count("dk-analyze") == 2
    assert _analyze(outcomes).status == "blocked"
    assert Ledger(project).load(rid)["outcome"] == "blocked"


# ---------- a crash between no_high loops must not let resume skip analyze ----------

def test_a_crash_between_no_high_loops_does_not_let_resume_skip_analyze(project):
    """Loop 1 reports a critical finding and the process dies before loop 2 starts. The
    unmet loop-1 row must not read as a completed phase, or resume skips analyze and the
    parent ends `done` with a critical finding outstanding."""
    critical = {"findings": [{"id": "A1", "severity": "critical"}]}

    class DiesBeforeLoopTwo(FakeInvoker):
        analyzed = False

        def __call__(self, agent, command, **kwargs):
            if command == "dk-analyze":
                if self.analyzed:
                    raise KeyboardInterrupt()
                self.analyzed = True
            return super().__call__(agent, command, **kwargs)

    with pytest.raises(KeyboardInterrupt):
        run_pipeline(project, agent="claude", brief="b.md",
                     invoke=DiesBeforeLoopTwo(analyze_payloads=[critical]))
    rid = Ledger(project).latest(command="dk-auto")["run_id"]
    loop_one = [r for r in Ledger(project).children(rid) if r["command"] == "dk-analyze"][-1]
    assert loop_one["outcome"] not in ("done", "done_with_findings")

    resumed = FakeInvoker(analyze_payloads=[critical, critical])
    run_pipeline(project, agent="claude", resume_run_id=rid, invoke=resumed)
    assert "dk-analyze" in _commands(resumed)
    assert Ledger(project).load(rid)["outcome"] != "done"


def test_completed_never_counts_an_unmet_loop_verdict(project):
    from dkify.pipeline.auto import _completed
    ledger = Ledger(project)
    rid = make_run_id("dk-auto", "claude")
    ledger.save(Run(run_id=rid, command="dk-auto", outcome="blocked"))
    ledger.save(Run(run_id=make_run_id("dk-analyze", "claude"), command="dk-analyze",
                    parent_run_id=rid, outcome="done_with_findings",
                    result={"loop_until": {"condition": "no_high", "met": False,
                                           "reason": "A1 (critical, dk-analyze)", "findings": []}}))
    assert "dk-analyze" not in _completed(ledger, rid)


# ---------- M3: final certification leaves a fresh graph behind ----------

class _GraphingInvoker(FakeInvoker):
    """dk-graph builds the real graph; `dk-analyze --fix` edits tasks.md structurally."""

    def __call__(self, agent, command, *, project_root, arguments="", **kwargs):
        completed = super().__call__(agent, command, project_root=project_root,
                                     arguments=arguments, **kwargs)
        if command == "dk-graph":
            from dkify.graph import build_graph, save_graph
            save_graph(project_root, build_graph(project_root))
        if command == "dk-analyze" and "--fix" in arguments.split():
            path = Path(project_root) / ".dk/specs/001-auto/tasks.md"
            path.write_text(path.read_text()
                            + "- [ ] T002 [needs:T001] Test the feature — `tests/test_app.py`\n")
        return completed


def test_a_fix_loop_does_not_leave_the_graph_stale(project):
    from dkify.graph import load_graph, staleness

    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=project, capture_output=True)
    inv = _GraphingInvoker(analyze_payloads=[{"findings": [{"id": "A1", "severity": "high"}]},
                                             {"findings": []}])
    rid, outcomes = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    assert Ledger(project).load(rid)["outcome"] == "done", outcomes

    graph = load_graph(project)
    assert staleness(project, graph) == [], "the --fix edit must not leave the graph stale"
    assert graph.node("task:001-auto/T002") is not None
    dirty = subprocess.run(["git", "status", "--porcelain", ".dk/graph"], cwd=project,
                           capture_output=True, text=True).stdout.strip()
    assert not dirty, f"the rebuilt graph is committed with the pipeline artifacts: {dirty}"
