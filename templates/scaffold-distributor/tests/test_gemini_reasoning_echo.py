"""Gemini's `reasoning_details` survive the stream and are echoed back whole. [NOLOG]

Live failure (DK-OS-v3 on dkify 9f08d41, scaffold `docs` alias =
`google/gemini-3.5-flash-lite` via OpenRouter): T027 died at turn 24 with
`Gemini models require OpenRouter reasoning details to be preserved in each request`,
and T024 burned 30 turns re-exploring.

The shapes below follow OpenRouter's reasoning-tokens guide ("Reasoning Details API
Shape": `reasoning.text` / `reasoning.encrypted`, common fields `id`, `format`, `index`;
format `google-gemini-v1`) and OpenRouter's own streaming client
(`@openrouter/ai-sdk-provider`), where a Gemini turn streams its thought text as
`reasoning.text` fragments and the function call's thought signature as ONE
`reasoning.encrypted` item (id = the tool call's id) — and both carry `index: 0`.
Merging purely by `index` folded the encrypted item INTO the text item, so the thought
signature never went back as its own block.
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from dkd.agent.loop import LoopConfig, echo_reasoning_details, run_loop
from dkd.agent.streaming import drain_stream
from dkd.agent.tools import ToolContext
from dkd.config import Sandbox
from dkd.registry import ModelAlias
from dkd.telemetry.recorder import open_recorder

GEMINI = "google-gemini-v1"


def _gemini_model() -> ModelAlias:
    return ModelAlias(
        alias="docs", provider="openrouter", id="google/gemini-3.5-flash-lite",
        thinking=True, ctx=1_000_000, tags=("docs", "family:google"),
    )


def _chunk(
    *,
    reasoning: str | None = None,
    reasoning_details: list[dict[str, Any]] | None = None,
    content: str | None = None,
    tool_calls: list[Any] | None = None,
    finish_reason: str | None = None,
    usage: Any = None,
) -> SimpleNamespace:
    delta = SimpleNamespace(
        role="assistant",
        content=content,
        reasoning=reasoning,
        reasoning_details=reasoning_details,
        tool_calls=tool_calls or [],
    )
    return SimpleNamespace(
        usage=usage, choices=[SimpleNamespace(index=0, delta=delta, finish_reason=finish_reason)]
    )


def _tc(index: int, id: str, name: str, arguments: str) -> SimpleNamespace:
    return SimpleNamespace(
        index=index, id=id, type="function",
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _usage() -> SimpleNamespace:
    return SimpleNamespace(
        prompt_tokens=100, completion_tokens=40, total_tokens=140,
        completion_tokens_details=SimpleNamespace(reasoning_tokens=25),
    )


def _gemini_turn(turn: int, calls: list[tuple[str, str, str]]) -> tuple[list[Any], list[dict]]:
    """One realistic Gemini tool-calling turn as OpenRouter streams it, plus the
    `reasoning_details` OpenRouter's NON-streamed response would carry for it.

    - thought text arrives as `reasoning.text` fragments, all at index 0;
    - the first function call arrives with its thought signature as a single
      `reasoning.encrypted` item — ALSO index 0 — whose id is the tool call's id;
    - a parallel second call carries no signature (Gemini signs the first call only);
    - Gemini ends a tool-call turn with finish_reason "stop", not "tool_calls".
    """
    t1 = f"**Planning turn {turn}**\n\nI should look at"
    t2 = " the files before editing."
    sig = f"CiQBjz1rX{turn}Q2hLx0vYk3sT9f+W7uA/EtD1fQ8nZr4Kc5Jm6YbHgPq==".replace("/", "_")
    first_id = calls[0][0]
    chunks: list[Any] = [
        _chunk(reasoning=t1, reasoning_details=[
            {"type": "reasoning.text", "text": t1, "format": GEMINI, "index": 0},
        ]),
        _chunk(reasoning=t2, reasoning_details=[
            {"type": "reasoning.text", "text": t2, "format": GEMINI, "index": 0},
        ]),
    ]
    for i, (call_id, name, args) in enumerate(calls):
        details = (
            [{"type": "reasoning.encrypted", "data": sig, "id": first_id,
              "format": GEMINI, "index": 0}]
            if i == 0 else None
        )
        chunks.append(_chunk(reasoning_details=details, tool_calls=[_tc(i, call_id, name, args)]))
    chunks.append(_chunk(finish_reason="stop"))
    chunks.append(SimpleNamespace(usage=_usage(), choices=[]))
    expected = [
        {"type": "reasoning.text", "text": t1 + t2, "format": GEMINI, "index": 0},
        {"type": "reasoning.encrypted", "data": sig, "id": first_id, "format": GEMINI,
         "index": 0},
    ]
    return chunks, expected


# --- the accumulator -------------------------------------------------------


def test_gemini_stream_accumulates_to_the_non_streamed_reasoning_details() -> None:
    chunks, expected = _gemini_turn(1, [
        ("tool_read_file_a1", "read_file", '{"path":"README.md"}'),
        ("tool_list_dir_b2", "list_dir", '{"path":"docs"}'),
    ])
    resp = drain_stream(chunks)
    assert resp.reasoning_details == expected
    assert [tc.id for tc in resp.tool_calls] == ["tool_read_file_a1", "tool_list_dir_b2"]


def test_encrypted_item_sharing_an_index_with_text_is_its_own_item() -> None:
    """Different `type`s at the same `index` are different blocks, never merged."""
    resp = drain_stream([
        _chunk(reasoning_details=[{"type": "reasoning.text", "text": "a", "index": 0}]),
        _chunk(reasoning_details=[
            {"type": "reasoning.encrypted", "data": "SIG", "id": "tool_1", "index": 0}
        ]),
        _chunk(finish_reason="stop"),
    ])
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "text": "a", "index": 0},
        {"type": "reasoning.encrypted", "data": "SIG", "id": "tool_1", "index": 0},
    ]


def test_two_encrypted_items_at_the_same_index_stay_separate_and_unmodified() -> None:
    """An encrypted blob is opaque and arrives whole: two of them are two blocks, never
    one concatenated `data` (which would be a corrupted thought signature)."""
    a = {"type": "reasoning.encrypted", "data": "AAAA", "id": "tool_1", "format": GEMINI,
         "index": 0}
    b = {"type": "reasoning.encrypted", "data": "BBBB", "id": "tool_2", "format": GEMINI,
         "index": 0}
    resp = drain_stream([
        _chunk(reasoning_details=[dict(a)]), _chunk(reasoning_details=[dict(b)]),
        _chunk(finish_reason="stop"),
    ])
    assert resp.reasoning_details == [a, b]


def test_text_after_an_encrypted_item_starts_a_new_text_block_in_arrival_order() -> None:
    """Order is part of the contract ("you cannot rearrange or modify the sequence"):
    text resumed after a signature is a new block AFTER it, not folded back before it."""
    resp = drain_stream([
        _chunk(reasoning_details=[{"type": "reasoning.text", "text": "one", "index": 0}]),
        _chunk(reasoning_details=[
            {"type": "reasoning.encrypted", "data": "S1", "id": "tool_1", "index": 0}
        ]),
        _chunk(reasoning_details=[{"type": "reasoning.text", "text": "two", "index": 0}]),
        _chunk(reasoning_details=[{"type": "reasoning.text", "text": "!", "index": 0}]),
        _chunk(finish_reason="stop"),
    ])
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "text": "one", "index": 0},
        {"type": "reasoning.encrypted", "data": "S1", "id": "tool_1", "index": 0},
        {"type": "reasoning.text", "text": "two!", "index": 0},
    ]


def test_unsigned_gemini_text_is_accumulated_as_received() -> None:
    """No signature is invented or dropped while accumulating: the item is kept exactly
    as streamed (the echo then strips it; see the fix-round-1 tests below)."""
    resp = drain_stream([
        _chunk(reasoning_details=[
            {"type": "reasoning.text", "text": "t", "signature": None, "format": GEMINI,
             "index": 0}
        ]),
        _chunk(finish_reason="stop"),
    ])
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "text": "t", "signature": None, "format": GEMINI, "index": 0}
    ]


# --- the echo, across the whole history ------------------------------------


class _SnapshotCompletions:
    """Records a DEEP COPY of each request, so a later turn mutating the shared
    `messages` list can't make an earlier request look right after the fact."""

    def __init__(self, streams: list[list[Any]]) -> None:
        self._streams = list(streams)
        self.requests: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.requests.append(copy.deepcopy(kwargs))
        return iter(self._streams.pop(0))


