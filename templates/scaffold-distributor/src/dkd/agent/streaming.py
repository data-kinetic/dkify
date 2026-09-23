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
    #: OpenRouter's `reasoning_details` — opaque objects (signature, format, index, id,
    #: type, …) that MUST be echoed back verbatim on the assistant message that carries
    #: tool calls. Gemini's function-call thought signatures, DeepSeek's thinking-mode
    #: continuity and Anthropic's thinking block all depend on this round-trip; dropping
    #: it breaks multi-turn tool use once reasoning is on. Order matters (arrival order
    #: of first appearance), and fragments sharing an `index` are MERGED into one item
    #: per block — see `_merge_reasoning_detail_into`.
    reasoning_details: list[dict[str, Any]] = field(default_factory=list)


def _usage_from(usage: Any) -> TokenUsage:
    """Normalise provider usage into DISJOINT buckets: completion excludes thinking.

    OpenAI and OpenRouter report reasoning at `completion_tokens_details.reasoning_tokens`,
    and it is INCLUDED in `completion_tokens`, so it is subtracted out. A top-level
    `reasoning_tokens` (older NVIDIA shape, and the test mock) is already separate.
    """
    prompt = getattr(usage, "prompt_tokens", 0) or 0
    completion = getattr(usage, "completion_tokens", 0) or 0
    details = getattr(usage, "completion_tokens_details", None)
    if isinstance(details, dict):
        nested = details.get("reasoning_tokens")
    elif details is not None:
        nested = getattr(details, "reasoning_tokens", None)
    else:
        nested = None
    if isinstance(nested, int) and nested > 0:
        thinking = nested
        completion = max(0, completion - nested)
    else:
        thinking = getattr(usage, "reasoning_tokens", 0) or 0
    total = getattr(usage, "total_tokens", 0) or 0
    return TokenUsage(
        prompt=prompt,
        completion=completion,
        thinking=thinking,
        total=total or prompt + completion + thinking,
    )


#: Fields OpenRouter streams in pieces across fragments sharing an `index`; concatenated
#: in arrival order rather than overwritten. `text`/`summary` are plain reasoning; `data`
#: is the opaque payload of an encrypted (`reasoning.encrypted`) block.
_REASONING_DETAIL_CONCAT_FIELDS = frozenset({"text", "summary", "data"})


def _merge_reasoning_detail_into(existing: dict[str, Any], new: dict[str, Any]) -> None:
    """Merge one `reasoning_details` FRAGMENT into the item already accumulated for its
    `index`, per OpenRouter's reasoning-tokens guide (pass `reasoning_details` back as
    the assembled array, one element per block):

    - `text` / `summary` / `data` — arrive in pieces; concatenate.
    - `signature` — arrives on the LAST fragment; keep the latest non-null value.
    - everything else (`type`, `format`, `id`, and any future key) — the block's
      identity; keep the FIRST non-null value, never clobber it.
    """
    for key, value in new.items():
        if value is None:
            continue
        if key in _REASONING_DETAIL_CONCAT_FIELDS and isinstance(value, str):
            existing[key] = (existing.get(key) or "") + value
        elif key == "signature":
            existing[key] = value
        elif existing.get(key) is None:
            existing[key] = value


def _accumulate_reasoning_details(
    reasoning_details: list[dict[str, Any]],
    index_buf: dict[Any, dict[str, Any]],
    items: Iterable[Any],
) -> None:
    """Append/merge a chunk's `reasoning_details` fragments into `reasoning_details`,
    preserving order of first appearance. A fragment with no `index` is always its own
    item (never merged); a fragment whose `index` matches one already seen is merged
    into that existing item in place."""
    for raw in items:
        item = dict(raw)
        idx = item.get("index")
        if idx is None:
            reasoning_details.append(item)
            continue
        existing = index_buf.get(idx)
        if existing is None:
            index_buf[idx] = item
            reasoning_details.append(item)
        else:
            _merge_reasoning_detail_into(existing, item)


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
    reasoning_detail_buf: dict[Any, dict[str, Any]] = {}

    for chunk in chunks:
        # Usage chunk arrives at the end when include_usage is set.
        usage = getattr(chunk, "usage", None)
        if usage is not None:
            acc.usage = _usage_from(usage)

        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        choice = choices[0]
        delta = getattr(choice, "delta", None)
        finish_reason = getattr(choice, "finish_reason", None)
        if finish_reason:
            acc.finish_reason = finish_reason

        if delta is None:
            # Non-streaming path: no incremental delta, but a `message` may still carry
            # the COMPLETE `reasoning_details` list (OpenRouter's non-streamed shape).
            # It is already whole — one element per block — so it is passed through
            # UNCHANGED, not run through the fragment-merge logic below.
            message = getattr(choice, "message", None)
            details = getattr(message, "reasoning_details", None) if message is not None else None
            if details:
                acc.reasoning_details.extend(dict(d) for d in details)
            continue

        # Reasoning/thinking content (provider-specific).
        # OpenRouter streams `reasoning`; NVIDIA/DeepSeek stream `reasoning_content`.
        thinking = (
            getattr(delta, "reasoning", None)
            or getattr(delta, "reasoning_content", None)
            or getattr(delta, "thinking", None)
        )
        if thinking and on_thinking is not None:
            on_thinking(thinking)

        # `reasoning_details` — streamed as fragments; merge fragments sharing an
        # `index` into one item per block (see `_accumulate_reasoning_details`).
        details = getattr(delta, "reasoning_details", None)
        if details:
            _accumulate_reasoning_details(acc.reasoning_details, reasoning_detail_buf, details)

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
