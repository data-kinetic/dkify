"""Item 7 — the context check counts tokens, not UTF-8 bytes. [NOLOG]"""

from __future__ import annotations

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
    assert estimate_tokens("x" * 300) == 100
    assert estimate_tokens("") == 0


def test_estimate_counts_each_non_ascii_char_as_a_token() -> None:
    # CJK is ~1+ token per character; a chars/N estimate alone would undercount it 3x.
    assert estimate_tokens("漢" * 90) == 90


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


def _raw(ctx: object) -> dict:
    body: dict = {"provider": "p", "id": "v/m", "tags": ["family:x"]}
    if ctx is not None:
        body["ctx"] = ctx
    return {"providers": {"p": {"api_key_env": "K"}}, "models": {"m": body}}


@pytest.mark.parametrize("ctx", [None, 0, -5, "lots"])
def test_registry_refuses_a_model_without_a_positive_ctx(ctx: object) -> None:
    with pytest.raises(RegistryError, match="ctx"):
        Registry.from_dict(_raw(ctx))


def test_registry_accepts_a_positive_ctx() -> None:
    assert Registry.from_dict(_raw(131072)).get("m").ctx == 131072
