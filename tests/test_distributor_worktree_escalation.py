"""DK-OS-v3 live run (dkify 6dba4e1): escalation in a worktree threw correct work away.

Five defects, one incident. Real git (worktrees, reset, preserve); the tool loop and the
judge are scripted, so no test here reaches a network. [NOLOG]
"""
import json
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

SRC = Path(__file__).resolve().parents[1] / "templates/scaffold-distributor/src"
sys.path.insert(0, str(SRC))

pytest.importorskip(
    "openai",
    reason='requires `pip install -e "templates/scaffold-distributor[dev]"`',
)

from dkd.config import DistributorConfig  # noqa: E402
from dkd.tasks import parse_tasks_md  # noqa: E402

FEATURE = "001-x"
ROW = "- [ ] T001 Add the packaging test (FR-002) — `tests/test_packaging.py`"
NIT_RULE = ("When every gate is green, inability to verify something from the diff alone "
            "is a nit, not a blocker; block only on concrete defects you can point to.")


def _git(root, *args):
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _project(tmp_path, *, gate_command="true", row=ROW):
    from dkify.pipeline.refinement import certify_refinement

    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "config", "user.email", "test@example.com")
    d = tmp_path / ".dk/specs" / FEATURE
    (d / "memory").mkdir(parents=True)
    (tmp_path / ".gitignore").write_text(".dk/runs/\n.dk/telemetry/\n.dk/dkify.sqlite*\n")
    (tmp_path / ".dk/config.yaml").write_text("name: test\nai: []\n")
    (tmp_path / ".dk/gates.yaml").write_text(yaml.safe_dump(
        {"gates": [{"name": "unit", "command": gate_command, "must_exit": 0, "timeout_s": 30}]}))
    (d / "spec.md").write_text(
        "# Spec\n## Clarifications\nAccepted.\n## Requirements\n"
        "- FR-001: The package builds.\n- FR-002: A packaging test proves the wheel imports.\n")
    (d / "plan.md").write_text("# Plan\nAdd a packaging test.\n")
    (d / "tasks.md").write_text(row + "\n")
    (d / "memory/blockers.md").write_text("# Blockers\n")
    certify_refinement(tmp_path, FEATURE, adopted=True)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    cfg = DistributorConfig.load(SRC.parents[1] / "scaffold/distributor.yaml")
    task = parse_tasks_md((d / "tasks.md").read_text(), feature=FEATURE)[0]
    return cfg, task


def _two_step_chain(cfg, task, root):
    from dkd.router import resolve_for_project, resolve_reviewer

    first = resolve_for_project(task, cfg, root)
    reviewer = cfg.registry.get(resolve_reviewer(task, first, cfg).alias)
    second = next(
        a for a in cfg.registry.aliases()
        if a != first.alias
        and not cfg.registry.get(a).is_reviewer_eligible
        and cfg.registry.get(a).family != reviewer.family
    )
    return replace(cfg, escalation_chain={task.kind: (first.alias, second)}), first.alias, second


def _result_path(kwargs):
    return Path(re.search(r"write (.+?/result.json) as JSON", kwargs["user_prompt"])[1])


def _done(kwargs):
    _result_path(kwargs).write_text(json.dumps({
        "schema": "dk.result.v1", "ok": True, "outcome": "done",
        "summary": "packaging test added", "blockers": []}))


def _verdict(approved, blockers=()):
    from dkd.telemetry.schema import ReviewerVerdict

    return ReviewerVerdict(model="review", score=5 if approved else 2, approved=approved,
                           blockers=list(blockers), nits=[])


BLOCKER = "test_packaging asserts on the sdist, not the wheel"


