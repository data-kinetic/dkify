"""T046 — loop terminates correctly on sentinel, finish_reason, budget halt."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkd.agent.loop import LoopConfig, LoopHalt, run_loop
from dkd.agent.tools import ToolContext
from dkd.config import Sandbox
from dkd.registry import ModelAlias
from dkd.telemetry.recorder import open_recorder
from tests.dkd._mock_openai import MockClient, text_chunk, tool_call_chunk, usage_chunk


def _model() -> ModelAlias:
    return ModelAlias(
        alias="mock", provider="nvidia", id="mock/mock", thinking=False, ctx=8192,
        tags=("code", "family:mock"),
    )


def _ctx(repo_root: Path) -> ToolContext:
    return ToolContext(repo_root=repo_root, sandbox=Sandbox(denylist_patterns=()))


def test_loop_terminates_on_sentinel(tmp_path: Path) -> None:
    streams = [
        [
            text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
            usage_chunk(prompt=10, completion=5),
        ],
    ]
    client = MockClient(streams)
    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-run-1") as recorder:
        result = run_loop(
            client=client,
            model=_model(),
            system_prompt="sys",
            user_prompt="usr",
            tool_ctx=_ctx(tmp_path),
            recorder=recorder,
            config=LoopConfig(max_turns=5, timeout_s=10),
        )
    assert result.sentinel_seen is True
    assert result.turns == 1
    assert result.tokens.prompt == 10


def test_loop_terminates_on_finish_stop_no_tools(tmp_path: Path) -> None:
    streams = [
        [
            text_chunk("All set.", finish="stop"),
            usage_chunk(prompt=8, completion=2),
        ],
    ]
    client = MockClient(streams)
    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-run-2") as recorder:
        result = run_loop(
            client=client,
            model=_model(),
            system_prompt="sys",
            user_prompt="usr",
            tool_ctx=_ctx(tmp_path),
            recorder=recorder,
            config=LoopConfig(max_turns=5, timeout_s=10),
        )
    assert result.sentinel_seen is False
    assert result.turns == 1


def test_loop_executes_tool_call_and_continues(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("hi\n", encoding="utf-8")
    streams = [
        [
            tool_call_chunk(index=0, id="tc1", name="read_file", args='{"path":"hello.txt"}'),
            usage_chunk(prompt=10, completion=5),
        ],
        [
            text_chunk("read it. <<DKD_COMPLETE>>", finish="stop"),
            usage_chunk(prompt=20, completion=4),
        ],
    ]
    client = MockClient(streams)
    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-run-3") as recorder:
        result = run_loop(
            client=client,
            model=_model(),
            system_prompt="sys",
            user_prompt="usr",
            tool_ctx=_ctx(tmp_path),
            recorder=recorder,
            config=LoopConfig(max_turns=5, timeout_s=10),
        )
    assert result.turns == 2
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].name == "read_file"
    assert result.tool_calls[0].ok is True


def test_loop_halts_on_max_turns(tmp_path: Path) -> None:
    # Ten consecutive tool-call streams; max_turns=3 should halt.
    streams = [
        [
            tool_call_chunk(index=0, id=f"tc{i}", name="list_dir", args='{"path":"."}'),
            usage_chunk(prompt=1, completion=1),
        ]
        for i in range(10)
    ]
    client = MockClient(streams)
    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-run-4") as recorder:
        with pytest.raises(LoopHalt) as exc_info:
            run_loop(
                client=client,
                model=_model(),
                system_prompt="sys",
                user_prompt="usr",
                tool_ctx=_ctx(tmp_path),
                recorder=recorder,
                config=LoopConfig(max_turns=3, timeout_s=10),
            )
    assert exc_info.value.outcome == "turn_halt"
