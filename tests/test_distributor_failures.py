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
import yaml

SRC = Path(__file__).resolve().parents[1] / "templates/scaffold-distributor/src"
sys.path.insert(0, str(SRC))

pytest.importorskip(
    "openai",
    reason='requires `pip install -e "templates/scaffold-distributor[dev]"`',
)

from dkd.config import DistributorConfig  # noqa: E402
from dkd.tasks import parse_tasks_md  # noqa: E402


class _StatusError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _project(tmp_path):
    """A committed, certified one-task feature with a passing gate.

    The gate lives in `.dk/gates.yaml`, the one place the engine (and dkd, through it)
    reads gates from — `distributor.yaml gates:` is retired.
    """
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


def _write_done(kwargs):
    """What a successful worker leaves behind: the file, and a done result."""
    import re

    root = kwargs["tool_ctx"].repo_root
    (root / "src").mkdir(exist_ok=True)
    (root / "src/helper.py").write_text("def answer():\n    return 42\n")
    path = Path(re.search(r"write (.+?/result.json) as JSON", kwargs["user_prompt"])[1])
    path.write_text(json.dumps({"schema": "dk.result.v1", "ok": True, "outcome": "done",
                                "summary": "helper implemented", "blockers": []}))


def _approve(*args, **kwargs):
    from dkd.telemetry.schema import ReviewerVerdict

    return ReviewerVerdict(model="review", score=5, approved=True, blockers=[], nits=[])


def test_rate_limited_call_is_retried_on_the_same_model(tmp_path, monkeypatch):
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    models = []

    def create(**kwargs):
        models.append(kwargs["model"])
        if len(models) < 3:
            raise _StatusError(429, "slow down")
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: fake)
    monkeypatch.setattr("dkd.retry.time.sleep", lambda s: None)

    def loop(**kwargs):
        kwargs["client"].chat.completions.create(
            model=kwargs["model"].id, messages=[{"role": "user", "content": "hi"}], max_tokens=10)
        _write_done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", _approve)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x",
                          budget=Budget(None, {}))
    assert result.outcome == "done"
    assert len(models) == 3
    assert len(set(models)) == 1


def test_retried_calls_record_a_telemetry_event_per_retry(tmp_path, monkeypatch):
    """A success after two 429s leaves a trace: two `retry` transcript events."""
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    models = []

    def create(**kwargs):
        models.append(kwargs["model"])
        if len(models) < 3:
            raise _StatusError(429, "slow down")
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: fake)
    monkeypatch.setattr("dkd.retry.time.sleep", lambda s: None)

    def loop(**kwargs):
        kwargs["client"].chat.completions.create(
            model=kwargs["model"].id, messages=[{"role": "user", "content": "hi"}], max_tokens=10)
        _write_done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", _approve)
    runs_dir = tmp_path / ".dk/telemetry/runs"
    result = execute_task(task=task, config=cfg, repo_root=tmp_path, runs_dir=runs_dir,
                          feature="001-x", budget=Budget(None, {}))
    assert result.outcome == "done"

    retry_events = []
    for transcript in runs_dir.glob("*.transcript.jsonl"):
        for line in transcript.read_text().splitlines():
            event = json.loads(line)
            if event["type"] == "retry":
                retry_events.append(event["data"])
    assert len(retry_events) == 2
    assert [e["kind"] for e in retry_events] == ["rate_limit", "rate_limit"]
    assert [e["attempt"] for e in retry_events] == [1, 2]
    assert all("HTTP 429" in e["error"] and "slow down" in e["error"] for e in retry_events)


def _second_alias(cfg, task, tmp_path):
    """An implementer alias other than the routed one, outside the reviewer's family, and
    not below it (#414: escalation never steps down)."""
    from dkd.lanes import rank
    from dkd.router import resolve_for_project, resolve_reviewer

    first = resolve_for_project(task, cfg, tmp_path)
    reviewer = cfg.registry.get(resolve_reviewer(task, first, cfg).alias)
    second = next(
        a for a in cfg.registry.aliases()
        if a != first.alias
        and not cfg.registry.get(a).is_reviewer_eligible
        and cfg.registry.get(a).family != reviewer.family
        and (rank(a) or 0) > (rank(first.alias) or 0)
    )
    return first.alias, second


@pytest.mark.parametrize(
    ("failure", "cause"),
    [
        ("timeout", "timeout"),
        ("stuck_loop", "stuck_loop"),
        # max_turns: a stronger model deserves a shot, like stuck_loop. Live T024
        # (dkify 9f08d41) died on the first link instead of moving up the chain.
        ("turn_halt", "turn_halt"),
        ("http_400", "model_error"),
    ],
)
def test_model_error_timeout_stuck_loop_and_turn_halt_escalate(tmp_path, monkeypatch, failure, cause):
    from dkd.agent.loop import LoopHalt, LoopResult
    from dkd.budget import Budget
    from dkd.escalation import run_with_escalation
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    first, second = _second_alias(cfg, task, tmp_path)
    cfg = replace(cfg, escalation_chain={task.kind: (first, second)})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())
    used = []

    def loop(**kwargs):
        used.append(kwargs["model"].alias)
        if len(used) == 1:
            if failure == "http_400":
                raise _StatusError(400, "tool schema rejected")
            raise LoopHalt(failure, f"scripted {failure}")
        _write_done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    monkeypatch.setattr(adapter, "review", _approve)
    esc = run_with_escalation(task=task, config=cfg, repo_root=tmp_path,
                              runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x",
                              budget=Budget(None, {}))
    assert used == [first, second]
    assert [a.outcome for a in esc.attempts] == [cause, "done"]
    assert esc.final.outcome == "done"


