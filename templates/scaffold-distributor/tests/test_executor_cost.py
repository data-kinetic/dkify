"""Important 1 (DK-OS PR 3, silent failures): telemetry never recorded a cost.

`executor.execute_task` built the telemetry `Run(...)` without `cost_estimate_usd`, so
`.dk/telemetry/runs/<id>.json` always showed `"cost_estimate_usd": null` even though the
adapter/ledger Run (`dkd/pipeline_adapter.py`) computed a real cost on every provider call.
This drives the real cost/budget machinery (`Budget.client` -> `run_loop` -> a priced fake
stream) end to end and checks the number that lands in the telemetry JSON.
"""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkd.agent.executor import execute_task
from dkd.budget import Budget
from dkd.tasks import Task
from dkd.telemetry.report import PriceRow
from tests._mock_openai import MockClient, text_chunk, usage_chunk
from tests._roster import roster

# Drives dkd through dkify's engine (implement_task). A generated project's distributor
# venv has no dkify, so the scaffold end-to-end job must skip this; dkify's own CI runs it.
pytest.importorskip("dkify")

DKD_SENTINEL = "<<DKD_COMPLETE>>"


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def _task() -> Task:
    return Task(
        task_id="T100",
        feature="x",
        kind="code",  # roster.yaml routes `code` to `sonnet`
        phase_label="Phase 3 — User Story (P1)",
        parallelizable=False,
        description="Implement a thing",
    )


def test_executor_writes_cost_into_telemetry_run(tmp_path, monkeypatch):
    """A priced fake stream (a sonnet-like price row, usage that includes reasoning
    tokens) must produce a telemetry run JSON whose `cost_estimate_usd` is non-null and
    equal to prompt + completion + thinking at their configured rates."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "telemetry-runs"
    config = roster()

    prompt_tokens = 1_000
    visible_completion_tokens = 200
    thinking_tokens = 300
    # A sonnet-like row: completion and thinking priced the same, the way the shipped
    # `templates/scaffold/prices.yaml` prices `sonnet` ($10/mtok for both), so the
    # nested-vs-top-level reasoning shape ambiguity in `Budget.settle` doesn't matter for
    # this assertion — either shape resolves to the same rate.
    price = PriceRow(prompt=2.0, completion=10.0, thinking=10.0, last_verified=date.today())
    expected_cost = (
        prompt_tokens * price.prompt
        + visible_completion_tokens * price.completion
        + thinking_tokens * price.thinking
    ) / 1_000_000

    # OpenAI-compatible usage: `completion_tokens` already bundles the reasoning tokens,
    # split back out via `completion_tokens_details.reasoning_tokens` (see
    # dkd.agent.streaming._usage_from). This is the real shape `Budget.settle` documents
    # ("Completion includes reasoning tokens in OpenAI-compatible usage").
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=visible_completion_tokens + thinking_tokens,
        completion_tokens_details={"reasoning_tokens": thinking_tokens},
        total_tokens=prompt_tokens + visible_completion_tokens + thinking_tokens,
    )
    rid = "2026-09-23T00-00-00Z-dk-implement-abcdef"
    result_payload = {
        "schema": "dk.result.v1", "run_id": rid, "command": "dk-implement",
        "ok": True, "outcome": "done", "summary": "did the thing",
    }
    model_content = f"DK_RESULT_V1:{json.dumps(result_payload)}\n{DKD_SENTINEL}"
    stream = [
        text_chunk(model_content, finish="stop"),
        SimpleNamespace(choices=[], usage=usage),
    ]
    mock_client = MockClient([stream])
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda config, provider: mock_client)

    budget = Budget(limit=None, prices={"sonnet": price})

    def fake_implement_task(repo_root, *, agent, feature, task_id, gate_root, model, invoke,
                             budget_usd, commit_on_green, gate_specs, review_config):
        completed = invoke(
            agent, "dk-implement", project_root=repo_root,
            body="Implement the thing.", run_id=rid,
        )
        return SimpleNamespace(run_id=completed.run.run_id, status="done", cause=None)

    monkeypatch.setattr(
        "dkify.pipeline.implement.implement_task", fake_implement_task
    )

    result = execute_task(
        task=_task(),
        config=config,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
        budget=budget,
    )

    assert result.outcome == "done"
    summary_path = runs_dir / f"{result.run_id}.json"
    data = json.loads(summary_path.read_text(encoding="utf-8"))

    assert data["tokens"]["thinking"] == thinking_tokens
    assert data["cost_estimate_usd"] is not None
    assert data["cost_estimate_usd"] == pytest.approx(expected_cost)
