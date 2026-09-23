"""Item 7 — the context check counts tokens, not UTF-8 bytes. [NOLOG]"""

from __future__ import annotations

import base64
import json
import math
from datetime import date
from types import SimpleNamespace

import pytest

from dkd.agent.loop import LoopHalt
from dkd.budget import CHARS_PER_TOKEN, FRAMING_TOKENS, Budget, estimate_tokens
from dkd.registry import ModelAlias, Registry, RegistryError
from dkd.telemetry.report import PriceRow


def _client(calls: list[dict]) -> SimpleNamespace:
    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _wrapped(ctx: int, calls: list[dict]):
    model = ModelAlias("m", "openrouter", "vendor/m", False, ctx, ("family:x",))
    budget = Budget(None, {"m": PriceRow(1, 1, 1, date.today())})
    return budget.client(_client(calls), model)


def test_estimate_counts_ascii_at_chars_per_token() -> None:
    assert CHARS_PER_TOKEN == 3.0
    assert estimate_tokens("") == 0
    # For pure-ASCII text, UTF-8 bytes == characters, so the bytes/2 floor (see
    # test_estimate_floors_dense_ascii_content_at_bytes_over_two below) is always
    # >= chars/CHARS_PER_TOKEN and wins here: ceil(300/2) = 150, not ceil(300/3) = 100.
    assert estimate_tokens("x" * 300) == 150


def test_estimate_counts_each_non_ascii_char_as_a_token() -> None:
    # CJK is ~1+ token per character; a chars/N estimate alone would undercount it 3x.
    # "漢" is 3 UTF-8 bytes, so the byte floor (135 = ceil(270/2)) also exceeds the
    # 1-token-per-char heuristic (90) here and wins.
    assert estimate_tokens("漢" * 90) == 135


def test_estimate_floors_dense_ascii_content_at_bytes_over_two() -> None:
    """A 4,000-char hex string, a base64 blob and a dense numeric JSON array each
    estimate at least bytes / 2: measured against a real tokenizer (o200k_base),
    the char heuristic alone under-counts this kind of dense, low-entropy content —
    exactly the tool output coding agents read — by up to ~2x."""
    hex_blob = ("0123456789abcdef" * 250)[:4000]
    assert len(hex_blob) == 4000
    base64_blob = base64.b64encode(bytes(range(256)) * 20).decode("ascii")
    numeric_json = json.dumps([i for i in range(5000)])
    for text in (hex_blob, base64_blob, numeric_json):
        floor = math.ceil(len(text.encode("utf-8")) / 2)
        assert estimate_tokens(text) >= floor


def test_estimate_of_ascii_prose_is_governed_by_the_stricter_bound() -> None:
    """estimate_tokens returns max(char heuristic, bytes/2). Ordinary English prose
    is pure ASCII, and for pure-ASCII text UTF-8 byte count equals character count —
    so the byte floor (effectively 2 chars/token) is always >= the char heuristic
    (CHARS_PER_TOKEN = 3 chars/token) for prose exactly as it is for hex or base64:
    length alone cannot distinguish "dense" from "prose" content. The byte floor
    therefore governs prose too, and this over-counts it even further (still safe:
    it never produces an estimate below the char heuristic)."""
    paragraph = (
        "The quick brown fox jumps over the lazy dog near the riverbank at dusk, "
        "watching the sun set behind the hills while birds circle slowly overhead."
    )
    assert all(ord(ch) < 128 for ch in paragraph)
    char_heuristic = math.ceil(len(paragraph) / CHARS_PER_TOKEN)
    byte_floor = math.ceil(len(paragraph.encode("utf-8")) / 2)
    assert byte_floor >= char_heuristic
    assert estimate_tokens(paragraph) == byte_floor


def test_prompt_that_fits_in_tokens_but_not_in_bytes_is_sent() -> None:
    calls: list[dict] = []
    client = _wrapped(ctx=100_000, calls=calls)
    # ~150 KB of JSON (over ctx in bytes) but ~50k estimated tokens (under ctx).
    client.chat.completions.create(
        messages=[{"role": "user", "content": "x" * 150_000}], max_tokens=1_000
    )
    assert len(calls) == 1


def test_prompt_that_does_not_fit_in_tokens_is_refused_before_the_provider() -> None:
    calls: list[dict] = []
    client = _wrapped(ctx=100_000, calls=calls)
    with pytest.raises(LoopHalt) as exc:
        client.chat.completions.create(
            messages=[{"role": "user", "content": "x" * 400_000}], max_tokens=1_000
        )
    assert exc.value.outcome == "model_error"
    assert "tokens" in str(exc.value)
    assert calls == []


def test_max_tokens_counts_against_the_window() -> None:
    calls: list[dict] = []
    client = _wrapped(ctx=10_000, calls=calls)
    with pytest.raises(LoopHalt):
        client.chat.completions.create(
            messages=[{"role": "user", "content": "hi"}], max_tokens=10_000 - FRAMING_TOKENS
        )
    assert calls == []


def test_tool_schemas_count_against_the_window() -> None:
    """The whole payload is measured, so a large `tools` list can overflow ctx on
    its own even when the messages alone would fit comfortably."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": f"tool_{i}",
                "description": "A moderately detailed description of what this tool does. " * 5,
                "parameters": {
                    "type": "object",
                    "properties": {"x": {"type": "string"}, "y": {"type": "integer"}},
                },
            },
        }
        for i in range(20)
    ]

    fits_calls: list[dict] = []
    _wrapped(ctx=1_000, calls=fits_calls).chat.completions.create(
        messages=[{"role": "user", "content": "hi"}], max_tokens=10
    )
    assert len(fits_calls) == 1

    overflow_calls: list[dict] = []
    with pytest.raises(LoopHalt):
        _wrapped(ctx=1_000, calls=overflow_calls).chat.completions.create(
            messages=[{"role": "user", "content": "hi"}], max_tokens=10, tools=tools
        )
    assert overflow_calls == []


def _raw(ctx: object) -> dict:
    body: dict = {"provider": "p", "id": "v/m", "tags": ["family:x"]}
    if ctx is not None:
        body["ctx"] = ctx
    return {"providers": {"p": {"api_key_env": "K"}}, "models": {"m": body}}


@pytest.mark.parametrize("ctx", [None, 0, -5, "lots", True, 131072.0])
def test_registry_refuses_a_model_without_a_positive_ctx(ctx: object) -> None:
    with pytest.raises(RegistryError, match="ctx"):
        Registry.from_dict(_raw(ctx))


def test_registry_ctx_error_names_the_file_and_the_fix() -> None:
    with pytest.raises(RegistryError) as exc:
        Registry.from_dict(_raw(None))
    message = str(exc.value)
    assert "model 'm'" in message
    assert "got None" in message
    assert 'ctx: <tokens>' in message
    assert "models.m" in message
    assert ".dk/distributor.yaml" in message


def test_registry_accepts_a_positive_ctx() -> None:
    assert Registry.from_dict(_raw(131072)).get("m").ctx == 131072
