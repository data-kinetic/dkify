"""DK-OS PR 4: what `dkify distributor run` hands dkd is what dkd actually does. [NOLOG]

The wrapper's argv is asserted in test_distributor.py. That alone does not prove the
acceptance check DK-OS-v3 runs — `dkify distributor run --feature f --parallel 2` runs a wide
wave in parallel — because an argv can be right and still be ignored. These tests run the real
dkd CLI in-process on the argv the wrapper built, against a real graph, and observe two tasks
in flight at once. Only the model call, the worktrees and the merge are stubbed.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

SRC = Path(__file__).resolve().parents[1] / "templates" / "scaffold-distributor" / "src"
sys.path.insert(0, str(SRC))

pytest.importorskip(
    "openai",
    reason='requires `pip install -e "templates/scaffold-distributor[dev]"`',
)

from dkify import distributor as dist  # noqa: E402
from dkify.cli import app  # noqa: E402

runner = CliRunner()

_TASKS = (
    "# Tasks: demo\n\n"
    "- [ ] T001 [P] Create the schema — `src/schema.py`\n"
    "- [ ] T002 [P] Add the client — `src/client.py`\n"
)


def _git(root: Path, *args: str) -> None:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def _project(tmp_path: Path, monkeypatch) -> Path:
    """A distributor-on project with two independent tasks, a certified refinement and a
    fresh graph, committed so dkd's clean-tree check passes without `--allow-dirty`."""
    from dkify.pipeline.refinement import certify_refinement

    monkeypatch.chdir(tmp_path)
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    result = runner.invoke(app, [
        "init", "p", "--ai", "claude", "--no-git", "--no-interactive", "--distributor", "on",
    ])
    assert result.exit_code == 0, result.output
    feature = tmp_path / ".dk" / "specs" / "001-demo"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n## Clarifications\nAccepted.\n")
    (feature / "plan.md").write_text("# Plan\nTwo files.\n")
    (feature / "tasks.md").write_text(_TASKS)
    certify_refinement(tmp_path, "001-demo", adopted=True)
    built = runner.invoke(app, ["graph", "build"])
    assert built.exit_code == 0, built.output
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def _dkd_in_process(monkeypatch) -> list[list[str]]:
    """Replace the wrapper's subprocess with the real dkd CLI, run in this process."""
    from dkd.cli import app as dkd_app

    seen: list[list[str]] = []
    real_run = subprocess.run  # `dist.subprocess` IS the subprocess module; git must stay real

    def run(cmd, **kwargs):
        argv = [str(c) for c in cmd]
        if Path(argv[0]).name != "dkd":
            return real_run(cmd, **kwargs)
        seen.append(argv)
        result = CliRunner().invoke(dkd_app, argv[1:])
        if result.exception and not isinstance(result.exception, SystemExit):
            raise result.exception
        return subprocess.CompletedProcess(argv, result.exit_code)

    real_popen = subprocess.Popen

    class _InProcess:
        """What the wrapper's `Popen` gets back for dkd: the walk has already run, in
        this process, by the time it asks — `pid` is ours, so it reads as same-group."""

        def __init__(self, argv: list[str]) -> None:
            self.pid = os.getpid()
            self.returncode = run(argv).returncode

        def wait(self) -> int:
            return self.returncode

        def send_signal(self, signum: int) -> None:
            pass

    def popen(cmd, *args, **kwargs):
        argv = [str(c) for c in cmd]
        if Path(argv[0]).name != "dkd":
            return real_popen(cmd, *args, **kwargs)
        return _InProcess(argv)

    # The wrapper spawns dkd with `Popen` so it can manage SIGINT while it waits (#312);
    # `subprocess.run` stays patched for anything else that shells out to dkd.
    monkeypatch.setattr(dist.subprocess, "run", run)
    monkeypatch.setattr(dist.subprocess, "Popen", popen)
    # The wrapper resolves a central generation now. Keep that boundary inert while
    # exercising the real packaged dkd CLI and its task scheduling in process.
    monkeypatch.setattr(dist, "ensure_dkd", lambda *args, **kwargs:
                        Path("/tmp/dkify-test-generation/bin/dkd"))
    return seen


