"""SSE drainer — accumulates tool_call deltas by index, captures usage, returns the message."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from dkd.telemetry.schema import TokenUsage

DKD_SENTINEL = "<<DKD_COMPLETE>>"


@dataclass
class AccumulatedToolCall:
    id: str = ""
    name: str = ""
    arguments: str = ""


@dataclass
class DrainedResponse:
    content: str = ""
    tool_calls: list[AccumulatedToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    sentinel_seen: bool = False


def drain_stream(
    chunks: Iterable[Any],
    *,
    on_delta: Any | None = None,
    on_thinking: Any | None = None,
) -> DrainedResponse:
    """Drain a streamed chat-completions response into a single DrainedResponse.

    Accumulates tool_call deltas by their `index` field. Captures usage from the
    final chunk (requires `stream_options={"include_usage": True}`).

    Optional callbacks let callers stream content live to a transcript or terminal.
    """
    acc = DrainedResponse()
    tool_call_buf: dict[int, AccumulatedToolCall] = {}

    for chunk in chunks:
        # Usage chunk arrives at the end when include_usage is set.
        usage = getattr(chunk, "usage", None)
        if usage is not None:
            acc.usage = TokenUsage(
                prompt=getattr(usage, "prompt_tokens", 0) or 0,
                completion=getattr(usage, "completion_tokens", 0) or 0,
                thinking=getattr(usage, "reasoning_tokens", 0) or 0,
                total=getattr(usage, "total_tokens", 0) or 0,
            )
            if acc.usage.total == 0:
                acc.usage.total = acc.usage.prompt + acc.usage.completion + acc.usage.thinking

        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        choice = choices[0]
        delta = getattr(choice, "delta", None)
        finish_reason = getattr(choice, "finish_reason", None)
        if finish_reason:
            acc.finish_reason = finish_reason

        if delta is None:
            continue

        # Reasoning/thinking content (provider-specific).
        thinking = getattr(delta, "reasoning_content", None) or getattr(
            delta, "thinking", None
        )
        if thinking and on_thinking is not None:
            on_thinking(thinking)

        content = getattr(delta, "content", None)
        if content:
            acc.content += content
            if on_delta is not None:
                on_delta(content)
            if DKD_SENTINEL in acc.content:
                acc.sentinel_seen = True

        tcs = getattr(delta, "tool_calls", None) or []
        for tc in tcs:
            idx = getattr(tc, "index", 0) or 0
            buf = tool_call_buf.setdefault(idx, AccumulatedToolCall())
            tc_id = getattr(tc, "id", None)
            if tc_id:
                buf.id = tc_id
            fn = getattr(tc, "function", None)
            if fn is not None:
                name = getattr(fn, "name", None)
                if name:
                    buf.name = name
                args = getattr(fn, "arguments", None)
                if args:
                    buf.arguments += args

    acc.tool_calls = [tool_call_buf[i] for i in sorted(tool_call_buf)]
    return acc


def loop_should_terminate(resp: DrainedResponse) -> bool:
    """Per FR-005 + clarification Q4: stop on sentinel OR finish_reason==stop with no tools."""
    if resp.sentinel_seen:
        return True
    if resp.finish_reason == "stop" and not resp.tool_calls:
        return True
    return False
