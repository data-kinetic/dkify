"""A max_turns halt must be labeled `turn_halt`, not `budget_halt`.

`dkd.agent.loop.run_loop` raised `LoopHalt("budget_halt", f"exceeded max_turns={...}")`
for running out of turns — a mislabel, since telemetry already said "exceeded
max_turns=30" and `budget_halt` means MONEY (`dkd.budget`'s own `LoopHalt`s). `turn_halt`
already exists in the engine's own vocabulary (`dkify.ledger.schema.Outcome`: "ran out of
turns, which is NOT the same thing") and on the wire enum (`dkify.run_sync.WIRE_OUTCOMES`)
for exactly this, so the fix is to use it rather than invent a new outcome.

Drives the REAL engine (`dkify.pipeline.implement.implement_task`) with only the model
call itself (`dkd.pipeline_adapter.run_loop`) replaced — same seam as
`tests/test_distributor_failures.py` and `tests/test_dkd_verify_evidence.py`.
"""

from __future__ import annotations

import subprocess
import sys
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


def _project(tmp_path: Path):
    """A committed, certified one-task feature with a passing gate — mirrors
    `test_distributor_failures.py::_project`."""
    from dkify.pipeline.refinement import certify_refinement

    def git(*args):
        out = subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, text=True)
        assert out.returncode == 0, out.stderr

    git("init", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    d = tmp_path / ".dk/specs/001-x"
    d.mkdir(parents=True)
    (tmp_path / ".gitignore").write_text(".dk/runs/\n.dk/telemetry/\n.dk/dkify.sqlite*\n")
    (tmp_path / ".dk/config.yaml").write_text("name: test\nai: []\n")
    (tmp_path / ".dk/gates.yaml").write_text(
        yaml.safe_dump({"gates": [{"name": "ok", "command": "true", "must_exit": 0, "timeout_s": 30}]})
    )
    (d / "spec.md").write_text("# Spec\n## Clarifications\nAccepted helper.\n")
    (d / "plan.md").write_text("# Plan\nImplement helper.\n")
    (d / "tasks.md").write_text("- [ ] T001 Implement `src/helper.py`\n")
    certify_refinement(tmp_path, "001-x", adopted=True)
    git("add", "-A")
    git("commit", "-qm", "base")
    cfg = DistributorConfig.load(SRC.parents[1] / "scaffold/distributor.yaml")
    task = parse_tasks_md((d / "tasks.md").read_text(), feature="001-x")[0]
    return cfg, task


def test_a_max_turns_halt_is_labeled_turn_halt_not_budget_halt(
    tmp_path: Path, monkeypatch
) -> None:
    """The engine's own `implement_task` surfaces a provider halt as
    `TaskOutcome(status="failed", cause=run.outcome)`, so the fix must show up in
    `cause`, not `status`. Unlike `budget_halt` (money, never escalated), `turn_halt`
    escalates up the chain like `stuck_loop` — see
    `tests/test_distributor_failures.py::test_model_error_timeout_stuck_loop_and_turn_halt_escalate`.

    Drives `implement_task` directly (rather than through
    `dkd.agent.executor.execute_task`) so `.cause` is visible —
    `dkd.agent.executor.ExecuteResult` does not carry it."""
    from dkify.pipeline.implement import implement_task
    from dkd.agent.loop import LoopHalt
    from dkd.budget import Budget
    from dkd.pipeline_adapter import ProviderInvocation
    from dkd.router import resolve_for_project, resolve_reviewer
    from dkd.score import load_default_prices
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        raise LoopHalt("turn_halt", "exceeded max_turns=30")

    monkeypatch.setattr(adapter, "run_loop", loop)

    impl = resolve_for_project(task, cfg, tmp_path)
    reviewer_decision = resolve_reviewer(task, impl, cfg)
    budget = Budget(cfg.policy.budget_usd_per_run, load_default_prices(tmp_path))
    provider = ProviderInvocation(cfg, task, budget, impl, reviewer_decision)

    outcome = implement_task(tmp_path, agent=impl.agent, feature="001-x", task_id=task.task_id,
                             model=impl.alias, invoke=provider,
                             budget_usd=cfg.policy.budget_usd_per_run)

    assert outcome.cause == "turn_halt"
    assert outcome.cause != "budget_halt"
    assert "max_turns" in (outcome.detail or "")


# The `run_loop` source of this bug (a real tool-call stream hitting `max_turns`) is
# exercised directly in the vendored suite's own package —
# `templates/scaffold-distributor/tests/test_loop_with_mock.py::test_loop_halts_on_max_turns`
# and `test_telemetry_counts.py::test_a_max_turns_halt_carries_the_turns_taken` — rather
# than duplicated here: importing its `tests._mock_openai` helper from this file would
# collide with this repo's own top-level `tests` package.