class _SnapshotClient:
    def __init__(self, streams: list[list[Any]]) -> None:
        self.completions = _SnapshotCompletions(streams)
        self.chat = SimpleNamespace(completions=self.completions)


def test_every_assistant_message_in_history_carries_its_own_reasoning_details(
    tmp_path: Path,
) -> None:
    (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    turn1, expected1 = _gemini_turn(1, [
        ("tool_read_file_a1", "read_file", '{"path":"README.md"}'),
        ("tool_list_dir_b2", "list_dir", '{"path":"docs"}'),
    ])
    turn2, expected2 = _gemini_turn(2, [("tool_read_file_c3", "read_file",
                                         '{"path":"README.md"}')])
    final = [
        _chunk(content="Done. <<DKD_COMPLETE>>", finish_reason="stop"),
        SimpleNamespace(usage=_usage(), choices=[]),
    ]
    client = _SnapshotClient([turn1, turn2, final])
    with open_recorder(tmp_path / "runs", "gem-1") as recorder:
        run_loop(
            client=client, model=_gemini_model(), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=5, timeout_s=30),
        )

    reqs = client.completions.requests
    assert len(reqs) == 3

    def assistants(req: dict[str, Any]) -> list[dict[str, Any]]:
        return [m for m in req["messages"] if m["role"] == "assistant"]

    # Request 2: the one prior assistant message, tool_calls AND reasoning_details on it.
    # (Echoed = the accumulated list minus unsigned Gemini text; see the fix-round-1 tests.)
    echo1, echo2 = echo_reasoning_details(expected1), echo_reasoning_details(expected2)
    assert echo1 and echo2
    [a1] = assistants(reqs[1])
    assert [tc["id"] for tc in a1["tool_calls"]] == ["tool_read_file_a1", "tool_list_dir_b2"]
    assert a1["reasoning_details"] == echo1

    # Request 3: EVERY prior assistant message still carries its OWN list, unmodified.
    a1_again, a2 = assistants(reqs[2])
    assert a1_again["reasoning_details"] == echo1
    assert a2["reasoning_details"] == echo2
    assert [tc["id"] for tc in a2["tool_calls"]] == ["tool_read_file_c3"]
    # The reasoning is echoed on the assistant message, not on the tool results.
    assert all("reasoning_details" not in m for m in reqs[2]["messages"]
               if m["role"] != "assistant")


