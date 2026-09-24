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
from tests._config import CONFIG_PATH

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
    assert message in out
