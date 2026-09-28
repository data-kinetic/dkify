"""T331/T332 — stuck-loop early exit + non-firing-on-different-signatures."""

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


def test_stuck_loop_halts_at_threshold(tmp_path: Path) -> None:
    """T331 — 3 consecutive identical apply_patch errors triggers stuck_loop
    BEFORE max_turns is reached."""
    # Each turn: model emits an apply_patch tool_call with a corrupt diff.
    # The dispatcher's apply_patch returns "PATCH_FAILED ..." each time.
    bad_diff = '{"diff":"--- a/x\\n+++ b/x\\n@@ -1 +1,2 @@\\n-a\\n+a\\n+b"}'
    streams = [
        [
            tool_call_chunk(index=0, id=f"tc{i}", name="apply_patch", args=bad_diff),
            usage_chunk(prompt=10, completion=5),
        ]
        for i in range(10)  # plenty more than threshold
    ]
    client = MockClient(streams)

    # Materialize the file the diff references so apply_patch reaches git apply
    # (which fails for diff-syntax reasons rather than missing-file reasons —
    # ensures the PATCH_FAILED signature is consistent).
    (tmp_path / "x").write_text("a\n", encoding="utf-8")

    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-stuck") as recorder:
        with pytest.raises(LoopHalt) as exc_info:
            run_loop(
                client=client,
                model=_model(),
                system_prompt="sys",
                user_prompt="usr",
                tool_ctx=_ctx(tmp_path),
                recorder=recorder,
                config=LoopConfig(
                    max_turns=30,
                    timeout_s=30,
                    stuck_loop_streak_threshold=3,
                ),
            )
    assert exc_info.value.outcome == "stuck_loop"
    # Halted BEFORE exhausting max_turns (T331 acceptance).
    # Streak fires on the 4th turn check (after 3 failures).
    assert "streak detector fired at turn 3" in str(exc_info.value)


def test_streak_does_not_fire_on_differing_signatures(tmp_path: Path) -> None:
    """T332 — three errors with different signatures don't trigger stuck."""
    streams = []
    # The model emits 4 tool calls in a row, each with a different bogus path
    # that gets stripped from the signature differently. Wait — paths are
    # stripped only for /tmp paths. So we need genuinely different errors.
    # Use missing-file errors with different filenames (they appear in the
    # error text and are NOT stripped).
    for i in range(4):
        streams.append([
            tool_call_chunk(
                index=0, id=f"tc{i}", name="str_replace_editor",
                args=f'{{"path":"missing_{i}.txt","old_str":"x","new_str":"y"}}',
            ),
            usage_chunk(prompt=10, completion=5),
        ])
    # Then terminate cleanly.
    streams.append([
        text_chunk("done <<DKD_COMPLETE>>", finish="stop"),
        usage_chunk(prompt=20, completion=4),
    ])
    client = MockClient(streams)
    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-no-stuck") as recorder:
        result = run_loop(
            client=client,
            model=_model(),
            system_prompt="sys",
            user_prompt="usr",
            tool_ctx=_ctx(tmp_path),
            recorder=recorder,
            config=LoopConfig(
                max_turns=10, timeout_s=30, stuck_loop_streak_threshold=3,
            ),
        )
    # Loop ran to clean termination; no stuck halt.
    assert result.sentinel_seen is True
    assert result.turns == 5  # 4 tool turns + 1 terminating turn


def test_threshold_zero_disables_stuck_detector(tmp_path: Path) -> None:
    """A 0 threshold opts out of stuck detection entirely."""
    bad_diff = '{"diff":"--- a/x\\n+++ b/x\\n@@ -1 +1,2 @@\\n-a\\n+a\\n+b"}'
    streams = [
        [
            tool_call_chunk(index=0, id=f"tc{i}", name="apply_patch", args=bad_diff),
            usage_chunk(prompt=10, completion=5),
        ]
        for i in range(5)
    ]
    streams.append([
        text_chunk("done <<DKD_COMPLETE>>", finish="stop"),
        usage_chunk(prompt=20, completion=4),
    ])
    client = MockClient(streams)
    (tmp_path / "x").write_text("a\n", encoding="utf-8")
    runs_dir = tmp_path / "runs"
    with open_recorder(runs_dir, "test-no-detector") as recorder:
        result = run_loop(
            client=client,
            model=_model(),
            system_prompt="sys",
            user_prompt="usr",
            tool_ctx=_ctx(tmp_path),
            recorder=recorder,
            config=LoopConfig(
                max_turns=10,
                timeout_s=30,
                stuck_loop_streak_threshold=0,  # disabled
            ),
        )
    # Loop ran to natural termination despite repeated PATCH_FAILED.
    assert result.sentinel_seen is True
    assert result.top_error_pattern is None
