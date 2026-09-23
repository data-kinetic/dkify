"""DK-OS PR 3: provider failures keep their detail and escalate. [NOLOG]

No test here reaches a network: `_client_for` returns a bare namespace and the tool
loop (`dkd.pipeline_adapter.run_loop`) is replaced by a scripted function.
"""
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

SRC = Path(__file__).resolve().parents[1] / "templates/scaffold-distributor/src"
sys.path.insert(0, str(SRC))

pytest.importorskip(
    "openai",
    reason='requires `pip install -e "templates/scaffold-distributor[dev]"`',
)

from dkd.config import DistributorConfig, GateSpec as DkdGate  # noqa: E402
from dkd.tasks import parse_tasks_md  # noqa: E402


class _StatusError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _project(tmp_path):
    """A committed, certified one-task feature with a passing gate."""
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
    (d / "spec.md").write_text("# Spec\n## Clarifications\nAccepted helper.\n")
    (d / "plan.md").write_text("# Plan\nImplement helper.\n")
    (d / "tasks.md").write_text("- [ ] T001 Implement `src/helper.py`\n")
    certify_refinement(tmp_path, "001-x", adopted=True)
    git("add", "-A")
    git("commit", "-qm", "base")
    cfg = DistributorConfig.load(SRC.parents[1] / "scaffold/distributor.yaml")
    cfg = replace(cfg, gates=(DkdGate("ok", "true", 0, 30),))
    task = parse_tasks_md((d / "tasks.md").read_text(), feature="001-x")[0]
    return cfg, task


def test_provider_error_keeps_status_and_message_in_ledger_and_telemetry(tmp_path, monkeypatch):
    from dkd.agent.executor import execute_task
    from dkify.ledger import Ledger
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        raise _StatusError(429, "Rate limit exceeded: free-models-per-day sk-or-v1-abcdefghijklmnopqrstuvwx")

    monkeypatch.setattr(adapter, "run_loop", loop)
    runs_dir = tmp_path / ".dk/telemetry/runs"
    result = execute_task(task=task, config=cfg, repo_root=tmp_path, runs_dir=runs_dir,
                          feature="001-x")

    ledger_error = Ledger(tmp_path).load(result.run_id)["error"]
    assert "HTTP 429" in ledger_error
    assert "free-models-per-day" in ledger_error
    assert "abcdefghijklmnop" not in ledger_error
    telemetry = json.loads((runs_dir / f"{result.run_id}.json").read_text())
    assert "HTTP 429" in telemetry["error"]
    assert "free-models-per-day" in telemetry["error"]
    assert "abcdefghijklmnop" not in telemetry["error"]


def test_a_missing_api_key_is_recorded_by_name_not_value(tmp_path, monkeypatch):
    from dkd.agent.executor import execute_task
    from dkify.ledger import Ledger

    cfg, task = _project(tmp_path)

    def no_key(config, provider):
        raise RuntimeError(f"missing env var OPENROUTER_API_KEY for provider {provider!r}")

    monkeypatch.setattr("dkd.agent.executor._client_for", no_key)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x")
    error = Ledger(tmp_path).load(result.run_id)["error"]
    assert "RuntimeError: missing env var OPENROUTER_API_KEY" in error
