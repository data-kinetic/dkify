"""A single tool result is capped centrally, in the loop, before it re-enters the
conversation — a huge match otherwise gets re-sent on every later turn, which is how one
oversized grep result cost ~76k tokens/turn for the rest of a live run (turn 5's grep
matched inside `.dk/telemetry/runs/*.transcript.jsonl` and stayed in context until the
provider cut the run off with a 402). `dkd.agent.tools.TOOL_RESULT_MAX_CHARS` is the
module constant; the transcript keeps the PRE-cap size for future cost forensics.
"""

from __future__ import annotations

import json
from pathlib import Path

from dkd.agent.loop import LoopConfig, run_loop
from dkd.agent.tools import TOOL_RESULT_MAX_CHARS, ToolContext, cap_tool_result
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


def _read_events(runs_dir: Path, run_id: str) -> list[dict]:
    path = runs_dir / f"{run_id}.transcript.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _run(tmp_path: Path, run_id: str, streams: list) -> list[dict]:
    runs_dir = tmp_path / "runs"
    client = MockClient(streams)
    with open_recorder(runs_dir, run_id) as recorder:
        run_loop(
            client=client, model=_model(), system_prompt="sys", user_prompt="usr",
            tool_ctx=_ctx(tmp_path), recorder=recorder,
            config=LoopConfig(max_turns=5, timeout_s=10),
        )
    return _read_events(runs_dir, run_id)


def test_cap_tool_result_keeps_the_head_and_appends_a_note() -> None:
    text = "y" * (TOOL_RESULT_MAX_CHARS + 42)
    capped, truncated = cap_tool_result(text)
    assert truncated is True
    assert capped.startswith("y" * TOOL_RESULT_MAX_CHARS)
    assert "[truncated: 42 more chars" in capped
    assert "narrow your search" in capped


def test_cap_tool_result_passes_a_small_result_through_unchanged() -> None:
    capped, truncated = cap_tool_result("small")
    assert (capped, truncated) == ("small", False)


def test_a_large_tool_result_is_truncated_with_a_note(tmp_path: Path) -> None:
    big = "x" * (TOOL_RESULT_MAX_CHARS + 5_000)
    (tmp_path / "big.txt").write_text(big, encoding="utf-8")
    streams = [
        [tool_call_chunk(index=0, id="tc1", name="read_file", args='{"path":"big.txt"}'),
         usage_chunk(prompt=1, completion=1)],
        [text_chunk("done. <<DKD_COMPLETE>>", finish="stop"),
         usage_chunk(prompt=1, completion=1)],
    ]
    events = _run(tmp_path, "t-big", streams)
    tool_events = [e for e in events if e["type"] == "tool_call"]
    assert len(tool_events) == 1
    data = tool_events[0]["data"]
    assert data["truncated"] is True
    # `result_size` is the PRE-cap length — the point of recording it at all is to see
    # how big the real result was, not the (deliberately smaller) capped one.
    assert data["result_size"] == len(big)
    assert data["result_size"] > TOOL_RESULT_MAX_CHARS


def test_a_small_tool_result_is_not_truncated(tmp_path: Path) -> None:
    (tmp_path / "small.txt").write_text("hello\n", encoding="utf-8")
    streams = [
        [tool_call_chunk(index=0, id="tc1", name="read_file", args='{"path":"small.txt"}'),
         usage_chunk(prompt=1, completion=1)],
        [text_chunk("done. <<DKD_COMPLETE>>", finish="stop"),
         usage_chunk(prompt=1, completion=1)],
    ]
    events = _run(tmp_path, "t-small", streams)
    tool_events = [e for e in events if e["type"] == "tool_call"]
    data = tool_events[0]["data"]
    assert data["truncated"] is False
    assert data["result_size"] == len("hello\n")


def test_run_bash_cap_is_not_larger_than_the_general_cap() -> None:
    """run_bash keeps its own last-8KB cap; the general cap must not be smaller than
    that in a way that would make run_bash the odd one out, and must not be so much
    larger that run_bash output routinely exceeds it unnoticed."""
    assert TOOL_RESULT_MAX_CHARS >= 8192
