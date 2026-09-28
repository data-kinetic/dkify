"""DK-OS PR 4 task 4 (controller ruling 4): `dkd run` must not dump a Python traceback
when `.dk/gates.yaml` is malformed — an undeclared key or a duplicate gate name.

`dkify.pipeline.gates.load_gates` raises `GateConfigError` for that; `implement_task`
calls it uncaught, and the exception propagates through `execute_task` and
`run_with_escalation` all the way to `dkd.cli.cmd_run` with nothing in between catching
it. `cmd_run` (and its helpers `_run_one_inplace`/`_run_wave_parallel`, same file) must
catch it, print a clean, escaped message, and exit 2 — covering both the direct
single-task path and the parallel-wave path, where the same exception comes back through
`concurrent.futures.Future.result()`.

These tests monkeypatch `dkd.escalation.execute_task` to raise directly, the same
technique `tests/test_escalation.py` already uses to drive `run_with_escalation` without
a real model call — no network call is made.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import typer

import dkd.cli as cli
from dkd.config import DistributorConfig
from dkd.tasks import Task
from tests.dkd._config import CONFIG_PATH

# A generated project's distributor venv has no dkify; the scaffold end-to-end job must
# skip this, dkify's own CI runs it (see test_executor_cost.py's identical guard).
pytest.importorskip("dkify")

from dkify.pipeline.gates import GateConfigError


def _task(task_id: str, *, parallel: bool = False) -> Task:
    return Task(
        task_id=task_id,
        feature="x",
        kind="code",
        phase_label="Phase 1",
        parallelizable=parallel,
        description="do a thing",
    )


def _raise_gate_config_error(**kwargs: object) -> None:
    raise GateConfigError("Gate names must be unique")


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


# ---------- sequential path: `dkd run T001` (direct, no --feature) ----------


def test_single_task_run_reports_gate_config_error_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setattr(cli, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "_load_config_and_env", lambda root: config)
    monkeypatch.setattr(cli, "_find_tasks_file", lambda root, feature: (tmp_path / "tasks.md", "x"))
    monkeypatch.setattr(cli, "load_tasks_md", lambda path, feature: [_task("T900")])
    monkeypatch.setattr("dkify.pipeline.refinement.require_refinement", lambda *a, **k: {})
    monkeypatch.setattr("dkd.escalation.execute_task", _raise_gate_config_error)

    with pytest.raises(typer.Exit) as exc_info:
        cli.cmd_run(
            task_id="T900",
            feature=None,
            parallel=1,
            model_override=None,
            no_commit=False,
            allow_dirty=True,
            allow_self_review=False,
            dry_run=False,
            plan_first=False,
        )

    assert exc_info.value.exit_code == 2
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "Gate names must be unique" in out


def test_sequential_wave_of_a_feature_walk_reports_gate_config_error_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """`_run_one_inplace` is `_walk_feature`'s sequential-wave unit — same shape, same fix."""
    monkeypatch.setattr("dkd.escalation.execute_task", _raise_gate_config_error)

    with pytest.raises(typer.Exit) as exc_info:
        cli._run_one_inplace(
            _task("T901"),
            repo_root=tmp_path,
            config=config,
            feature="x",
            runs_dir=tmp_path / "runs",
            principles=tmp_path / "principles.md",
            allow_self_review=False,
            no_commit=False,
            budget=None,
        )

    assert exc_info.value.exit_code == 2
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "Gate names must be unique" in out


# ---------- parallel path: comes back through `Future.result()` ----------


def test_parallel_wave_reports_gate_config_error_cleanly_via_future_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    repo = _init_repo(tmp_path)
    monkeypatch.setattr("dkd.escalation.execute_task", _raise_gate_config_error)

    from dkd.agent.scheduler import Wave

    tasks = (_task("T902", parallel=True), _task("T903", parallel=True))
    wave = Wave(phase_label="Phase 1", tasks=tasks, parallel=True)

    with pytest.raises(typer.Exit) as exc_info:
        cli._run_wave_parallel(
            wave,
            repo_root=repo,
            config=config,
            feature="x",
            runs_dir=repo / ".dk" / "telemetry" / "runs",
            principles=repo / "principles.md",
            allow_self_review=False,
            no_commit=False,
            budget=None,
        )

    assert exc_info.value.exit_code == 2
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "Gate names must be unique" in out
