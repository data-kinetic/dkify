"""DK-OS v3 live finding: an `[intent:verify]` task could never pass through dkd.

The engine's own G3 gate (`dkify.pipeline.implement.implement_task`) rejects a `done`
verify task unless `result.artifacts` or `result.payload` is non-empty. dkd's implementer
prompt never asked for either, so a real run (sonnet) wrote a good verification summary
with `artifacts: []` and `payload: {}` and was rejected no matter what it actually found.

This drives the REAL engine (`dkify.pipeline.implement.implement_task`, through
`dkd.agent.executor.execute_task`) end to end, with only the model call itself
(`dkd.pipeline_adapter.run_loop`) replaced by a scripted function — exactly the pattern
`tests/test_distributor_failures.py` uses for the same seam.
"""

from __future__ import annotations

import json
import re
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

VERIFY_TASKS = "- [ ] T001 [intent:verify] Confirm the helper already passes its tests\n"


def _project(tmp_path: Path, tasks_md: str = VERIFY_TASKS):
    """A committed, certified one-task feature with a passing gate — mirrors
    `test_distributor_failures.py::_project`, with a `[intent:verify]` row."""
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
    (d / "plan.md").write_text("# Plan\nVerify the helper.\n")
    (d / "tasks.md").write_text(tasks_md)
    certify_refinement(tmp_path, "001-x", adopted=True)
    git("add", "-A")
    git("commit", "-qm", "base")
    cfg = DistributorConfig.load(SRC.parents[1] / "scaffold/distributor.yaml")
    task = parse_tasks_md((d / "tasks.md").read_text(), feature="001-x")[0]
    return cfg, task


def _write_result(kwargs: dict, payload: dict) -> None:
    """Where a real worker leaves its result — no code touched, since a verify task
    is not allowed to touch any."""
    path = Path(re.search(r"write (.+?/result\.json) as JSON", kwargs["user_prompt"])[1])
    body = {"schema": "dk.result.v1", "ok": True, "outcome": "done",
            "summary": "checked the claims against the existing code"}
    body.update(payload)
    path.write_text(json.dumps(body))


def _approve(*args, **kwargs):
    """A scripted reviewer verdict — mirrors `test_distributor_failures.py::_approve`.
    Needed because `review_config=ReviewConfig(enabled=True, ...)`: without stubbing the
    judge, its own budget lookup (`Unknown price for judge`) fails the run for an
    unrelated reason and masks whatever this test is actually checking."""
    from dkd.telemetry.schema import ReviewerVerdict

    return ReviewerVerdict(model="review", score=5, approved=True, blockers=[], nits=[])


def test_verify_task_is_a_verify_intent_task(tmp_path: Path) -> None:
    """Sanity: the row's kind/intent are what the rest of this file assumes."""
    _cfg, task = _project(tmp_path)
    assert task.intent == "verify"


def test_verify_task_with_evidence_in_payload_is_accepted(tmp_path: Path, monkeypatch) -> None:
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        _write_result(kwargs, {
            "payload": {
                "the helper's tests pass": "ran pytest tests/test_helper.py; 3 passed",
            },
        })
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", _approve)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x")

    assert result.outcome == "done", result.run.error
    assert "produced no evidence" not in (result.run.error or "")


def test_verify_task_with_empty_payload_is_still_rejected(tmp_path: Path, monkeypatch) -> None:
    """The negative case, so the acceptance above isn't accidentally a no-op check."""
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        _write_result(kwargs, {"payload": {}, "artifacts": []})
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x")

    assert result.outcome == "rejected"
    assert "verify task produced no evidence" in (result.run.error or "")


def test_verify_task_with_evidence_in_artifacts_is_also_accepted(
    tmp_path: Path, monkeypatch
) -> None:
    """The engine accepts EITHER channel (`artifacts` or `payload`) — the prompt says
    so, and this pins that `artifacts` alone (no `payload`) is enough too."""
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes/finding.md").write_text("what I found")
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        _write_result(kwargs, {"artifacts": [{"path": "notes/finding.md", "action": "created"}]})
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", _approve)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x")

    assert result.outcome == "done", result.run.error
