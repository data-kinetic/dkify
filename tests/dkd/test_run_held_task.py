"""`dkd run T005` on a held row refuses (DK-OS PR5 final wave, M1).

`/dk-stage defer` wrote `⏸` because somebody decided T005 must not run yet; an explicit
task id used to dispatch it anyway. It now exits 2 and says how to release it. No model
is called: the refusal happens before routing.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import typer

import dkd.cli as cli
from dkd.config import DistributorConfig
from tests.dkd._config import CONFIG_PATH


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


def _wire(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, config: DistributorConfig,
          tasks: str) -> None:
    (tmp_path / "tasks.md").write_text(tasks, encoding="utf-8")
    monkeypatch.setattr(cli, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "_load_config_and_env", lambda root: config)
    monkeypatch.setattr(cli, "_find_tasks_file", lambda root, feature: (tmp_path / "tasks.md", "x"))


def _run(task_id: str) -> None:
    cli.cmd_run(  # type: ignore[call-arg]
        task_id=task_id, feature="x", parallel=1, model_override=None, no_commit=False,
        allow_dirty=True, allow_self_review=False, dry_run=True, plan_first=False,
    )


@pytest.mark.parametrize("row, message", [
    ("- [ ] ⏸ T005 (deferred — hw) Held — `src/e.py`\n",
     "T005 is deferred (⏸) — un-defer it first"),
    ("- [ ] ⛔ T005 Blocked [bold]x[/bold] — `src/e.py`\n",
     "T005 is blocked (⛔) — unblock it first"),
])
def test_run_refuses_an_explicit_held_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture, row: str, message: str,
) -> None:
    _wire(monkeypatch, tmp_path, config, row)
    monkeypatch.setattr(cli, "resolve_for_project",
                        lambda *a, **k: pytest.fail("a held task was routed"))
    with pytest.raises(typer.Exit) as exc_info:
        _run("T005")
    assert exc_info.value.exit_code == 2
    assert message in " ".join(capsys.readouterr().out.split())


def test_a_ticked_held_row_is_not_refused_as_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    _wire(monkeypatch, tmp_path, config, "- [x] ⏸ T005 Done after all — `src/e.py`\n")
    _run("T005")  # dry run: routes, prints, returns
    assert "un-defer" not in capsys.readouterr().out


def test_run_refuses_a_task_whose_dependency_has_not_landed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """#335: `dkd run T002` launched T002 while T001, which it `[needs:]`, had not landed.
    It now refuses before routing, names the dependency, and says how to land it."""
    _wire(monkeypatch, tmp_path, config,
          "- [ ] T001 First — `src/a.py`\n- [ ] T002 [needs:T001] Second — `src/b.py`\n")
    monkeypatch.setattr(cli, "resolve_for_project",
                        lambda *a, **k: pytest.fail("a task with an unlanded dependency was routed"))
    with pytest.raises(typer.Exit) as exc_info:
        _run("T002")
    assert exc_info.value.exit_code == 2
    out = " ".join(capsys.readouterr().out.split())
    assert "T002 needs T001 (not landed)" in out
    assert "dkd run T001" in out


def test_run_allows_a_task_whose_dependency_is_ticked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    _wire(monkeypatch, tmp_path, config,
          "- [x] T001 First — `src/a.py`\n- [ ] T002 [needs:T001] Second — `src/b.py`\n")
    _run("T002")  # dry run: routes, prints, returns
    assert "needs" not in capsys.readouterr().out


def test_run_names_a_deferred_dependency_from_the_ledger_without_dkify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """A vendored dkd may have no dkify to import (#427 CI): the dependency check reads
    the ledger's JSON-lines index itself. T001's latest record is `deferred`."""
    import builtins
    import json

    real_import = builtins.__import__

    def no_dkify(name, *args, **kwargs):
        if name == "dkify" or name.startswith("dkify."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    _wire(monkeypatch, tmp_path, config,
          "- [ ] T001 First — `src/a.py`\n- [ ] T002 [needs:T001] Second — `src/b.py`\n")
    index = tmp_path / ".dk" / "runs" / "index.jsonl"
    index.parent.mkdir(parents=True)
    index.write_text("\n".join(json.dumps(r) for r in (
        {"kind": "task", "feature": "x", "task_id": "T001", "outcome": "done"},
        {"kind": "task", "feature": "x", "task_id": "T001", "outcome": "deferred"},
    )) + "\n")
    monkeypatch.setattr(builtins, "__import__", no_dkify)
    with pytest.raises(typer.Exit) as exc_info:
        _run("T002")
    assert exc_info.value.exit_code == 2
    out = " ".join(capsys.readouterr().out.split())
    assert "T002 needs T001 (deferred)" in out
    assert "--task T001 --rerun" in out and "--adopt-commit" in out


def test_run_refuses_a_task_held_by_phase_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """#427 review: `dkd run T002`, in a phase after a held T001, reached the engine and
    raised an uncaught `RefinementRequired`. It refuses cleanly, as dkify does."""
    _wire(monkeypatch, tmp_path, config,
          "## Phase 1 — Core\n\n- [ ] ⏸ T001 (deferred — hw) Held — `src/a.py`\n\n"
          "## Phase 2 — Later\n\n- [ ] T002 Later — `src/b.py`\n")
    monkeypatch.setattr(cli, "resolve_for_project",
                        lambda *a, **k: pytest.fail("a phase-held task was routed"))
    with pytest.raises(typer.Exit) as exc_info:
        _run("T002")
    assert exc_info.value.exit_code == 2
    out = " ".join(capsys.readouterr().out.split())
    assert "T002 waits on held row(s) in an earlier phase (phase order): T001 ⏸" in out
