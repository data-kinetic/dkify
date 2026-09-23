"""Item 9 — thinking is enabled on OpenRouter and its tokens are recorded. [NOLOG]"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from dkd.agent.loop import LoopConfig, run_loop
from dkd.agent.streaming import drain_stream
from dkd.agent.thinking import kwargs_for
from dkd.agent.tools import ToolContext
from dkd.config import Sandbox
from dkd.providers.preferences import DEFAULT_OPENROUTER_PREFERENCES, with_provider_preferences
from dkd.registry import ModelAlias
from dkd.telemetry.recorder import open_recorder
from dkd.verify.reviewer import review
from tests._mock_openai import MockClient, text_chunk
from tests._roster import roster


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


def test_reviewer_does_not_enable_reasoning_so_temperature_is_still_sent() -> None:
    """The reviewer never calls `kwargs_for`, so reasoning is not enabled for it today;
    the temperature/reasoning conflict this task fixes in `run_loop` does not apply to
    `review()`. This test pins that (documented) scope boundary."""
    client = MockClient([])
    client.queue_non_stream('<json>{"score":4,"approved":true,"blockers":[],"nits":[]}</json>')
    review(client, reviewer_model=roster().registry.get("judge"), prompt="diff")
    sent = client.completions_obj.calls[0]
    assert sent["temperature"] == 0.0
    assert "reasoning" not in sent.get("extra_body", {})