def test_budget_halt_still_does_not_escalate(tmp_path, monkeypatch):
    from dkd.agent.loop import LoopHalt
    from dkd.budget import Budget
    from dkd.escalation import run_with_escalation
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    first, second = _second_alias(cfg, task, tmp_path)
    cfg = replace(cfg, escalation_chain={task.kind: (first, second)})
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())
    used = []

    def loop(**kwargs):
        used.append(kwargs["model"].alias)
        raise LoopHalt("budget_halt", "out of money")

    monkeypatch.setattr(adapter, "run_loop", loop)
    esc = run_with_escalation(task=task, config=cfg, repo_root=tmp_path,
                              runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x",
                              budget=Budget(None, {}))
    assert used == [first]
    assert len(esc.attempts) == 1


# --- The judge's contract failures (live run on 6d0953b: `KeyError: 'score'`) ---------


def _review_client(*replies):
    """One scripted client for implementer and reviewer. The implementer loop is
    replaced, so every create() here is a reviewer call."""
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        item = replies[len(calls) - 1]
        if isinstance(item, BaseException):
            raise item
        return SimpleNamespace(id=f"resp_{len(calls)}",
                               usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
                               choices=[SimpleNamespace(message=SimpleNamespace(content=item))])

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), calls


def _run_with_reviewer(tmp_path, monkeypatch, *replies):
    from dkd.agent.executor import execute_task
    from dkd.agent.loop import LoopResult
    from dkd.budget import Budget
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    cfg, task = _project(tmp_path)
    client, calls = _review_client(*replies)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: client)
    monkeypatch.setattr("dkd.retry.time.sleep", lambda s: None)

    def loop(**kwargs):
        _write_done(kwargs)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(adapter, "run_loop", loop)
    result = execute_task(task=task, config=cfg, repo_root=tmp_path,
                          runs_dir=tmp_path / ".dk/telemetry/runs", feature="001-x",
                          budget=Budget(None, {}))
    return result, calls


NO_SCORE = json.dumps({"approved": True, "blockers": [], "nits": []})


def test_a_verdict_missing_score_is_retried_once_and_then_lands(tmp_path, monkeypatch):
    from dkify.ledger import Ledger

    good = json.dumps({"score": 4, "approved": True, "blockers": [], "nits": []})
    result, calls = _run_with_reviewer(tmp_path, monkeypatch, NO_SCORE, good)
    assert result.outcome == "done"
    assert len(calls) == 2
    record = Ledger(tmp_path).load(result.run_id)
    reviewer = record["result"]["reviewer"]
    assert reviewer["outcome"] == "done"
    assert reviewer["trace"]["retried"] is True


def test_two_contract_failures_are_recorded_on_the_implement_run(tmp_path, monkeypatch):
    from dkify.ledger import Ledger

    result, calls = _run_with_reviewer(tmp_path, monkeypatch, NO_SCORE, "not json at all")
    assert len(calls) == 2
    assert result.outcome == "reviewer_unavailable"
    record = Ledger(tmp_path).load(result.run_id)
    reviewer = record["result"]["reviewer"]
    assert reviewer["cause"] == "reviewer_contract_error"
    assert reviewer["run_id"]
    assert "score" in reviewer["detail"] or "JSON" in reviewer["detail"]
    assert reviewer["trace"]["retried"] is True
    assert reviewer["trace"]["fallback"] is None
    # The implement run's own error names the cause and the review run, not only
    # "Reviewer returned model_error".
    assert "reviewer_contract_error" in record["error"]
    assert reviewer["run_id"] in record["error"]
    # The review run is on the ledger with an honest outcome and the raw text on disk.
    review_run = Ledger(tmp_path).load(reviewer["run_id"])
    assert review_run["outcome"] == "no_result"
    raw_path = tmp_path / reviewer["trace"]["raw_response_path"]
    raw = raw_path.read_text()
    assert NO_SCORE in raw and "not json at all" in raw


def test_a_no_endpoints_fallback_is_recorded_on_the_implement_run(tmp_path, monkeypatch):
    from dkify.ledger import Ledger

    result, _calls = _run_with_reviewer(
        tmp_path, monkeypatch,
        _StatusError(404, "No endpoints found that can handle the requested parameters."),
        _StatusError(503, "upstream down"), _StatusError(503, "upstream down"),
        _StatusError(503, "upstream down"),
    )
    assert result.outcome == "reviewer_unavailable"
    reviewer = Ledger(tmp_path).load(result.run_id)["result"]["reviewer"]
    assert reviewer["cause"] == "model_error"
    assert "No endpoints found" in reviewer["trace"]["fallback"]
    assert "HTTP 503" in reviewer["detail"]


def test_a_failed_raw_response_write_does_not_escape_the_adapter(tmp_path, monkeypatch):
    from pathlib import Path as _Path

    from dkify.ledger import Ledger

    real = _Path.write_text

    def flaky(self, *args, **kwargs):
        if self.name == "reviewer-response.txt":
            raise OSError("disk full")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(_Path, "write_text", flaky)
    result, _calls = _run_with_reviewer(tmp_path, monkeypatch, NO_SCORE, "not json at all")
    assert result.outcome == "reviewer_unavailable"
    reviewer = Ledger(tmp_path).load(result.run_id)["result"]["reviewer"]
    assert reviewer["cause"] == "reviewer_contract_error"
    assert reviewer["trace"]["raw_response_path"] is None
    assert "disk full" in reviewer["trace"]["raw_response_error"]
