"""OpenRouter `provider` routing preferences: configurable, safe by default, sent on
every implementer and reviewer call (DK-OS A5). [TESTE]"""

from __future__ import annotations

from pathlib import Path

import pytest

from dkd.agent.loop import LoopConfig, run_loop
from dkd.agent.tools import ToolContext
from dkd.config import Sandbox
from dkd.providers.preferences import DEFAULT_OPENROUTER_PREFERENCES, with_provider_preferences
from dkd.registry import ModelAlias, RegistryError
from dkd.telemetry.recorder import open_recorder
from dkd.verify.reviewer import review
from tests._mock_openai import MockClient, text_chunk, usage_chunk
from tests._roster import roster, roster_raw


def test_default_avoids_low_precision_hosts_but_keeps_first_party_ones() -> None:
    prefs = roster().registry.get("flash").provider_preferences
    assert prefs == DEFAULT_OPENROUTER_PREFERENCES
    assert not {"fp4", "mxfp4", "nvfp4", "int4", "int8", "fp6"} & set(prefs["quantizations"])
    # Anthropic, OpenAI and Google endpoints report quantization "unknown" on OpenRouter;
    # an allow-list without it leaves sonnet, opus, docs and judge with no host at all.
    assert "unknown" in prefs["quantizations"]
    assert prefs["require_parameters"] is True


def test_provider_block_replaces_the_default_and_a_model_block_merges_over_it() -> None:
    raw = roster_raw()
    raw["providers"]["openrouter"]["provider_preferences"] = {
        "quantizations": ["fp8", "bf16"], "allow_fallbacks": True,
    }
    raw["models"]["flash"]["provider_preferences"] = {
        "order": ["deepinfra", "baseten"], "allow_fallbacks": False,
    }
    reg = roster(raw).registry
    assert reg.get("sonnet").provider_preferences == {
        "quantizations": ["fp8", "bf16"], "allow_fallbacks": True,
    }
    assert reg.get("flash").provider_preferences == {
        "quantizations": ["fp8", "bf16"], "allow_fallbacks": False,
        "order": ["deepinfra", "baseten"],
    }


def test_an_empty_provider_block_turns_preferences_off() -> None:
    raw = roster_raw()
    raw["providers"]["openrouter"]["provider_preferences"] = {}
    assert roster(raw).registry.get("flash").provider_preferences == {}


@pytest.mark.parametrize(
    ("prefs", "match"),
    [
        ({"quantisations": ["fp8"]}, "unknown key"),
        ({"quantizations": ["fp3"]}, "quantizations"),
        ({"quantizations": "fp8"}, "quantizations"),
        ({"sort": "cheapest"}, "sort"),
        ({"allow_fallbacks": "no"}, "allow_fallbacks"),
        ({"order": "deepinfra"}, "order"),
    ],
)
def test_bad_preferences_fail_at_load(prefs: dict, match: str) -> None:
    raw = roster_raw()
    raw["models"]["flash"]["provider_preferences"] = prefs
    with pytest.raises(RegistryError, match=match):
        roster(raw)


def test_preferences_on_a_non_openrouter_provider_are_rejected() -> None:
    raw = roster_raw()
    raw["providers"]["nvidia"] = {"api_key_env": "NVIDIA_API_KEY",
                                  "provider_preferences": {"sort": "price"}}
    with pytest.raises(RegistryError, match="OpenRouter"):
        roster(raw)


def test_merge_keeps_other_extra_body_keys() -> None:
    model = roster().registry.get("flash")
    kwargs = with_provider_preferences({"extra_body": {"reasoning": {"effort": "medium"}}}, model)
    assert kwargs["extra_body"]["reasoning"] == {"effort": "medium"}
    assert kwargs["extra_body"]["provider"] == DEFAULT_OPENROUTER_PREFERENCES


def test_a_model_without_preferences_gets_its_kwargs_unchanged() -> None:
    model = ModelAlias(alias="n", provider="nvidia", id="x", thinking=False, ctx=8192,
                       tags=("family:x",))
    assert with_provider_preferences({"temperature": 0}, model) == {"temperature": 0}


def test_the_implementer_loop_sends_them(tmp_path: Path) -> None:
    client = MockClient([[text_chunk("<<DKD_COMPLETE>>", finish="stop"), usage_chunk(1, 1)]])
    with open_recorder(tmp_path / "runs", "r1") as recorder:
        run_loop(client=client, model=roster().registry.get("flash"), system_prompt="s",
                 user_prompt="u",
                 tool_ctx=ToolContext(repo_root=tmp_path, sandbox=Sandbox(denylist_patterns=())),
                 recorder=recorder, config=LoopConfig(max_turns=2, timeout_s=10))
    assert client.completions_obj.calls[0]["extra_body"]["provider"] == DEFAULT_OPENROUTER_PREFERENCES


def test_the_reviewer_sends_them() -> None:
    client = MockClient([])
    client.queue_non_stream('<json>{"score":4,"approved":true,"blockers":[],"nits":[]}</json>')
    review(client, reviewer_model=roster().registry.get("judge"), prompt="diff")
    assert client.completions_obj.calls[0]["extra_body"]["provider"] == DEFAULT_OPENROUTER_PREFERENCES


def test_a_provider_block_pointing_at_openrouter_under_another_name_gets_the_default() -> None:
    raw = roster_raw()
    raw["providers"]["or"] = raw["providers"].pop("openrouter")
    for body in raw["models"].values():
        body["provider"] = "or"
    assert roster(raw).registry.get("flash").provider_preferences == DEFAULT_OPENROUTER_PREFERENCES