def _run_escalation_in_worktree(tmp_path, monkeypatch, *, second_attempt=None):
    """Attempt 1 writes an untracked test and is rejected; attempt 2 fixes it."""
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.escalation import run_with_escalation
    from dkd.git.worktree import create_worktree
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    main = tmp_path
    cfg, task = _project(main)
    cfg, first, second = _two_step_chain(cfg, task, main)
    wt = create_worktree(main, run_id="wt-T001")
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())
    seen = []

    def loop(**kwargs):
        root = kwargs["tool_ctx"].repo_root
        target = root / "tests/test_packaging.py"
        seen.append({
            "alias": kwargs["model"].alias,
            "prompt": kwargs["user_prompt"],
            "preexisting": target.exists(),
            "status": _git(root, "status", "--porcelain", "--untracked-files=all"),
        })
        kwargs["recorder"].event("tool_call", name="write_file", path="tests/test_packaging.py")
        target.parent.mkdir(exist_ok=True)
        if len(seen) == 1:
            target.write_text("def test_sdist():\n    assert 'sdist'\n")
        else:
            if second_attempt is not None:
                second_attempt(root)
            target.write_text("def test_wheel():\n    assert 'wheel'\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    verdicts = iter([_verdict(False, [BLOCKER]), _verdict(True)])
    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", lambda *a, **k: next(verdicts))
    esc = run_with_escalation(task=task, config=cfg, repo_root=wt.path,
                              runs_dir=main / ".dk/telemetry/runs", feature=FEATURE,
                              budget=Budget(None, {}), gate_root=main)
    return esc, seen, wt, (first, second)


# --- (1) the retry starts clean, sees what went wrong, and its edits count -----------------


def test_the_escalated_retry_in_a_worktree_lands_instead_of_no_changes(tmp_path, monkeypatch):
    esc, seen, _wt, (first, second) = _run_escalation_in_worktree(tmp_path, monkeypatch)
    assert [s["alias"] for s in seen] == [first, second]
    assert [a.outcome for a in esc.attempts] == ["reviewer_rejected", "done"], esc.final.run.error
    assert esc.final.commit_sha
    assert "tests/test_packaging.py" in esc.final.run.files_touched


def test_the_retry_starts_from_the_task_pre_state_with_the_prior_diff_and_blockers(
        tmp_path, monkeypatch):
    _esc, seen, _wt, _aliases = _run_escalation_in_worktree(tmp_path, monkeypatch)
    retry = seen[1]
    # Clean: attempt 1's untracked file was cleaned away before attempt 2 began.
    assert retry["preexisting"] is False
    assert "tests/test_packaging.py" not in retry["status"]
    # Context: the reviewer's blocker AND what attempt 1 actually wrote.
    assert BLOCKER in retry["prompt"]
    assert "+def test_sdist():" in retry["prompt"]
    assert "tests/test_packaging.py" in retry["prompt"]


def test_an_edit_to_a_file_already_untracked_at_start_counts_as_a_change(tmp_path):
    """(1b) defence in depth: the change detector compares contents, not git's diff."""
    from dkify.ledger import Run, utc_now
    from dkify.pipeline.implement import implement_task
    from dkify.pipeline.reviewer import ReviewConfig
    from dkify.runtime.invoke import Completed
    from dkify.runtime.result import Result

    _project(tmp_path)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_packaging.py").write_text("def test_sdist(): ...\n")

    def invoke(agent, command, **kwargs):
        (tmp_path / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        run = Run(run_id=kwargs.get("run_id") or "r-1b", command=command, agent=agent,
                  started_at=utc_now(), outcome="done")
        return Completed(run=run, result=Result(run_id=run.run_id, command=command, ok=True,
                                                outcome="done"), argv=[])

    outcome = implement_task(tmp_path, agent="dkd", feature=FEATURE, task_id="T001",
                             invoke=invoke, review_config=ReviewConfig(enabled=False))
    assert outcome.status == "done", outcome.detail
    assert "no changes outside pipeline files" not in outcome.detail


def test_the_serial_retry_reset_never_discards_preexisting_user_work(tmp_path, monkeypatch):
    """(1) in place: the reset is scoped to what the task itself touched."""
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.escalation import run_with_escalation
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    cfg, _first, _second = _two_step_chain(cfg, task, tmp_path)
    (tmp_path / "notes.txt").write_text("the user's own untracked notes\n")
    (tmp_path / "README.md").write_text("tracked\n")
    _git(tmp_path, "add", "README.md")
    _git(tmp_path, "commit", "-qm", "readme")
    (tmp_path / "README.md").write_text("tracked, with the user's uncommitted edit\n")
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())
    seen = []

    def loop(**kwargs):
        target = tmp_path / "tests/test_packaging.py"
        seen.append(target.exists())
        target.parent.mkdir(exist_ok=True)
        target.write_text(f"def test_{len(seen)}(): ...\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    verdicts = iter([_verdict(False, [BLOCKER]), _verdict(True)])
    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", lambda *a, **k: next(verdicts))
    esc = run_with_escalation(task=task, config=cfg, repo_root=tmp_path,
                              runs_dir=tmp_path / ".dk/telemetry/runs", feature=FEATURE,
                              budget=Budget(None, {}))
    assert seen == [False, False]
    assert esc.final.outcome == "done", esc.final.run.error
    assert (tmp_path / "notes.txt").read_text() == "the user's own untracked notes\n"
    assert (tmp_path / "README.md").read_text() == "tracked, with the user's uncommitted edit\n"


# --- (2) pipeline bookkeeping never lands in the task worktree -----------------------------


def test_a_rejection_blocker_lands_in_the_main_tree_not_the_worktree(tmp_path, monkeypatch):
    esc, _seen, wt, _aliases = _run_escalation_in_worktree(tmp_path, monkeypatch)
    main_blockers = (tmp_path / ".dk/specs" / FEATURE / "memory/blockers.md").read_text()
    wt_blockers = (wt.path / ".dk/specs" / FEATURE / "memory/blockers.md").read_text()
    assert BLOCKER in main_blockers
    assert BLOCKER not in wt_blockers
    assert esc.final.outcome == "done"


def test_a_retry_that_reverts_pipeline_bookkeeping_is_not_a_conflict(tmp_path, monkeypatch):
    """The incident: the retry reverted blockers.md as noise and the engine failed with
    `preexisting tracked work conflict`. Pipeline-owned paths are not user work."""
    blockers = Path(".dk/specs") / FEATURE / "memory/blockers.md"

    def revert(root):
        (root / blockers).write_text("# Blockers\n\n(cleaned up)\n")

    esc, _seen, _wt, _aliases = _run_escalation_in_worktree(
        tmp_path, monkeypatch, second_attempt=revert)
    assert esc.final.outcome == "done", esc.final.run.error
    assert "conflict" not in (esc.final.run.error or "")


def test_pipeline_owned_paths_are_excluded_from_the_conflict_check(tmp_path):
    from dkify.ledger import Run, utc_now
    from dkify.pipeline.implement import implement_task
    from dkify.pipeline.reviewer import ReviewConfig
    from dkify.runtime.invoke import Completed
    from dkify.runtime.result import Result

    _project(tmp_path)
    blockers = tmp_path / ".dk/specs" / FEATURE / "memory/blockers.md"
    blockers.write_text("# Blockers\n- B001 — from an earlier rejected attempt\n")

    def invoke(agent, command, **kwargs):
        blockers.write_text("# Blockers\n")  # the agent "tidies" the bookkeeping
        (tmp_path / "tests").mkdir(exist_ok=True)
        (tmp_path / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        run = Run(run_id=kwargs.get("run_id") or "r-2", command=command, agent=agent,
                  started_at=utc_now(), outcome="done")
        return Completed(run=run, result=Result(run_id=run.run_id, command=command, ok=True,
                                                outcome="done"), argv=[])

    outcome = implement_task(tmp_path, agent="dkd", feature=FEATURE, task_id="T001",
                             invoke=invoke, review_config=ReviewConfig(enabled=False))
    assert outcome.status == "done", outcome.detail


# --- (3) the judge sees the gates and the acceptance criteria ------------------------------


def test_the_judge_prompt_carries_gate_results_acceptance_and_the_nit_rule(tmp_path, monkeypatch):
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path, gate_command="echo '4 passed in 0.1s'")
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())
    prompts = []

    def loop(**kwargs):
        (tmp_path / "tests").mkdir(exist_ok=True)
        (tmp_path / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    def review(*args, prompt, **kwargs):
        prompts.append(prompt)
        return _verdict(True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", review)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature=FEATURE,
                          budget=Budget(None, {}))
    assert result.outcome == "done"
    (prompt,) = prompts
    assert "unit" in prompt and "exit 0" in prompt and "passed" in prompt
    assert "4 passed in 0.1s" in prompt
    assert ROW.lstrip("- [ ]") in prompt
    assert "FR-002: A packaging test proves the wheel imports." in prompt
    assert "FR-001" not in prompt  # only the lines the task row references
    assert NIT_RULE in prompt
    # The structured context the dkd adapter parses is intact and still last.
    context = json.loads(prompt.split("\n\nTask context:\n", 1)[1].split("\nObserved task-owned diff:\n")[0])
    assert context["task_id"] == "T001"


def test_the_engine_review_body_trims_and_redacts_gate_output(tmp_path):
    from dkify.ledger.schema import GateResult
    from dkify.pipeline.reviewer import ReviewConfig, review_task

    _project(tmp_path)
    bodies = []

    def invoke(agent, command, **kwargs):
        bodies.append(kwargs["body"])
        raise RuntimeError("stop after capturing the body")

    noisy = "x" * 10_000 + "\nAuthorization: Bearer abcdefghijklmnopqrstuvwxyz0123\nTAIL-MARKER\n"
    gates = [GateResult(name="lint", command="ruff", exit_code=0, stdout_tail="ok"),
             GateResult(name="unit", command="pytest", exit_code=0, stdout_tail=noisy)]
    review_task(tmp_path, ReviewConfig(enabled=True, agent="rev"), feature=FEATURE,
                task_id="T001", description=ROW, pre_sha=None, files=[], parent_run_id="p",
                invoke=invoke, gates=gates, acceptance="Task row: " + ROW)
    (body,) = bodies
    assert "lint" in body and "unit" in body
    assert "TAIL-MARKER" in body            # trimmed from the head, keeping the end
    assert "x" * 5_000 not in body          # ~2 KB per gate, not the whole log
    assert "abcdefghijklmnopqrstuvwxyz0123" not in body
    assert NIT_RULE in body
    assert "Task row: " + ROW in body
    json.loads(body.split("\n\nTask context:\n", 1)[1])


# --- (4) + (5) a preserved worktree is a working checkout; telemetry is in main ----------


def test_worktree_telemetry_is_written_under_the_main_root(tmp_path, monkeypatch):
    esc, _seen, wt, _aliases = _run_escalation_in_worktree(tmp_path, monkeypatch)
    runs = tmp_path / ".dk/telemetry/runs"
    for attempt in esc.attempts:
        transcript = runs / f"{attempt.run_id}.transcript.jsonl"
        assert transcript.is_file()
        assert transcript.read_text().strip(), f"{transcript.name} is a 0-line stub"
        assert (runs / f"{attempt.run_id}.json").is_file()
    assert not (wt.path / ".dk/telemetry/runs").exists()


def test_a_rejected_parallel_task_is_preserved_as_a_valid_recoverable_worktree(
        tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from dkd.agent.loop import LoopResult
    from dkd.agent.scheduler import Wave
    from dkd.budget import Budget
    from dkd.cli import _run_wave_parallel
    from dkd.telemetry.schema import TokenUsage
    from dkify.implement_cli import implement_app
    from dkify.ledger import Ledger
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    cfg = replace(cfg, escalation_chain={})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        root = kwargs["tool_ctx"].repo_root
        (root / "tests").mkdir(exist_ok=True)
        (root / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", lambda *a, **k: _verdict(False, [BLOCKER]))
    (res,) = _run_wave_parallel(
        Wave(phase_label="P", tasks=(task,), parallel=True), repo_root=tmp_path, config=cfg,
        feature=FEATURE, runs_dir=tmp_path / ".dk/telemetry/runs",
        principles=tmp_path / ".dk/memory/principles.md", allow_self_review=False,
        no_commit=False, budget=Budget(None, {}))
    assert res.outcome == "reviewer_rejected"

    record = Ledger(tmp_path).load(res.run_id)
    assert record is not None, "the worktree task's ledger record must reach the main root"
    preserved = Path(record["worktree"])
    branch = record["result"]["recovery"]["branch"]
    assert preserved.is_dir()
    assert subprocess.run(["git", "-C", str(preserved), "status"],
                          capture_output=True).returncode == 0
    log = _git(preserved, "log", "-1", "--format=%an <%ae>%n%s", branch)
    assert log.startswith("Dkify by Data Kinetic <dkify@datakinetic.com>")
    assert "tests/test_packaging.py" in _git(preserved, "show", "--name-only", "--format=", branch)

    monkeypatch.chdir(tmp_path)
    out = CliRunner().invoke(implement_app, ["recover", res.run_id, "--adopt-file",
                                             "T001:tests/test_packaging.py"])
    assert out.exit_code == 0, out.output
    assert (tmp_path / "tests/test_packaging.py").read_text() == "def test_wheel(): ...\n"


# --- Fix round 1 ----------------------------------------------------------------------------


def _wave(tmp_path, monkeypatch, *, approve):
    from dkd.agent.loop import LoopResult
    from dkd.agent.scheduler import Wave
    from dkd.budget import Budget
    from dkd.cli import _run_wave_parallel
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    cfg = replace(cfg, escalation_chain={})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        root = kwargs["tool_ctx"].repo_root
        (root / "tests").mkdir(exist_ok=True)
        (root / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review",
                        lambda *a, **k: _verdict(True) if approve else _verdict(False, [BLOCKER]))
    (res,) = _run_wave_parallel(
        Wave(phase_label="P", tasks=(task,), parallel=True), repo_root=tmp_path, config=cfg,
        feature=FEATURE, runs_dir=tmp_path / ".dk/telemetry/runs",
        principles=tmp_path / ".dk/memory/principles.md", allow_self_review=False,
        no_commit=False, budget=Budget(None, {}))
    return res


def test_a_parallel_rejection_leaves_main_clean_and_the_next_wave_sees_the_blocker(
        tmp_path, monkeypatch):
    from dkd.git.worktree import create_worktree

    res = _wave(tmp_path, monkeypatch, approve=False)
    assert res.outcome == "reviewer_rejected"
    assert _git(tmp_path, "status", "--porcelain") == ""
    nxt = create_worktree(tmp_path, run_id="next-wave")
    assert BLOCKER in (nxt.path / ".dk/specs" / FEATURE / "memory/blockers.md").read_text()


def test_concurrent_blocker_records_get_unique_ids(tmp_path):
    import threading

    from dkify.pipeline.implement import record_blockers

    _project(tmp_path)
    start = threading.Barrier(16)

    def one(i):
        start.wait()
        record_blockers(tmp_path, FEATURE, [f"note number {i}"])

    threads = [threading.Thread(target=one, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    text = (tmp_path / ".dk/specs" / FEATURE / "memory/blockers.md").read_text()
    ids = re.findall(r"^- (B\d+) —", text, re.M)
    assert len(ids) == 16
    assert len(set(ids)) == 16


def test_a_successful_parallel_task_does_not_leave_a_stale_worktree_on_its_record(
        tmp_path, monkeypatch):
    from dkify.ledger import Ledger

    res = _wave(tmp_path, monkeypatch, approve=True)
    assert res.outcome == "done", res.run.error
    record = Ledger(tmp_path).load(res.run_id)
    assert record is not None
    assert not record.get("worktree")
    assert not (record.get("result") or {}).get("recovery")


def _invoke_editing(tmp_path, rel, content):
    from dkify.ledger import Run, utc_now
    from dkify.runtime.invoke import Completed
    from dkify.runtime.result import Result

    def invoke(agent, command, **kwargs):
        (tmp_path / rel).write_text(content)
        run = Run(run_id=kwargs.get("run_id") or "r-i2", command=command, agent=agent,
                  started_at=utc_now(), outcome="done")
        return Completed(run=run, result=Result(run_id=run.run_id, command=command, ok=True,
                                                outcome="done"), argv=[])
    return invoke


def test_in_place_an_edit_to_an_undeclared_preexisting_untracked_file_is_not_done(tmp_path):
    """#55 defect 2 must not come back through the content detector: a user editing their
    own untracked file mid-task is not the task's work outside an isolated worktree."""
    from dkify.pipeline.implement import implement_task
    from dkify.pipeline.reviewer import ReviewConfig

    # No declaration clause, so G3's "declared output not touched" cannot mask it.
    _project(tmp_path, row="- [ ] T001 Add a packaging test")
    (tmp_path / "notes.txt").write_text("the user's notes\n")
    outcome = implement_task(tmp_path, agent="dkd", feature=FEATURE, task_id="T001",
                             invoke=_invoke_editing(tmp_path, "notes.txt", "autosaved\n"),
                             review_config=ReviewConfig(enabled=False))
    assert outcome.status != "done"
    assert "notes.txt" in outcome.detail  # reported, not counted
    assert "notes.txt" not in _git(tmp_path, "log", "--all", "--name-only", "--format=")


def test_in_a_worktree_an_edit_to_a_preexisting_untracked_file_counts(tmp_path):
    from dkd.git.worktree import create_worktree
    from dkify.pipeline.implement import implement_task
    from dkify.pipeline.reviewer import ReviewConfig

    _project(tmp_path)
    wt = create_worktree(tmp_path, run_id="wt-i2")
    (wt.path / "tests").mkdir()
    (wt.path / "tests/test_packaging.py").write_text("def test_sdist(): ...\n")
    (wt.path / "helper.txt").write_text("before\n")
    outcome = implement_task(
        wt.path, agent="dkd", feature=FEATURE, task_id="T001", gate_root=tmp_path,
        invoke=_invoke_editing(wt.path, "tests/test_packaging.py", "def test_wheel(): ...\n"),
        review_config=ReviewConfig(enabled=False))
    assert outcome.status == "done", outcome.detail


def test_each_intermediate_attempt_is_snapshotted_to_a_ref(tmp_path, monkeypatch):
    esc, _seen, wt, _aliases = _run_escalation_in_worktree(tmp_path, monkeypatch)
    first = esc.attempts[0].run_id
    ref = f"refs/dkd/attempts/{first}"
    assert "def test_sdist" in _git(tmp_path, "show", f"{ref}:tests/test_packaging.py")
    assert ".dk/runs" not in _git(tmp_path, "show", "--name-only", "--format=", ref)
    summary = json.loads((tmp_path / ".dk/telemetry/runs" / f"{first}.json").read_text())
    assert ref in summary["error"]


def _serial_escalation(tmp_path, monkeypatch, *, first_attempt):
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.escalation import run_with_escalation
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    cfg, _first, _second = _two_step_chain(cfg, task, tmp_path)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())
    prompts = []

    def loop(**kwargs):
        prompts.append(kwargs["user_prompt"])
        (tmp_path / "tests").mkdir(exist_ok=True)
        (tmp_path / "tests/test_packaging.py").write_text(f"def test_{len(prompts)}(): ...\n")
        if len(prompts) == 1:
            first_attempt(tmp_path)
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    verdicts = iter([_verdict(False, [BLOCKER]), _verdict(True)])
    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", lambda *a, **k: next(verdicts))
    esc = run_with_escalation(task=task, config=cfg, repo_root=tmp_path,
                              runs_dir=tmp_path / ".dk/telemetry/runs", feature=FEATURE,
                              budget=Budget(None, {}))
    return esc, prompts


def test_a_refused_reset_is_not_described_as_a_reset(tmp_path, monkeypatch):
    def refuse(root):
        pass

    config = tmp_path / ".dk/config.yaml"

    def before(root):
        # Over the D022 file limit, so the in-place reset refuses.
        # (Bigger than the task file, so the snapshot's own D022 cap keeps the task file.)
        for i in range(3):
            (root / f"extra{i}.py").write_text("x = 1\n" * 20)

    monkeypatch.setattr("dkify.pipeline.implement.rollback_limits",
                        lambda root: {"max_files": 1, "max_bytes": 10**9,
                                      "protected_paths": set()})
    esc, prompts = _serial_escalation(tmp_path, monkeypatch, first_attempt=before)
    assert config.exists()
    retry = prompts[1]
    assert "DISCARDED" not in retry
    assert "NOT reset" in retry
    assert "+def test_1" in retry


def test_the_prior_diff_never_carries_the_users_pre_task_content(tmp_path, monkeypatch):
    def before(root):
        (root / "notes.txt").write_text("USER EDIT: private notes\nattempt addition\n")

    def setup_and_run():
        return _serial_escalation(tmp_path, monkeypatch, first_attempt=before)

    # The user's own untracked file and uncommitted tracked edit exist before the task.
    orig_project = _project

    def project_with_user_work(root, **kw):
        out = orig_project(root, **kw)
        (root / "notes.txt").write_text("USER EDIT: private notes\n")
        (root / "README.md").write_text("base\n")
        _git(root, "add", "README.md")
        _git(root, "commit", "-qm", "readme")
        (root / "README.md").write_text("base\nUSER EDIT: uncommitted\n")
        return out

    monkeypatch.setitem(globals(), "_project", project_with_user_work)
    esc, prompts = setup_and_run()
    retry = prompts[1]
    assert "+def test_1" in retry
    assert "USER EDIT" not in retry
    assert "attempt addition" not in retry  # an undeclared pre-existing file is excluded


def test_gate_output_containing_the_context_marker_does_not_break_the_judge(
        tmp_path, monkeypatch):
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path, gate_command="printf 'x\\n\\nTask context:\\nnot json\\n'")
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        (tmp_path / "tests").mkdir(exist_ok=True)
        (tmp_path / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", lambda *a, **k: _verdict(True))
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature=FEATURE,
                          budget=Budget(None, {}))
    assert result.outcome == "done", result.run.error


@pytest.mark.parametrize("secret", [
    "ghp_" + "a" * 36, "gho_" + "b" * 36, "ghs_" + "c" * 36,
    "github_pat_" + "11ABCDEFG0" + "d" * 50,
    "AKIA" + "ABCDEFGHIJKLMNOP", "ASIA" + "QRSTUVWXYZ234567",
    "xoxb-" + "123456789012-abcdefghijkl", "xoxp-" + "1234-5678-abcdefgh",
])
def test_the_shared_redaction_covers_common_token_shapes(secret):
    from dkd.telemetry.recorder import redact as dkd_redact
    from dkify.ledger.store import redact

    for fn in (redact, dkd_redact):
        assert secret not in fn(f"output: {secret} end")


def test_the_shared_redaction_masks_url_credentials_and_secret_env_values(monkeypatch):
    from dkd.telemetry.recorder import redact_text as dkd_redact
    from dkify.ledger.store import redact_text as redact

    monkeypatch.setenv("MY_SERVICE_TOKEN", "tok-value-9f8e7d")
    monkeypatch.setenv("DB_PASSWORD", "hunter2hunter2")
    monkeypatch.setenv("SHORT_KEY", "abc1234")  # 7 chars: left alone
    for fn in (redact, dkd_redact):
        out = fn("git clone https://alice:s3cretpass@example.com/r.git\n"
                 "token tok-value-9f8e7d pw hunter2hunter2 short abc1234")
        assert "https://alice:***@example.com/r.git" in out
        assert "s3cretpass" not in out
        assert "tok-value-9f8e7d" not in out
        assert "hunter2hunter2" not in out
        assert "abc1234" in out


# --- Fix round 2 ----------------------------------------------------------------------------


def test_url_credentials_with_an_empty_user_are_masked():
    from dkd.telemetry.recorder import redact as dkd_redact
    from dkify.ledger.store import redact

    for fn in (redact, dkd_redact):
        assert fn("redis://:hunter2hunter2@cache:6379/0") == "redis://:***@cache:6379/0"


def test_a_numeric_or_path_env_value_never_touches_the_ledger(tmp_path, monkeypatch):
    """The env-value scrub ran over serialized ledger JSON: `X_API_TOKEN=1048576` turned a
    number into REDACTED and `Ledger.save` raised; a path-valued one rewrote stored paths."""
    from dkify.ledger import Ledger, Run, utc_now

    _project(tmp_path)
    monkeypatch.setenv("X_API_TOKEN", "1048576")
    monkeypatch.setenv("X_MAX_TOKENS", "1048576")
    monkeypatch.setenv("MY_SECRET_HOME", str(tmp_path))
    run = Run(run_id="r-json", command="dk-implement", agent="dkd", started_at=utc_now(),
              ended_at=utc_now(), outcome="failed", turns=1048576,
              error=f"failed in {tmp_path}/wt after 1048576 tokens")
    Ledger(tmp_path).save(run, export=False)
    saved = Ledger(tmp_path).load("r-json")
    assert saved["turns"] == 1048576
    assert saved["error"] == f"failed in {tmp_path}/wt after 1048576 tokens"


def test_env_names_that_only_look_secret_are_not_scrubbed(monkeypatch):
    from dkd.telemetry.recorder import redact_text as dkd_redact
    from dkify.ledger.store import redact_text as redact

    values = {"UV_KEYRING_PROVIDER": "subprocess-provider", "SSH_KEY_TYPE": "ed25519-type",
              "KEYBOARD_LAYOUT": "us-international", "GH_TOKEN_FILE": "token-file-name",
              "X_MAX_TOKENS": "4096000000"}
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    text = " ".join(values.values())
    for fn in (redact, dkd_redact):
        assert fn(text) == text


def test_a_secret_env_value_in_gate_output_is_still_scrubbed(monkeypatch):
    from dkify.ledger.schema import GateResult
    from dkify.pipeline.reviewer import gate_evidence

    monkeypatch.setenv("DEPLOY_API_KEY", "q9x-Secret-Value-77")
    block = gate_evidence([GateResult(name="unit", command="pytest", exit_code=0,
                                      stdout_tail="using q9x-Secret-Value-77 ok")])
    assert "q9x-Secret-Value-77" not in block


PAR_ROWS = [
    "- [ ] T001 [P] Add module a — `src/a.py`",
    "- [ ] T002 [P] Add module b — `src/b.py`",
    "- [ ] T003 [P] Add module c — `src/c.py`",
]


def _parallel_wave(tmp_path, monkeypatch, *, reject=("T003",), before=None, ctx=None):
    """A `--parallel 3` wave over ADJACENT rows, real git worktrees, scripted models."""
    from dkd.agent.loop import LoopResult
    from dkd.agent.scheduler import Wave
    from dkd.budget import Budget
    from dkd.cli import _run_wave_parallel
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, _task = _project(tmp_path, row="\n".join(PAR_ROWS))
    cfg = replace(cfg, escalation_chain={})
    tasks = parse_tasks_md((tmp_path / ".dk/specs" / FEATURE / "tasks.md").read_text(),
                           feature=FEATURE)
    if before:
        before(tmp_path)
    base = _git(tmp_path, "rev-parse", "HEAD").strip()
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        root = kwargs["tool_ctx"].repo_root
        tid = re.search(r"id: (T\d+)", kwargs["system_prompt"])[1]
        (root / "src").mkdir(exist_ok=True)
        (root / f"src/{'abc'[int(tid[-1]) - 1]}.py").write_text(f"# {tid}\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    def review(*args, prompt, **kwargs):
        context = json.loads(prompt.rsplit("\n\nTask context:\n", 1)[1]
                             .split("\nObserved task-owned diff:\n")[0])
        if context["task_id"] in reject:
            return _verdict(False, [f"{context['task_id']}: {BLOCKER}"])
        return _verdict(True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", review)
    if ctx is not None:
        ctx.update(cfg=cfg, tasks=tasks)
    results = _run_wave_parallel(
        Wave(phase_label="P", tasks=tuple(tasks), parallel=True), repo_root=tmp_path,
        config=cfg, feature=FEATURE, runs_dir=tmp_path / ".dk/telemetry/runs",
        principles=tmp_path / ".dk/memory/principles.md", allow_self_review=False,
        no_commit=False, budget=Budget(None, {}))
    return {r.run.task_id: r for r in results}, base


def test_a_parallel_wave_lands_linear_with_ticks_and_blockers_in_main(tmp_path, monkeypatch):
    from dkify.ledger import Ledger

    by_task, base = _parallel_wave(tmp_path, monkeypatch)
    assert by_task["T001"].outcome == "done", by_task["T001"].run.error
    assert by_task["T002"].outcome == "done", by_task["T002"].run.error
    assert by_task["T003"].outcome == "reviewer_rejected"
    assert _git(tmp_path, "log", "--merges", "--format=%H", f"{base}..HEAD") == ""
    commits = _git(tmp_path, "rev-list", f"{base}..HEAD").split()
    assert len(commits) == 3  # two task commits + one bookkeeping commit
    tasks_md = (tmp_path / ".dk/specs" / FEATURE / "tasks.md").read_text()
    assert "- [x] T001" in tasks_md and "- [x] T002" in tasks_md and "- [ ] T003" in tasks_md
    assert f"T003: {BLOCKER}" in (tmp_path / ".dk/specs" / FEATURE / "memory/blockers.md").read_text()
    assert _git(tmp_path, "status", "--porcelain") == ""
    for tid in ("T001", "T002"):
        res = by_task[tid]
        assert res.commit_sha in commits
        assert Ledger(tmp_path).load(res.run_id)["commit_sha"] == res.commit_sha
        summary = json.loads((tmp_path / ".dk/telemetry/runs" / f"{res.run_id}.json").read_text())
        assert summary["commit_sha"] == res.commit_sha
        assert f"Run-Id: {res.run_id}" in _git(tmp_path, "log", "-1", "--format=%B", res.commit_sha)


def test_a_users_unrelated_staged_change_survives_a_parallel_wave(tmp_path, monkeypatch):
    def stage_user_file(root):
        (root / "notes.txt").write_text("staged by the user\n")
        _git(root, "add", "notes.txt")

    by_task, _base = _parallel_wave(tmp_path, monkeypatch, reject=(), before=stage_user_file)
    assert [by_task[t].outcome for t in ("T001", "T002", "T003")] == ["done"] * 3
    assert _git(tmp_path, "diff", "--cached", "--name-only").split() == ["notes.txt"]
    tree = _git(tmp_path, "ls-tree", "-r", "--name-only", "HEAD")
    assert "src/a.py" in tree and "src/b.py" in tree and "notes.txt" not in tree


def test_in_place_the_retry_prompt_names_files_the_reset_left_alone(tmp_path, monkeypatch):
    orig_project = _project

    def project_with_notes(root, **kw):
        out = orig_project(root, **kw)
        (root / "notes.txt").write_text("the user's notes\n")
        return out

    def before(root):
        (root / "notes.txt").write_text("the user's notes\nedited by the attempt\n")

    monkeypatch.setitem(globals(), "_project", project_with_notes)
    _esc, prompts = _serial_escalation(tmp_path, monkeypatch, first_attempt=before)
    retry = prompts[1]
    assert "NOT reverted" in retry
    assert "`notes.txt`" in retry.split("NOT reverted", 1)[1].split("\n", 1)[0]
    assert "edited by the attempt" not in retry


def test_the_attempt_snapshot_skips_untracked_files_over_the_d022_limits(tmp_path, monkeypatch):
    def before(root):
        (root / "big.bin").write_bytes(b"x" * 5_000)

    monkeypatch.setattr("dkify.pipeline.implement.rollback_limits",
                        lambda root: {"max_files": 100, "max_bytes": 1_000,
                                      "protected_paths": set()})
    esc, _prompts = _serial_escalation(tmp_path, monkeypatch, first_attempt=before)
    first = esc.attempts[0].run_id
    names = _git(tmp_path, "show", "--name-only", "--format=", f"refs/dkd/attempts/{first}")
    assert "tests/test_packaging.py" in names
    assert "big.bin" not in names
    summary = json.loads((tmp_path / ".dk/telemetry/runs" / f"{first}.json").read_text())
    assert "big.bin" in summary["error"]


# --- Fix round 3 ----------------------------------------------------------------------------


def test_a_secret_env_value_never_reaches_the_gate_tails(tmp_path, monkeypatch):
    from dkify.pipeline.gates import GateSpec, run_gate

    monkeypatch.setenv("DEPLOY_API_KEY", "dk3-Gate-Secret-Value-42")
    result = run_gate(GateSpec(name="unit", command="echo dk3-Gate-Secret-Value-42; "
                               "echo dk3-Gate-Secret-Value-42 >&2", must_exit=0,
                               timeout_s=30), tmp_path)
    assert result.exit_code == 0
    assert "dk3-Gate-Secret-Value-42" not in result.stdout_tail + result.stderr_tail


def test_an_aws_shaped_secret_with_slashes_is_scrubbed(monkeypatch):
    from dkd.telemetry.recorder import redact_text as dkd_redact
    from dkify.ledger.store import redact_text as redact

    aws = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", aws)
    for fn in (redact, dkd_redact):
        assert aws not in fn(f"export {aws}")


def test_numeric_and_path_env_values_are_still_skipped(tmp_path, monkeypatch):
    from dkd.telemetry.recorder import redact_text as dkd_redact
    from dkify.ledger.store import redact_text as redact

    (tmp_path / "keys").mkdir()
    monkeypatch.setenv("A_API_TOKEN", "123456789")
    monkeypatch.setenv("B_SECRET", "/opt/secrets/dir")
    monkeypatch.setenv("C_SECRET", "~/private/thing")
    monkeypatch.setenv("D_SECRET", "./relative/thing")
    monkeypatch.setenv("E_SECRET", str(tmp_path / "keys"))
    text = f"123456789 /opt/secrets/dir ~/private/thing ./relative/thing {tmp_path / 'keys'}"
    for fn in (redact, dkd_redact):
        assert fn(text) == text


def test_a_task_that_raises_does_not_lose_the_waves_ticks(tmp_path, monkeypatch):
    """N2: a task raising (or Exit(2), or Ctrl-C) must not skip the bookkeeping for
    tasks the wave already merged."""
    import threading

    import dkd.escalation as escalation

    real = escalation.run_with_escalation
    merged_both = threading.Event()
    calls = []

    def flaky(*, task, **kwargs):
        if task.task_id == "T003":
            merged_both.wait(timeout=60)
            raise RuntimeError("T003 exploded")
        out = real(task=task, **kwargs)
        calls.append(task.task_id)
        if len(calls) == 2:
            merged_both.set()
        return out

    monkeypatch.setattr(escalation, "run_with_escalation", flaky)
    with pytest.raises(RuntimeError, match="T003 exploded"):
        _parallel_wave(tmp_path, monkeypatch, reject=())
    committed = _git(tmp_path, "show", f"HEAD:.dk/specs/{FEATURE}/tasks.md")
    assert "- [x] T001" in committed and "- [x] T002" in committed
    assert "- [ ] T003" in committed


def test_a_crash_before_bookkeeping_is_reconciled_by_the_next_walk(tmp_path, monkeypatch):
    """N2: a hard crash between merge-back and the bookkeeping commit leaves merged tasks
    unticked; the next walk ticks them and dispatches nothing."""
    from dkd.budget import Budget
    from dkd.cli import _walk_feature
    from dkify.graph import build_graph, save_graph
    import dkd.cli as cli
    import dkd.pipeline_adapter as adapter

    ctx = {}
    with monkeypatch.context() as m:
        m.setattr(cli, "_commit_wave_bookkeeping", lambda *a, **k: None)  # the "crash"
        by_task, _base = _parallel_wave(tmp_path, monkeypatch, reject=(), ctx=ctx)
    assert all(r.outcome == "done" for r in by_task.values())
    assert "- [x]" not in (tmp_path / ".dk/specs" / FEATURE / "tasks.md").read_text()
    save_graph(tmp_path, build_graph(tmp_path))

    dispatched = []
    monkeypatch.setattr(adapter, "run_loop", lambda **kw: dispatched.append(kw) or 1 / 0)
    _walk_feature(repo_root=tmp_path, config=ctx["cfg"], feature=FEATURE, tasks=ctx["tasks"],
                  parallel=3, allow_self_review=False, no_commit=False, dry_run=False,
                  budget=Budget(None, {}))
    assert dispatched == []
    committed = _git(tmp_path, "show", f"HEAD:.dk/specs/{FEATURE}/tasks.md")
    assert all(f"- [x] {t}" in committed for t in ("T001", "T002", "T003"))


def test_a_dirty_tasks_md_is_not_ticked_but_blockers_still_commit(tmp_path, monkeypatch):
    """N3: under --allow-dirty, a user-edited tasks.md is left alone, as the serial path
    does; blockers.md is pipeline-owned and still lands."""
    def dirty(root):
        path = root / ".dk/specs" / FEATURE / "tasks.md"
        path.write_text(path.read_text() + "<!-- the user's note -->\n")

    by_task, _base = _parallel_wave(tmp_path, monkeypatch, before=dirty)
    assert by_task["T001"].outcome == "done"
    tasks_md = (tmp_path / ".dk/specs" / FEATURE / "tasks.md").read_text()
    assert "<!-- the user's note -->" in tasks_md and "- [x]" not in tasks_md
    assert "- [x]" not in _git(tmp_path, "show", f"HEAD:.dk/specs/{FEATURE}/tasks.md")
    assert BLOCKER in _git(tmp_path, "show", f"HEAD:.dk/specs/{FEATURE}/memory/blockers.md")
    assert _git(tmp_path, "status", "--porcelain").strip() == f"M .dk/specs/{FEATURE}/tasks.md"


def test_an_in_place_rejection_commits_its_blockers_so_the_next_walk_can_start(
        tmp_path, monkeypatch):
    """`dkd run --task` and the sequential waves of a walk run in place. Their rejection
    blockers were appended to main's blockers.md and never committed, so the next walk
    refused with "working tree has uncommitted changes" (reported by DK-OS-v3)."""
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.cli import _run_one_inplace
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    cfg = replace(cfg, escalation_chain={})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        root = kwargs["tool_ctx"].repo_root
        (root / "tests").mkdir(exist_ok=True)
        (root / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        _done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", lambda *a, **k: _verdict(False, [BLOCKER]))
    res = _run_one_inplace(
        task, repo_root=tmp_path, config=cfg, feature=FEATURE,
        runs_dir=tmp_path / ".dk/telemetry/runs",
        principles=tmp_path / ".dk/memory/principles.md", allow_self_review=False,
        no_commit=False, budget=Budget(None, {}))
    assert res.outcome == "reviewer_rejected"
    # The rejected attempt's own work stays in the tree for review ("work preserved");
    # the pipeline's bookkeeping must not be left behind with it.
    assert "blockers.md" not in _git(tmp_path, "status", "--porcelain")
    assert BLOCKER in _git(tmp_path, "show", f"HEAD:.dk/specs/{FEATURE}/memory/blockers.md")


# --- dkify #312 round 4, Minor 1: an interrupted worktree reaches the ledger by its REAL id --


def test_record_retained_updates_an_existing_ledger_row(tmp_path):
    from dkd.agent.executor import record_retained
    from dkify.ledger import Ledger
    from dkify.store.runs import upsert_payload

    upsert_payload(tmp_path, {"run_id": "R-1", "command": "dk-implement", "kind": "task",
                              "task_id": "T001", "outcome": "failed"}, source="test")
    kept = tmp_path / ".dk/telemetry/runs/R-1/rejected"

    record_retained(tmp_path, "R-1", worktree=kept, branch="dkd/wt/p-1")

    record = Ledger(tmp_path).load("R-1")
    assert record["worktree"] == str(kept)
    assert record["result"]["recovery"] == {"branch": "dkd/wt/p-1", "worktree": str(kept)}
    assert record["outcome"] == "failed"  # updated in place, not replaced


def test_record_retained_keeps_the_attempt_the_engine_saved(tmp_path):
    """#259: the engine saves a rolled-back attempt to a ref and records it under
    `result.recovery`. Pointing the row at its worktree must not erase that."""
    from dkd.agent.executor import record_retained
    from dkify.ledger import Ledger
    from dkify.store.runs import upsert_payload

    saved = {"commit": "a" * 40, "ref": "refs/dkify/attempts/R-3/T001"}
    upsert_payload(tmp_path, {"run_id": "R-3", "command": "dk-implement", "kind": "task",
                              "task_id": "T001", "outcome": "gate_failed",
                              "result": {"recovery": dict(saved)}}, source="test")
    kept = tmp_path / ".dk/telemetry/runs/R-3/rejected"

    record_retained(tmp_path, "R-3", worktree=kept, branch="dkd/wt/p-3")

    recovery = Ledger(tmp_path).load("R-3")["result"]["recovery"]
    assert recovery == {**saved, "branch": "dkd/wt/p-3", "worktree": str(kept)}


def test_record_retained_writes_a_row_recover_can_list_when_none_exists(tmp_path, monkeypatch):
    """A task that never got as far as a ledger row of its own: `record_retained` used to
    return silently, leaving `recover` nothing to find."""
    from typer.testing import CliRunner

    from dkd.agent.executor import record_retained
    from dkify.implement_cli import implement_app
    from dkify.ledger import Ledger

    _git(tmp_path, "init", "-q", "-b", "main")
    kept = tmp_path / ".dk/telemetry/runs/p-2/rejected"

    kept.mkdir(parents=True)  # recover lists only work that still exists (#259)
    record_retained(tmp_path, "T007", worktree=kept, branch="dkd/wt/p-2", task_id="T007")

    record = Ledger(tmp_path).load("T007")
    assert record["command"] == "dk-implement" and record["kind"] == "task"
    assert record["task_id"] == "T007" and record["outcome"] == "interrupted"
    assert record["result"]["recovery"]["branch"] == "dkd/wt/p-2"
    monkeypatch.chdir(tmp_path)
    # The module console measured its width at import: 80 with no terminal (CI), which
    # squeezes the task id and the path out of the table. COLUMNS here would be too late.
    import dkify.implement_cli as implement_cli

    monkeypatch.setattr(implement_cli.console, "width", 400)
    out = CliRunner().invoke(implement_app, ["recover", "T007"])
    assert out.exit_code == 0, out.output
    assert "T007" in out.output and "rejected" in out.output


def test_a_parallel_task_that_crashes_is_recoverable_by_its_real_run_id(tmp_path, monkeypatch):
    """The agent crashes mid-task in its worktree: `_per_task`'s `except` preserves it —
    and now records it under the executor's real run id (the one it wrote into the
    worktree's admin dir before running anything), not the branch's placeholder, which
    no ledger row carries."""
    from typer.testing import CliRunner

    from dkd.agent.scheduler import Wave
    from dkd.budget import Budget
    from dkd.cli import _run_wave_parallel
    from dkd.git.worktree import worktree_run_id
    from dkify.implement_cli import implement_app
    from dkify.ledger import Ledger

    cfg, task = _project(tmp_path)
    cfg = replace(cfg, escalation_chain={})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    seen: dict[str, object] = {}

    def crashing_engine(project_root, **kwargs):
        # The engine got as far as the agent writing work, then died — no ledger row yet.
        seen["run_id"] = kwargs.get("run_id")
        (project_root / "tests").mkdir(exist_ok=True)
        (project_root / "tests/test_packaging.py").write_text("def test_wheel(): ...\n")
        raise RuntimeError("the agent process died")

    monkeypatch.setattr("dkify.pipeline.implement.implement_task", crashing_engine)
    with pytest.raises(RuntimeError, match="the agent process died"):
        _run_wave_parallel(
            Wave(phase_label="P", tasks=(task,), parallel=True), repo_root=tmp_path, config=cfg,
            feature=FEATURE, runs_dir=tmp_path / ".dk/telemetry/runs",
            principles=tmp_path / ".dk/memory/principles.md", allow_self_review=False,
            no_commit=False, budget=Budget(None, {}))

    (preserved,) = (tmp_path / ".dk/telemetry/runs").glob("*/rejected")
    run_id = worktree_run_id(preserved)
    assert run_id and preserved.parent.name == run_id
    assert seen["run_id"] == run_id  # the engine ran under the very id recorded up front
    assert "dk-implement" in run_id  # the ledger's id, not `make_run_id(task, "wt")`
    record = Ledger(tmp_path).load(run_id)
    assert record is not None and record["worktree"] == str(preserved)
    assert record["task_id"] == "T001"

    monkeypatch.chdir(tmp_path)
    out = CliRunner().invoke(implement_app, ["recover", run_id, "--adopt-file",
                                             "T001:tests/test_packaging.py"])
    assert out.exit_code == 0, out.output
    assert (tmp_path / "tests/test_packaging.py").read_text() == "def test_wheel(): ...\n"


def test_a_hard_killed_orphan_is_pruned_into_the_ledger_under_its_real_run_id(tmp_path):
    from dkd.git.worktree import create_worktree, prune_orphan_task_worktrees, record_worktree_run_id
    from dkify.ledger import Ledger

    _project(tmp_path)
    wt = create_worktree(tmp_path, run_id="placeholder-k", task_id="T001")
    record_worktree_run_id(wt.path, "2026-09-24T10-00-00Z-dk-implement-0123abcd")
    (wt.path / "work.py").write_text("x = 1\n")
    dead = subprocess.Popen(["true"])
    dead.wait()
    _git(tmp_path, "worktree", "unlock", str(wt.path))
    _git(tmp_path, "worktree", "lock", str(wt.path), "--reason", f"dkd pid={dead.pid} start= host=")

    assert prune_orphan_task_worktrees(tmp_path) == [wt.path]

    record = Ledger(tmp_path).load("2026-09-24T10-00-00Z-dk-implement-0123abcd")
    assert record is not None and record["task_id"] == "T001"
    kept = Path(record["worktree"])
    assert kept.name == "rejected" and (kept / "work.py").exists()