def _stub_the_model_and_the_worktrees(monkeypatch, root: Path) -> dict:
    """Every task waits at a two-party barrier. Two tasks in flight at once both pass it;
    run one at a time, the first waits out the timeout and the barrier breaks."""
    import dkd.cli as dkd_cli
    import dkd.escalation as escalation

    barrier = threading.Barrier(2, timeout=3)
    state = {"met": [], "tasks": [], "markers": {}}

    def run_with_escalation(*, task, **kwargs):
        state["tasks"].append(task.task_id)
        state["markers"][task.task_id] = task.model_marker
        try:
            barrier.wait()
            state["met"].append(task.task_id)
        except threading.BrokenBarrierError:
            pass
        final = SimpleNamespace(
            outcome="done", commit_sha="0" * 40, run_id=f"run-{task.task_id}",
            run=SimpleNamespace(task_id=task.task_id, untouched_declared=[]),
        )
        return SimpleNamespace(final=final, attempts=[final], exhausted=False)

    monkeypatch.setattr(escalation, "run_with_escalation", run_with_escalation)
    monkeypatch.setattr(
        dkd_cli, "create_worktree", lambda repo, run_id, task_id=None: SimpleNamespace(path=root)
    )
    monkeypatch.setattr(dkd_cli, "merge_back", lambda repo, wt, **kw: None)
    monkeypatch.setattr(dkd_cli, "remove_worktree", lambda repo, wt, force=False: None)
    monkeypatch.setattr(dkd_cli, "preserve_rejected", lambda repo, wt, run_id: None)
    return state


def test_parallel_2_through_the_wrapper_runs_a_wide_wave_concurrently(tmp_path, monkeypatch):
    """The DK-OS-v3 acceptance check, end to end through the wrapper."""
    root = _project(tmp_path, monkeypatch)
    seen = _dkd_in_process(monkeypatch)
    state = _stub_the_model_and_the_worktrees(monkeypatch, root)

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--parallel", "2"]
    )

    assert result.exit_code == 0, result.output
    assert seen[-1][1:] == ["run", "--feature", "001-demo", "--parallel", "2"]
    assert sorted(state["tasks"]) == ["T001", "T002"]
    assert sorted(state["met"]) == ["T001", "T002"], (
        "the two [P] tasks never ran at the same time — the wave was serialised"
    )


def test_without_parallel_the_same_wave_runs_one_task_at_a_time(tmp_path, monkeypatch):
    """The control: the barrier really does detect a serial walk, so the test above can fail."""
    root = _project(tmp_path, monkeypatch)
    _dkd_in_process(monkeypatch)
    state = _stub_the_model_and_the_worktrees(monkeypatch, root)

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo"])

    assert result.exit_code == 0, result.output
    assert sorted(state["tasks"]) == ["T001", "T002"]
    assert state["met"] == []


def test_model_applies_to_every_task_in_a_feature_walk(tmp_path, monkeypatch):
    """`--model` used to reach only the single-task path; a feature walk dropped it silently."""
    import yaml

    root = _project(tmp_path, monkeypatch)
    _dkd_in_process(monkeypatch)
    state = _stub_the_model_and_the_worktrees(monkeypatch, root)
    alias = yaml.safe_load((root / ".dk" / "distributor.yaml").read_text())["routes"]["default"]

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--parallel", "2", "--model", alias]
    )

    assert result.exit_code == 0, result.output
    assert state["markers"] == {"T001": alias, "T002": alias}


def test_model_applies_to_every_task_in_a_sequential_walk(tmp_path, monkeypatch):
    """The parallel test above exercises `_run_wave_parallel`; without --parallel the same
    walk goes through `_run_one_inplace` instead, and the override must reach it too."""
    import yaml

    root = _project(tmp_path, monkeypatch)
    _dkd_in_process(monkeypatch)
    state = _stub_the_model_and_the_worktrees(monkeypatch, root)
    alias = yaml.safe_load((root / ".dk" / "distributor.yaml").read_text())["routes"]["default"]

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--model", alias]
    )

    assert result.exit_code == 0, result.output
    assert state["markers"] == {"T001": alias, "T002": alias}
    assert state["met"] == [], "this walk should stay sequential (no --parallel)"


def test_an_unknown_model_alias_fails_the_walk_before_any_task_runs(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch)
    _dkd_in_process(monkeypatch)
    state = _stub_the_model_and_the_worktrees(monkeypatch, root)

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--model", "no-such-alias"]
    )

    assert result.exit_code != 0
    assert state["tasks"] == []
