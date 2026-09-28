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
from tests.dkd._mock_openai import MockClient, text_chunk, usage_chunk
from tests.dkd._roster import roster, roster_raw


def test_default_avoids_low_precision_hosts_but_keeps_first_party_ones() -> None:
    prefs = roster().registry.get("flash").provider_preferences
    assert prefs == DEFAULT_OPENROUTER_PREFERENCES
    assert not {"fp4", "mxfp4", "nvfp4", "int4", "int8", "fp6"} & set(prefs["quantizations"])
    # Anthropic, OpenAI and Google endpoints report quantization "unknown" on OpenRouter;
    # an allow-list without it leaves sonnet, opus, docs and judge with no host at all.
    assert "unknown" in prefs["quantizations"]
    # False, not True: OpenRouter's catalogue shows neither claude-sonnet-5 nor
    # gpt-6-sol lists `temperature`, and none of the five roster models list
    # `stream_options` — both of which dkd always sends. `require_parameters: True`
    # would make OpenRouter refuse every host, so live requests would fail.
    assert prefs["require_parameters"] is False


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
        ({"quantizations": []}, "omit the key"),
        ({"sort": "cheapest"}, "sort"),
        # Wrong-type sort/data_collection used to raise unhashable TypeError (a list or
        # mapping can't be checked with `in a_set`) instead of a clear ValueError.
        ({"sort": ["price"]}, "sort"),
        ({"data_collection": "maybe"}, "data_collection"),
        ({"data_collection": {"x": 1}}, "data_collection"),
        ({"allow_fallbacks": "no"}, "allow_fallbacks"),
        ({"order": "deepinfra"}, "order"),
        ({"max_price": "cheap"}, "max_price"),
        ({"max_price": {"bogus": 1}}, "max_price"),
        ({"max_price": {"prompt": -1}}, "max_price"),
        ({"max_price": {"prompt": True}}, "max_price"),
    ],
)
def test_bad_preferences_fail_at_load(prefs: dict, match: str) -> None:
    raw = roster_raw()
    raw["models"]["flash"]["provider_preferences"] = prefs
    with pytest.raises(RegistryError, match=match):
        roster(raw)


def test_valid_max_price_is_accepted() -> None:
    raw = roster_raw()
    raw["models"]["flash"]["provider_preferences"] = {"max_price": {"prompt": 1.5, "completion": 3}}
    reg = roster(raw).registry
    assert reg.get("flash").provider_preferences["max_price"] == {"prompt": 1.5, "completion": 3}


def test_preferences_on_a_non_openrouter_provider_are_rejected() -> None:
    raw = roster_raw()
    raw["providers"]["nvidia"] = {"api_key_env": "NVIDIA_API_KEY",
                                  "provider_preferences": {"sort": "price"}}
    with pytest.raises(RegistryError, match="OpenRouter"):
        roster(raw)


def test_mutating_one_aliass_quantizations_does_not_affect_another_or_the_default() -> None:
    """registry.py builds every alias's `provider_preferences` from the same module
    default when nothing overrides it; a shallow copy at any layer leaves them sharing
    the SAME `quantizations` list object, so mutating one alias's list would silently
    mutate every other alias's (and the module default's) too."""
    reg = roster().registry
    before_default = list(DEFAULT_OPENROUTER_PREFERENCES["quantizations"])
    before_sonnet = list(reg.get("sonnet").provider_preferences["quantizations"])

    reg.get("flash").provider_preferences["quantizations"].append("MUTATED")

    assert DEFAULT_OPENROUTER_PREFERENCES["quantizations"] == before_default
    assert reg.get("sonnet").provider_preferences["quantizations"] == before_sonnet
    assert "MUTATED" not in reg.get("docs").provider_preferences["quantizations"]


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
    # The judge's structured-output call alone overrides require_parameters; every other
    # preference is the model's own.
    assert client.completions_obj.calls[0]["extra_body"]["provider"] == {
        **DEFAULT_OPENROUTER_PREFERENCES, "require_parameters": True,
    }


def test_a_provider_block_pointing_at_openrouter_under_another_name_gets_the_default() -> None:
    raw = roster_raw()
    raw["providers"]["or"] = raw["providers"].pop("openrouter")
    for body in raw["models"].values():
        body["provider"] = "or"
    assert roster(raw).registry.get("flash").provider_preferences == DEFAULT_OPENROUTER_PREFERENCES
