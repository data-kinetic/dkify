"""DK-OS PR5 task 4 (controller ruling D): `dkd`'s `_walk_feature` must not dump a Rich
traceback when `dkify.pipeline.swarm.plan_waves` raises — a stale graph, no graph, a
cycle, or an invalid graph are all operator-actionable, not reasons to crash. It must
catch the `RuntimeError`, print one escaped `[red]error:[/red]` line, and exit 1.

DK-OS-v3 hit this live: every task landed by `--task` staled the graph (fixed elsewhere
in this PR), and the next feature walk died with exactly this traceback.
"""

from __future__ import annotations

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


def _task(task_id: str) -> Task:
    return Task(
        task_id=task_id,
        feature="x",
        kind="code",
        phase_label="Phase 1",
        parallelizable=False,
        description="do a thing",
    )


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


@pytest.mark.parametrize(
    "message",
    [
        "no dependency graph — run `dkify graph build` first",
        "the graph is stale (.dk/specs/x/tasks.md) — run `dkify graph build` first",
        "the dependency graph has a cycle; `dkify graph cycles` names it",
        "invalid dependency graph: T001 needs T999, which is not in x",
        # Escaped, not interpreted: markup in the message prints verbatim (F3 f).
        "the graph is stale ([bold]x[/bold]/tasks.md) — run `dkify graph build` first",
        "unbalanced [/red] closing tag",
    ],
)
def test_walk_feature_reports_a_graph_error_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: DistributorConfig,
    capsys: pytest.CaptureFixture,
    message: str,
) -> None:
    def _raise(*args: object, **kwargs: object) -> None:
        raise RuntimeError(message)

    monkeypatch.setattr("dkify.pipeline.swarm.plan_waves", _raise)

    with pytest.raises(typer.Exit) as exc_info:
        cli._walk_feature(
            repo_root=tmp_path,
            config=config,
            feature="x",
            tasks=[_task("T001")],
            parallel=1,
            allow_self_review=False,
            no_commit=False,
            dry_run=True,
        )

    assert exc_info.value.exit_code == 1
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert message in " ".join(out.split()), "printed literally, not read as markup"


def test_walk_feature_on_an_undecodable_tasks_md_reports_a_stale_graph(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """F3(b): a tasks.md that is no longer UTF-8 reads as stale through the real
    `plan_waves`, so the walk takes its RuntimeError path instead of a traceback."""
    from dkify.graph import build_graph, save_graph

    tasks = tmp_path / ".dk" / "specs" / "x" / "tasks.md"
    tasks.parent.mkdir(parents=True)
    tasks.write_text("- [ ] T001 do a thing — `src/a.py`\n", encoding="utf-8")
    save_graph(tmp_path, build_graph(tmp_path))
    tasks.write_bytes(b"- [ ] T001 do a thing \xff\xfe \n")

    with pytest.raises(typer.Exit) as exc_info:
        cli._walk_feature(
            repo_root=tmp_path,
            config=config,
            feature="x",
            tasks=[_task("T001")],
            parallel=1,
            allow_self_review=False,
            no_commit=False,
            dry_run=True,
        )

    assert exc_info.value.exit_code == 1
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "stale" in out


def test_a_planned_id_this_parser_does_not_know_is_a_version_skew_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """#300. A newer dkify engine's `plan_waves` can plan rows an older vendored dkd's
    parser never produced (⏳ rows, indented rows). Indexing `by_id` with one raised a raw
    KeyError; it is now one line naming the skew and the fix."""
    monkeypatch.setattr("dkify.pipeline.swarm.plan_waves",
                        lambda *a, **k: [["T001"], ["T002"]])

    with pytest.raises(typer.Exit) as exc_info:
        cli._walk_feature(
            repo_root=tmp_path,
            config=config,
            feature="x",
            tasks=[_task("T001")],
            parallel=1,
            allow_self_review=False,
            no_commit=False,
            dry_run=True,
        )

    assert exc_info.value.exit_code == 1
    out = " ".join(capsys.readouterr().out.split())
    assert "Traceback" not in out and "KeyError" not in out
    assert "T002" in out and "dkify upgrade" in out
