"""Telemetry records the tokens and turns a run actually used — whichever way it ended.

Two live-run reports: a record with `tokens.total: 0` beside prompt=198247 and
completion=4982 (the executor built `TokenUsage` without `total`), and a stuck_loop record
with `turns: 0` though the detector fired at turn 17 (a `LoopHalt` carried no progress, so
the adapter never set `run.turns` on any halted or failed run).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkd.agent.loop import LoopConfig, LoopHalt, run_loop
from dkd.agent.tools import ToolContext
from dkd.config import Sandbox
from dkd.registry import ModelAlias
from dkd.tasks import Task
from dkd.telemetry.recorder import open_recorder
from dkd.telemetry.schema import TokenUsage
from tests.dkd._mock_openai import MockClient, text_chunk, tool_call_chunk, usage_chunk

DKD_SENTINEL = "<<DKD_COMPLETE>>"
BAD_DIFF = '{"diff":"--- a/x\\n+++ b/x\\n@@ -1 +1,2 @@\\n-a\\n+a\\n+b"}'


def test_total_is_the_sum_of_the_disjoint_buckets() -> None:
    # The live record: prompt=198247, completion=4982, total=0.
    assert TokenUsage(prompt=198_247, completion=4_982).total == 203_229
    # `thinking` is its own bucket (streaming._usage_from subtracts it out of completion).
    assert TokenUsage(prompt=10, completion=5, thinking=7).total == 22
    # A provider-reported total is kept as given.
    assert TokenUsage(prompt=10, completion=5, total=99).total == 99
    assert TokenUsage().total == 0


def _model() -> ModelAlias:
    return ModelAlias(alias="mock", provider="nvidia", id="mock/mock", thinking=False, ctx=8192,
                      tags=("code", "family:mock"))


def _ctx(root: Path) -> ToolContext:
    return ToolContext(repo_root=root, sandbox=Sandbox(denylist_patterns=()))


def _stuck_streams(n: int = 10) -> list:
    return [[tool_call_chunk(index=0, id=f"tc{i}", name="apply_patch", args=BAD_DIFF),
             usage_chunk(prompt=10, completion=5)] for i in range(n)]


def test_a_stuck_loop_halt_carries_the_turns_and_tokens_taken(tmp_path: Path) -> None:
    (tmp_path / "x").write_text("a\n", encoding="utf-8")
    with open_recorder(tmp_path / "runs", "stuck") as recorder:
        with pytest.raises(LoopHalt) as info:
            run_loop(client=MockClient(_stuck_streams()), model=_model(), system_prompt="s",
                     user_prompt="u", tool_ctx=_ctx(tmp_path),
                     recorder=recorder,
                     config=LoopConfig(max_turns=30, timeout_s=30, stuck_loop_streak_threshold=3))
    halt = info.value
    assert halt.outcome == "stuck_loop"
    assert "fired at turn 3" in str(halt)
    assert halt.turns == 3
    assert (halt.tokens.prompt, halt.tokens.completion, halt.tokens.total) == (30, 15, 45)


def test_a_max_turns_halt_carries_the_turns_taken(tmp_path: Path) -> None:
    streams = [[tool_call_chunk(index=0, id=f"t{i}", name="list_dir", args='{"path":"."}'),
                usage_chunk(prompt=1, completion=1)] for i in range(5)]
    with open_recorder(tmp_path / "runs", "max") as recorder:
        with pytest.raises(LoopHalt) as info:
            run_loop(client=MockClient(streams), model=_model(), system_prompt="s", user_prompt="u",
                     tool_ctx=_ctx(tmp_path),
                     recorder=recorder,
                     config=LoopConfig(max_turns=2, timeout_s=30, stuck_loop_streak_threshold=0))
    assert info.value.outcome == "turn_halt"
    assert info.value.turns == 2


def test_an_unexpected_error_mid_loop_still_reports_progress(tmp_path: Path) -> None:
    """A provider error on turn 2 (not a LoopHalt) — the turns already taken are not lost."""
    streams = [[tool_call_chunk(index=0, id="t0", name="list_dir", args='{"path":"."}'),
                usage_chunk(prompt=3, completion=2)]]
    client = MockClient(streams)  # the second create() finds no stream left and raises
    with open_recorder(tmp_path / "runs", "err") as recorder:
        with pytest.raises(Exception) as info:
            run_loop(client=client, model=_model(), system_prompt="s", user_prompt="u",
                     tool_ctx=_ctx(tmp_path),
                     recorder=recorder, config=LoopConfig(max_turns=10, timeout_s=30))
    progress = info.value.loop_progress
    assert progress.turns == 2
    assert progress.tokens.total == 5


# --- End to end: the record `execute_task` writes to .dk/telemetry/runs/<id>.json ---------


def _init_repo(tmp_path: Path) -> Path:
    for cmd in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@e"],
                ["git", "config", "user.name", "T"]):
        subprocess.run(cmd, cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    (tmp_path / "x").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def _execute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, streams: list, status: str) -> dict:
    # Drives dkd through dkify's engine seam; a generated project's venv has no dkify.
    pytest.importorskip("dkify")
    from dkd.agent.executor import execute_task
    from dkd.budget import Budget
    from tests.dkd._roster import roster

    repo = _init_repo(tmp_path)
    runs_dir = repo / "telemetry-runs"
    client = MockClient(streams)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda config, provider: client)
    rid = "2026-09-23T00-00-00Z-dk-implement-abcdef"

    def fake_implement_task(repo_root, *, invoke, agent, **_):
        completed = invoke(agent, "dk-implement", project_root=repo_root, body="Do it.", run_id=rid)
        return SimpleNamespace(run_id=completed.run.run_id, status=status,
                               cause=None if status == "done" else completed.run.outcome)

    monkeypatch.setattr("dkify.pipeline.implement.implement_task", fake_implement_task)
    task = Task(task_id="T100", feature="x", kind="code", phase_label="Phase 3",
                parallelizable=False, description="Implement a thing")
    result = execute_task(task=task, config=roster(), repo_root=repo, runs_dir=runs_dir,
                          feature="x", budget=Budget(limit=None, prices={}))
    return json.loads((runs_dir / f"{result.run_id}.json").read_text(encoding="utf-8"))


def test_a_done_record_has_a_nonzero_total(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"schema": "dk.result.v1", "run_id": "r", "command": "dk-implement",
               "ok": True, "outcome": "done", "summary": "ok"}
    stream = [text_chunk(f"DK_RESULT_V1:{json.dumps(payload)}\n{DKD_SENTINEL}", finish="stop"),
              usage_chunk(prompt=198_247, completion=4_982)]
    data = _execute(tmp_path, monkeypatch, [stream], "done")
    assert data["tokens"]["prompt"] == 198_247
    assert data["tokens"]["total"] == 198_247 + 4_982
    assert data["turns"] == 1


def test_a_stuck_loop_record_has_its_turns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _execute(tmp_path, monkeypatch, _stuck_streams(), "failed")
    assert data["outcome"] == "stuck_loop"
    assert data["turns"] == 3
    assert data["tokens"]["total"] == 45


def test_a_post_loop_failure_still_records_the_loops_turns_and_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The loop completed; reading its result then raised. The turns and tokens it used are real."""
    pytest.importorskip("dkify")

    def broken_read_result(*args, **kwargs):
        raise ValueError("unreadable result")

    monkeypatch.setattr("dkify.runtime.result.read_result", broken_read_result)
    stream = [text_chunk(f"done\n{DKD_SENTINEL}", finish="stop"),
              usage_chunk(prompt=100, completion=20)]
    data = _execute(tmp_path, monkeypatch, [stream], "failed")
    assert data["turns"] == 1
    assert data["tokens"]["total"] == 120
