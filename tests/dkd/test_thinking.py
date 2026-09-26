"""Item 9 — thinking is enabled on OpenRouter and its tokens are recorded. [NOLOG]"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from dkd.agent.loop import LoopConfig, LoopHalt, _serialize_assistant, run_loop
from dkd.agent.streaming import DrainedResponse, drain_stream
from dkd.agent.thinking import kwargs_for
from dkd.agent.tools import ToolContext
from dkd.config import Sandbox
from dkd.providers.preferences import DEFAULT_OPENROUTER_PREFERENCES, with_provider_preferences
from dkd.registry import ModelAlias, Registry, RegistryError
from dkd.telemetry.recorder import open_recorder
from dkd.verify.reviewer import review
from tests.dkd._mock_openai import MockClient, text_chunk, tool_call_chunk, usage_chunk
from tests.dkd._roster import roster


def _model(provider: str, *, thinking: bool = True) -> ModelAlias:
    return ModelAlias(
        alias="sonnet", provider=provider, id="anthropic/claude-sonnet-5",
        thinking=thinking, ctx=1_000_000, tags=("code", "family:anthropic"),
    )


def _openrouter_usage(prompt: int, completion: int, reasoning: int) -> SimpleNamespace:
    """The shape OpenRouter and OpenAI return: reasoning is INSIDE completion_tokens."""
    return SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=reasoning),
        ),
        choices=[],
    )


def _reasoning_chunk(text: str) -> SimpleNamespace:
    delta = SimpleNamespace(content=None, tool_calls=[], reasoning=text)
    return SimpleNamespace(usage=None, choices=[SimpleNamespace(delta=delta, finish_reason=None)])


def test_openrouter_thinking_model_sends_the_reasoning_object() -> None:
    assert kwargs_for(_model("openrouter")) == {"extra_body": {"reasoning": {"effort": "medium"}}}
    assert kwargs_for(_model("openrouter"), effort="high") == {
        "extra_body": {"reasoning": {"effort": "high"}}
    }


def test_openrouter_non_thinking_model_sends_nothing() -> None:
    assert kwargs_for(_model("openrouter", thinking=False)) == {}


def test_openai_uses_the_chat_completions_parameter_name() -> None:
    # chat.completions.create has no `reasoning=` keyword; it takes `reasoning_effort`.
    assert kwargs_for(_model("openai")) == {"reasoning_effort": "medium"}


def test_nvidia_is_unchanged() -> None:
    assert kwargs_for(_model("nvidia")) == {
        "extra_body": {"chat_template_kwargs": {"thinking": True}}
    }


def test_reasoning_tokens_come_from_completion_tokens_details() -> None:
    resp = drain_stream([text_chunk("ok", finish="stop"), _openrouter_usage(100, 50, 30)])
    assert resp.usage.thinking == 30
    # Disjoint buckets: completion is the visible output only, so a report that prices
    # completion and thinking separately does not bill the 30 reasoning tokens twice.
    assert resp.usage.completion == 20
    assert resp.usage.prompt == 100
    assert resp.usage.total == 150


def test_legacy_top_level_reasoning_tokens_are_still_read() -> None:
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, reasoning_tokens=7,
                            total_tokens=22)
    resp = drain_stream([SimpleNamespace(usage=usage, choices=[])])
    assert resp.usage.thinking == 7
    assert resp.usage.completion == 5


def test_openrouter_reasoning_deltas_reach_the_thinking_callback() -> None:
    seen: list[str] = []
    drain_stream([_reasoning_chunk("let me think"), text_chunk("done", finish="stop")],
                 on_thinking=seen.append)
    assert seen == ["let me think"]


def test_loop_sends_reasoning_and_records_thinking_tokens(tmp_path: Path) -> None:
    client = MockClient([[
        _reasoning_chunk("plan"),
        text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
        _openrouter_usage(200, 80, 60),
    ]])
    with open_recorder(tmp_path / "runs", "think-1") as recorder:
        result = run_loop(
            client=client, model=_model("openrouter"), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=3, timeout_s=10),
        )
    sent = client.completions_obj.calls[0]
    assert sent["extra_body"] == {"reasoning": {"effort": "medium"}}
    assert "reasoning" not in sent
    assert result.tokens.thinking == 60
    assert result.tokens.completion == 20
    # Controller ruling: Anthropic via OpenRouter rejects `temperature` alongside
    # `reasoning`. `_model("openrouter")` has thinking=True, so kwargs_for sent the
    # reasoning object above; temperature must not also be sent.
    assert "temperature" not in sent


def test_loop_still_sends_temperature_when_reasoning_is_off(tmp_path: Path) -> None:
    """Non-thinking models are unaffected by the reasoning/temperature conflict."""
    client = MockClient([[
        text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
        _openrouter_usage(10, 5, 0),
    ]])
    with open_recorder(tmp_path / "runs", "think-2") as recorder:
        run_loop(
            client=client, model=_model("openrouter", thinking=False),
            system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=3, timeout_s=10),
        )
    sent = client.completions_obj.calls[0]
    assert "extra_body" not in sent
    assert sent["temperature"] == 0.2


def test_null_completion_tokens_details_means_no_thinking() -> None:
    """OpenRouter sends `completion_tokens_details: null` for non-reasoning upstreams."""
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15,
                            completion_tokens_details=None)
    resp = drain_stream([SimpleNamespace(usage=usage, choices=[])])
    assert (resp.usage.prompt, resp.usage.completion, resp.usage.thinking) == (10, 5, 0)


def test_reasoning_larger_than_completion_never_goes_negative() -> None:
    resp = drain_stream([_openrouter_usage(10, 5, 9)])
    assert resp.usage.completion == 0
    assert resp.usage.thinking == 9


def test_kwargs_for_and_provider_preferences_both_survive_the_merge() -> None:
    """PR 2's `with_provider_preferences` merges `extra_body["provider"]` into the
    kwargs `kwargs_for` returns; both `provider` and `reasoning` must survive for an
    OpenRouter thinking model — neither key may overwrite the other."""
    model = roster().registry.get("sonnet")  # openrouter, thinking=True, has preferences
    kwargs = with_provider_preferences(kwargs_for(model), model)
    assert kwargs["extra_body"]["reasoning"] == {"effort": "medium"}
    assert kwargs["extra_body"]["provider"] == DEFAULT_OPENROUTER_PREFERENCES


def test_reviewer_does_not_enable_reasoning_and_omits_temperature_on_openrouter() -> None:
    """The reviewer never calls `kwargs_for`, so reasoning is not enabled for it today;
    the temperature/reasoning conflict this task fixes in `run_loop` does not apply to
    `review()`. This test pins that (documented) scope boundary.

    The OpenRouter judge's structured call sends `require_parameters: true`, and
    gpt-6-sol does not list `temperature` in `supported_parameters`, so that call sends
    no temperature at all (it would otherwise leave no host). The `<json>` fallback path,
    which keeps `require_parameters: false`, still sends 0.0."""
    client = MockClient([])
    client.queue_non_stream('<json>{"score":4,"approved":true,"blockers":[],"nits":[]}</json>')
    review(client, reviewer_model=roster().registry.get("judge"), prompt="diff")
    sent = client.completions_obj.calls[0]
    assert "temperature" not in sent
    assert "reasoning" not in sent.get("extra_body", {})


# --- Fix round 1 ---------------------------------------------------------------
# Controller-ruled fixes to the approved Task 2 change, before merge:
#   1. carry `reasoning_details` across tool-call turns
#   2. double `max_tokens` when reasoning is enabled
#   3. per-alias `reasoning_effort:` (minor)
#   5. `_usage_from` should accept a dict-shaped `completion_tokens_details` (minor)


def _reasoning_details_chunk(items: list[dict]) -> SimpleNamespace:
    delta = SimpleNamespace(content=None, tool_calls=[], reasoning_details=items)
    return SimpleNamespace(usage=None, choices=[SimpleNamespace(delta=delta, finish_reason=None)])


def test_reasoning_details_deltas_are_accumulated_in_order() -> None:
    first = [{"type": "reasoning.text", "text": "step one", "index": 0}]
    second = [{"type": "reasoning.text", "text": "step two", "index": 1, "signature": "sig-a"}]
    resp = drain_stream([
        _reasoning_details_chunk(first),
        _reasoning_details_chunk(second),
        text_chunk("done", finish="stop"),
    ])
    assert resp.reasoning_details == [*first, *second]


# --- Fix round 2 -----------------------------------------------------------
# Re-review finding 1 NOT ADDRESSED: OpenRouter streams one reasoning block across
# several deltas sharing the same `index` (text in pieces, `signature` on the last
# piece); blind `.extend()` echoed each fragment back as its own item instead of one
# assembled block per index, which an upstream rebuilding Anthropic thinking blocks
# would likely reject.


def test_reasoning_details_fragments_with_the_same_index_are_merged_into_one_item() -> None:
    """The reviewer's exact four-fragment case for one index-0 `reasoning.text` block:
    three unsigned text pieces plus a signature-only piece must become ONE item."""
    fragments = [
        [{"type": "reasoning.text", "index": 0, "text": "Let me"}],
        [{"type": "reasoning.text", "index": 0, "text": " read the"}],
        [{"type": "reasoning.text", "index": 0, "text": " file."}],
        [{"type": "reasoning.text", "index": 0, "text": "", "signature": "SIG"}],
    ]
    resp = drain_stream(
        [_reasoning_details_chunk(f) for f in fragments] + [text_chunk("done", finish="stop")]
    )
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "index": 0, "text": "Let me read the file.", "signature": "SIG"}
    ]


def test_reasoning_details_two_interleaved_indices_give_two_merged_items_in_order() -> None:
    fragments = [
        [{"type": "reasoning.text", "index": 0, "text": "a"}],
        [{"type": "reasoning.text", "index": 1, "text": "x"}],
        [{"type": "reasoning.text", "index": 0, "text": "b", "signature": "S0"}],
        [{"type": "reasoning.text", "index": 1, "text": "y", "signature": "S1"}],
    ]
    resp = drain_stream(
        [_reasoning_details_chunk(f) for f in fragments] + [text_chunk("done", finish="stop")]
    )
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "index": 0, "text": "ab", "signature": "S0"},
        {"type": "reasoning.text", "index": 1, "text": "xy", "signature": "S1"},
    ]


def test_reasoning_details_encrypted_items_are_never_concatenated() -> None:
    """Superseded rule: `data` used to be concatenated across same-index encrypted items.
    An encrypted item is an opaque blob that arrives whole (Gemini: one thought
    signature per function call, all at index 0), so two of them are two blocks;
    joining them corrupts both. See tests/test_gemini_reasoning_echo.py."""
    fragments = [
        [{"type": "reasoning.encrypted", "index": 0, "data": "abc"}],
        [{"type": "reasoning.encrypted", "index": 0, "data": "def"}],
    ]
    resp = drain_stream(
        [_reasoning_details_chunk(f) for f in fragments] + [text_chunk("done", finish="stop")]
    )
    assert resp.reasoning_details == [
        {"type": "reasoning.encrypted", "index": 0, "data": "abc"},
        {"type": "reasoning.encrypted", "index": 0, "data": "def"},
    ]


def test_reasoning_details_merge_keeps_first_identity_fields_and_last_signature() -> None:
    """type/format/id: first non-null value wins. signature: LAST non-null value wins
    (it lands on the final fragment). Any other key: copied across only if unset."""
    fragments = [
        [{"type": "reasoning.text", "index": 0, "id": "rs_1", "format": "anthropic-claude-v1",
          "text": "a"}],
        [{"type": "reasoning.text", "index": 0, "id": "rs_should_not_win", "text": "b",
          "signature": "SIG-1"}],
        [{"index": 0, "text": "c", "signature": "SIG-2"}],
    ]
    resp = drain_stream(
        [_reasoning_details_chunk(f) for f in fragments] + [text_chunk("done", finish="stop")]
    )
    assert resp.reasoning_details == [{
        "type": "reasoning.text", "index": 0, "id": "rs_1", "format": "anthropic-claude-v1",
        "text": "abc", "signature": "SIG-2",
    }]


def test_reasoning_details_fragment_without_an_index_is_always_its_own_item() -> None:
    fragments = [
        [{"type": "reasoning.text", "text": "no index one"}],
        [{"type": "reasoning.text", "text": "no index two"}],
    ]
    resp = drain_stream(
        [_reasoning_details_chunk(f) for f in fragments] + [text_chunk("done", finish="stop")]
    )
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "text": "no index one"},
        {"type": "reasoning.text", "text": "no index two"},
    ]


def test_drain_stream_reads_reasoning_details_from_a_non_streaming_message() -> None:
    """OpenRouter's non-streaming shape has no `delta`; the complete list sits on
    `choices[0].message` instead of arriving incrementally."""
    message = SimpleNamespace(
        reasoning_details=[{"type": "reasoning.text", "text": "plan", "id": "rs_1"}]
    )
    choice = SimpleNamespace(finish_reason="stop", message=message)
    resp = drain_stream([SimpleNamespace(usage=None, choices=[choice])])
    assert resp.reasoning_details == [{"type": "reasoning.text", "text": "plan", "id": "rs_1"}]


def test_non_streaming_reasoning_details_pass_through_without_merging() -> None:
    """The non-streaming shape is already whole (one element per block), so it is NOT
    run through the fragment-merge logic — even two entries sharing an index pass
    through exactly as OpenRouter sent them."""
    message = SimpleNamespace(reasoning_details=[
        {"type": "reasoning.text", "index": 0, "text": "whole block"},
        {"type": "reasoning.text", "index": 0, "text": "a second, distinct block"},
    ])
    choice = SimpleNamespace(finish_reason="stop", message=message)
    resp = drain_stream([SimpleNamespace(usage=None, choices=[choice])])
    assert resp.reasoning_details == [
        {"type": "reasoning.text", "index": 0, "text": "whole block"},
        {"type": "reasoning.text", "index": 0, "text": "a second, distinct block"},
    ]


def test_drain_stream_reasoning_details_default_to_empty() -> None:
    resp = drain_stream([text_chunk("hi", finish="stop")])
    assert resp.reasoning_details == []


def test_serialize_assistant_includes_reasoning_details_when_present() -> None:
    details = [{"type": "reasoning.text", "text": "hmm", "signature": "sig-1", "format": "x",
                "index": 0, "id": "rs_1"}]
    resp = DrainedResponse(content="ok", reasoning_details=details)
    msg = _serialize_assistant(resp)
    assert msg["reasoning_details"] == details


def test_serialize_assistant_omits_reasoning_details_when_absent() -> None:
    resp = DrainedResponse(content="ok")
    msg = _serialize_assistant(resp)
    assert "reasoning_details" not in msg


def test_loop_carries_reasoning_details_into_the_next_turns_tool_message(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("hi\n", encoding="utf-8")
    details = [{"type": "reasoning.text", "text": "plan the read", "signature": "sig-xyz",
                "format": "anthropic-claude-v1", "index": 0, "id": "rs_1"}]
    client = MockClient([
        [
            _reasoning_details_chunk(details),
            tool_call_chunk(index=0, id="tc1", name="read_file", args='{"path":"hello.txt"}'),
            usage_chunk(10, 5),
        ],
        [
            text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
            usage_chunk(20, 4),
        ],
    ])
    with open_recorder(tmp_path / "runs", "rd-1") as recorder:
        run_loop(
            client=client, model=_model("openrouter"), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=3, timeout_s=10),
        )
    turn_2_messages = client.completions_obj.calls[1]["messages"]
    assistant_msg = next(
        m for m in turn_2_messages if m.get("role") == "assistant" and m.get("tool_calls")
    )
    assert assistant_msg["reasoning_details"] == details


def test_loop_omits_reasoning_details_when_the_model_did_not_send_any(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("hi\n", encoding="utf-8")
    client = MockClient([
        [
            tool_call_chunk(index=0, id="tc1", name="read_file", args='{"path":"hello.txt"}'),
            usage_chunk(10, 5),
        ],
        [
            text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
            usage_chunk(20, 4),
        ],
    ])
    with open_recorder(tmp_path / "runs", "rd-2") as recorder:
        run_loop(
            client=client, model=_model("openrouter"), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=3, timeout_s=10),
        )
    turn_2_messages = client.completions_obj.calls[1]["messages"]
    assistant_msg = next(
        m for m in turn_2_messages if m.get("role") == "assistant" and m.get("tool_calls")
    )
    assert "reasoning_details" not in assistant_msg


def test_max_tokens_is_doubled_when_reasoning_is_enabled(tmp_path: Path) -> None:
    """OpenRouter gives thinking about half of `max_tokens` at effort medium; 8192
    would leave ~4k for output and tool arguments."""
    client = MockClient([[text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
                          usage_chunk(10, 5)]])
    with open_recorder(tmp_path / "runs", "mt-1") as recorder:
        run_loop(
            client=client, model=_model("openrouter"), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10),
        )
    assert client.completions_obj.calls[0]["max_tokens"] == 16384


def test_max_tokens_stays_at_the_configured_default_when_reasoning_is_disabled(
    tmp_path: Path,
) -> None:
    client = MockClient([[text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
                          usage_chunk(10, 5)]])
    with open_recorder(tmp_path / "runs", "mt-2") as recorder:
        run_loop(
            client=client, model=_model("openrouter", thinking=False),
            system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10),
        )
    assert client.completions_obj.calls[0]["max_tokens"] == 8192


def test_max_tokens_keeps_a_higher_caller_override_when_reasoning_is_enabled(
    tmp_path: Path,
) -> None:
    """Fix round 2: forcing 16384 unconditionally would silently LOWER a caller's own
    higher ceiling; `max(16384, cfg.max_tokens)` keeps it instead."""
    client = MockClient([[text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
                          usage_chunk(10, 5)]])
    with open_recorder(tmp_path / "runs", "mt-3") as recorder:
        run_loop(
            client=client, model=_model("openrouter"), system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10, max_tokens=32000),
        )
    assert client.completions_obj.calls[0]["max_tokens"] == 32000


def test_max_tokens_is_raised_when_ctx_is_a_million(tmp_path: Path) -> None:
    """Minor 5: `16384 <= ctx // 4` — a 1M-ctx reasoning model affords the bump."""
    model = ModelAlias(alias="big", provider="openrouter", id="vendor/big", thinking=True,
                       ctx=1_000_000, tags=("code", "family:x"))
    client = MockClient([[text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
                          usage_chunk(10, 5)]])
    with open_recorder(tmp_path / "runs", "mt-5") as recorder:
        run_loop(
            client=client, model=model, system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10),
        )
    assert client.completions_obj.calls[0]["max_tokens"] == 16384


def test_max_tokens_is_not_raised_when_ctx_is_too_small_to_afford_it(tmp_path: Path) -> None:
    """Minor 5: forcing max_tokens to 16384 refused every call on a reasoning alias
    with ctx <= ~18.6k (16384 alone leaves no room for the prompt) and, on a 32k-ctx
    model, silently reserved half its whole window for output before a single prompt
    token was counted. `32768 // 4 == 8192 < 16384`, so `cfg.max_tokens` (8192) stays."""
    model = ModelAlias(alias="small-reasoner", provider="openrouter", id="vendor/small",
                       thinking=True, ctx=32768, tags=("code", "family:x"))
    client = MockClient([[text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
                          usage_chunk(10, 5)]])
    with open_recorder(tmp_path / "runs", "mt-6") as recorder:
        run_loop(
            client=client, model=model, system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10),
        )
    assert client.completions_obj.calls[0]["max_tokens"] == 8192


def test_context_budget_error_notes_when_max_tokens_was_raised_for_reasoning(
    tmp_path: Path,
) -> None:
    """When the raised max_tokens (not the caller's own cfg.max_tokens) is what tips a
    call over the model's context window, the LoopHalt message must say so — otherwise
    the error reads as the prompt being too big, when it is really this fix's own bump
    eating the headroom."""
    from datetime import date

    from dkd.budget import Budget
    from dkd.telemetry.report import PriceRow

    # ctx=70_000: 70_000 // 4 == 17_500 >= 16384, so the bump fires (max_tokens=16384).
    # A large system prompt then pushes prompt_tokens + 16384 over 70_000.
    model = ModelAlias(alias="reasoner", provider="openrouter", id="vendor/reasoner",
                       thinking=True, ctx=70_000, tags=("code", "family:x"))
    budget = Budget(None, {"reasoner": PriceRow(1.0, 1.0, 1.0, date.today())})
    raw_client = MockClient([[text_chunk("unused", finish="stop"), usage_chunk(10, 5)]])
    client = budget.client(raw_client, model)
    with open_recorder(tmp_path / "runs", "mt-7") as recorder:
        with pytest.raises(LoopHalt) as exc:
            run_loop(
                client=client, model=model, system_prompt="x" * 300_000, user_prompt="usr",
                tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
                recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10),
            )
    assert exc.value.outcome == "model_error"
    assert "(max_tokens raised to 16384 for reasoning)" in str(exc.value)


def _registry_base() -> dict:
    return {
        "providers": {"openrouter": {"api_key_env": "OPENROUTER_API_KEY"}},
        "models": {
            "alpha": {
                "provider": "openrouter",
                "id": "vendor/alpha",
                "thinking": True,
                "ctx": 1024,
                "tags": ["code", "family:alpha"],
            },
        },
    }


def test_reasoning_effort_defaults_to_medium() -> None:
    reg = Registry.from_dict(_registry_base())
    assert reg.get("alpha").reasoning_effort == "medium"


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_reasoning_effort_accepts_the_three_valid_levels(effort: str) -> None:
    cfg = _registry_base()
    cfg["models"]["alpha"]["reasoning_effort"] = effort
    reg = Registry.from_dict(cfg)
    assert reg.get("alpha").reasoning_effort == effort


def test_bad_reasoning_effort_raises_registry_error_at_load() -> None:
    cfg = _registry_base()
    cfg["models"]["alpha"]["reasoning_effort"] = "extreme"
    with pytest.raises(RegistryError, match="reasoning_effort"):
        Registry.from_dict(cfg)


def test_loop_sends_the_models_own_reasoning_effort(tmp_path: Path) -> None:
    model = ModelAlias(
        alias="sonnet", provider="openrouter", id="anthropic/claude-sonnet-5", thinking=True,
        ctx=1_000_000, tags=("code", "family:anthropic"), reasoning_effort="high",
    )
    client = MockClient([[text_chunk("Done. <<DKD_COMPLETE>>", finish="stop"),
                          usage_chunk(10, 5)]])
    with open_recorder(tmp_path / "runs", "re-1") as recorder:
        run_loop(
            client=client, model=model, system_prompt="sys", user_prompt="usr",
            tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
            recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10),
        )
    assert client.completions_obj.calls[0]["extra_body"] == {"reasoning": {"effort": "high"}}


def test_usage_from_handles_dict_shaped_completion_tokens_details() -> None:
    """A pydantic model with `extra=\"allow\"` surfaces an unrecognised nested object as a
    plain dict, not as an attribute-accessible namespace."""
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=8, total_tokens=18,
                            completion_tokens_details={"reasoning_tokens": 3})
    resp = drain_stream([SimpleNamespace(usage=usage, choices=[])])
    assert resp.usage.thinking == 3
    assert resp.usage.completion == 5
