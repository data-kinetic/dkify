"""Minor 8 (DK-OS PR 3, silent failures): config/auth errors must not escalate.

A missing API key (`RuntimeError`) or a 401/402/403 used to become `model_error`, which
`escalation.run_with_escalation` retries on a pricier model — one that authenticates with
exactly the same bad/absent key. `dkd.errors.classify_outcome` now puts those in
`config_error`/`auth_error`, which are not in `escalation._RETRYABLE_OUTCOMES` or
`executor._ESCALATING_CAUSES`, so the run fails once and stops. A `model_error` (a plain
5xx that survives retries) must still escalate exactly as before.

Drives the real chain end to end: `run_with_escalation` -> `execute_task` -> the real
`invoke`/`ProviderInvocation` adapter -> `dkd.budget.Budget.client` -> `dkd.retry.with_retry`,
with `dkify.pipeline.implement.implement_task` faked out (git/gates/review/commit are a
different PR's concern) so the fake mirrors only the branch that matters here: does the
run's outcome land in ("done", "blocked", "deferred") or not.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkd.budget import Budget
from dkd.escalation import run_with_escalation
from dkd.tasks import Task
from tests._mock_openai import text_chunk, usage_chunk
from tests._roster import roster

# Drives dkd through dkify's engine (implement_task). A generated project's distributor
# venv has no dkify, so the scaffold end-to-end job must skip this; dkify's own CI runs it.
pytest.importorskip("dkify")

DKD_SENTINEL = "<<DKD_COMPLETE>>"

#: roster.yaml: models.sonnet.id / models.opus.id.
_SONNET_ID = "anthropic/claude-sonnet-5"
_OPUS_ID = "anthropic/claude-opus-5.5"


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "provider said no") -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code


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
        task_id="T100", feature="x", kind="code",  # roster.yaml routes `code` to `sonnet`
        phase_label="Phase 3 — User Story (P1)", parallelizable=False,
        description="Implement a thing",
    )


def _done_stream(rid: str) -> list:
    payload = {"schema": "dk.result.v1", "run_id": rid, "command": "dk-implement",
               "ok": True, "outcome": "done", "summary": "did the thing"}
    content = f"DK_RESULT_V1:{json.dumps(payload)}\n{DKD_SENTINEL}"
    return [text_chunk(content, finish="stop"), usage_chunk(10, 5)]


class _ScriptedClient:
    """One client whose `create()` behaves per requested `model` id — the same shape
    `_client_for` hands back for a whole provider, since a provider's ONE client instance
    serves every alias that provider carries."""

    def __init__(self, scripts: dict[str, object]) -> None:
        self._scripts = scripts
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        script = self._scripts[kwargs["model"]]
        if isinstance(script, BaseException):
            raise script
        return iter(script)


def _fake_implement_task_factory(rid_counter: list):
    """Mirrors only the branch of `dkify.pipeline.implement.implement_task` this test
    needs: call the real `invoke`, then read the outcome the real adapter recorded back
    off `completed.run` — exactly `implement_task`'s own `if run.outcome not in ("done",
    "blocked", "deferred")` branch (see src/dkify/pipeline/implement.py)."""

    def fake_implement_task(repo_root, *, agent, feature, task_id, gate_root, model, invoke,
                             budget_usd, commit_on_green, gate_specs, review_config):
        rid_counter[0] += 1
        rid = f"r{rid_counter[0]}"
        completed = invoke(agent, "dk-implement", project_root=repo_root,
                            body="Implement the thing.", run_id=rid)
        run = completed.run
        if run.outcome in ("done", "blocked", "deferred"):
            return SimpleNamespace(run_id=run.run_id, status="done", cause=None)
        return SimpleNamespace(run_id=run.run_id, status="failed", cause=run.outcome)

    return fake_implement_task


def test_a_401_does_not_escalate(tmp_path, monkeypatch) -> None:
    repo = _init_repo(tmp_path)
    config = roster()
    client = _ScriptedClient({_SONNET_ID: _StatusError(401, "bad key")})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda cfg, provider: client)
    monkeypatch.setattr(
        "dkify.pipeline.implement.implement_task", _fake_implement_task_factory([0])
    )

    result = run_with_escalation(
        task=_task(), config=config, repo_root=repo, runs_dir=repo / "runs", feature="x",
        budget=Budget(limit=None, prices={}),
    )

    assert len(result.attempts) == 1
    assert result.final.outcome not in ("model_error", "done")
    assert result.exhausted is False
    assert "sonnet" == result.attempts[0].impl_decision.alias


def test_a_500_still_escalates_after_retries(tmp_path, monkeypatch) -> None:
    repo = _init_repo(tmp_path)
    config = roster()
    calls: list[str] = []
    client = _ScriptedClient({
        _SONNET_ID: _StatusError(500, "server exploded"),
        _OPUS_ID: _done_stream("r-opus"),
    })
    real_create = client.chat.completions.create

    def _tracking_create(**kwargs):
        calls.append(kwargs["model"])
        return real_create(**kwargs)

    client.chat.completions.create = _tracking_create
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda cfg, provider: client)
    monkeypatch.setattr(
        "dkify.pipeline.implement.implement_task", _fake_implement_task_factory([0])
    )
    # 500 classifies as "network" (dkd.retry.classify_error) and retries 3x with
    # exponential backoff by default; skip the real sleeps.
    import dkd.retry as retry_mod

    monkeypatch.setattr(retry_mod.time, "sleep", lambda s: None)

    result = run_with_escalation(
        task=_task(), config=config, repo_root=repo, runs_dir=repo / "runs", feature="x",
        budget=Budget(limit=None, prices={}),
    )

    assert len(result.attempts) == 2
    assert result.attempts[0].outcome == "model_error"
    assert result.attempts[0].impl_decision.alias == "sonnet"
    assert result.attempts[1].impl_decision.alias == "opus"
    assert result.final.outcome == "done"
    # Retried on sonnet 3x (default max_attempts) before escalating to opus once.
    assert calls.count(_SONNET_ID) == 3
    assert calls.count(_OPUS_ID) == 1