# --- Review fix round 1 -----------------------------------------------------
# Ruling: strip unsigned Gemini `reasoning.text` on echo, as OpenRouter's own SDK does
# (@openrouter/ai-sdk-provider issue #418 / PR #468: unsigned Gemini thought text sent
# back causes "Corrupted thought signature"). Encrypted items are always kept; other
# providers' items are untouched; the accumulated (telemetry) list stays whole.


def test_echo_strips_unsigned_gemini_text_but_keeps_everything_else() -> None:
    from dkd.agent.loop import _serialize_assistant
    from dkd.agent.streaming import DrainedResponse

    unsigned_gemini = {"type": "reasoning.text", "text": "t", "format": GEMINI, "index": 0}
    null_sig_gemini = {"type": "reasoning.text", "text": "u", "signature": None,
                       "format": GEMINI, "index": 0}
    signed_gemini = {"type": "reasoning.text", "text": "s", "signature": "SIG",
                     "format": GEMINI, "index": 1}
    encrypted = {"type": "reasoning.encrypted", "data": "BLOB", "id": "tool_1",
                 "format": GEMINI, "index": 0}
    unsigned_other = {"type": "reasoning.text", "text": "o", "format": "openai-responses-v1",
                      "index": 0}
    unsigned_anthropic = {"type": "reasoning.text", "text": "a",
                          "format": "anthropic-claude-v1", "index": 0}
    gemini_summary = {"type": "reasoning.summary", "summary": "s", "format": GEMINI,
                      "index": 2}
    full = [unsigned_gemini, null_sig_gemini, signed_gemini, encrypted, unsigned_other,
            unsigned_anthropic, gemini_summary]
    resp = DrainedResponse(content="", reasoning_details=[dict(d) for d in full])

    msg = _serialize_assistant(resp)

    assert msg["reasoning_details"] == [signed_gemini, encrypted, unsigned_other,
                                        unsigned_anthropic, gemini_summary]
    assert resp.reasoning_details == full  # the accumulated list (telemetry) is untouched


def test_echo_omits_the_key_when_only_unsigned_gemini_text_remains() -> None:
    from dkd.agent.loop import _serialize_assistant
    from dkd.agent.streaming import DrainedResponse

    resp = DrainedResponse(content="hi", reasoning_details=[
        {"type": "reasoning.text", "text": "t", "format": GEMINI, "index": 0}])
    assert "reasoning_details" not in _serialize_assistant(resp)


def test_gemini_history_echo_keeps_each_turns_signature_and_drops_its_unsigned_text(
    tmp_path: Path,
) -> None:
    (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")
    turn1, expected1 = _gemini_turn(1, [("tool_read_file_a1", "read_file",
                                         '{"path":"README.md"}')])
    turn2, expected2 = _gemini_turn(2, [("tool_read_file_c3", "read_file",
                                         '{"path":"README.md"}')])
    final = [_chunk(content="Done. <<DKD_COMPLETE>>", finish_reason="stop"),
             SimpleNamespace(usage=_usage(), choices=[])]
    client = _SnapshotClient([turn1, turn2, final])
    with open_recorder(tmp_path / "runs", "gem-2") as recorder:
        run_loop(
            client=client, model=_gemini_model(), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=5, timeout_s=30),
        )
    a1, a2 = [m for m in client.completions.requests[2]["messages"] if m["role"] == "assistant"]
    # expected[1] is the turn's encrypted signature; expected[0] its unsigned text.
    assert a1["reasoning_details"] == [expected1[1]]
    assert a2["reasoning_details"] == [expected2[1]]


def test_a_typeless_fragment_after_an_encrypted_item_joins_the_text_before_it() -> None:
    """A signature-only (typeless) fragment arriving after the encrypted item at the same
    index belongs to the preceding text block, not to a new orphan item."""
    resp = drain_stream([
        _chunk(reasoning_details=[{"type": "reasoning.text", "text": "a", "index": 0}]),
        _chunk(reasoning_details=[
            {"type": "reasoning.encrypted", "data": "S1", "id": "tool_1", "index": 0}]),
        _chunk(reasoning_details=[{"index": 0, "signature": "TEXT-SIG"}]),
        _chunk(finish_reason="stop"),
    ])
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "text": "a", "index": 0, "signature": "TEXT-SIG"},
        {"type": "reasoning.encrypted", "data": "S1", "id": "tool_1", "index": 0},
    ]
