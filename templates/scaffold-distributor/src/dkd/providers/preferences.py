"""OpenRouter provider routing preferences — the request's `provider` object.

One OpenRouter model id is served by many hosts, some at fp4. The default price-weighted
balancing prefers the cheapest one. These preferences restrict which hosts a request may
land on. Pure data and validation: no `openai` import, so the registry can use it at
config load. [NOLOG]
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

#: Sent when `providers.openrouter.provider_preferences` is absent. `unknown` stays in
#: the allow-list on purpose: OpenRouter reports every Anthropic, OpenAI and Google
#: endpoint as quantization "unknown", so a list without it leaves those models with no
#: host at all.
#:
#: `require_parameters` defaults to False, not True. OpenRouter's public catalogue
#: (`GET https://openrouter.ai/api/v1/models`, checked 2026-09-23) shows:
#:   - `anthropic/claude-sonnet-5` and `openai/gpt-6-sol` do NOT list `temperature` in
#:     `supported_parameters`, and dkd sends `temperature` on every implementer call
#:     (`dkd/agent/loop.py`);
#:   - NONE of the five shipped roster models (flash/sonnet/opus/docs/judge) list
#:     `stream_options`, which the loop also always sends.
#: With `require_parameters: True`, OpenRouter refuses to route to any host that
#: doesn't support every parameter in the request, so live requests to the default
#: roster would fail outright. True is the safer-sounding choice but the wrong one
#: given what dkd actually sends; a project that knows its own parameter set can opt
#: back in per-provider or per-model.
DEFAULT_OPENROUTER_PREFERENCES: dict[str, Any] = {
    "quantizations": ["fp8", "fp16", "bf16", "fp32", "unknown"],
    "require_parameters": False,
    "allow_fallbacks": True,
}

QUANTIZATIONS = frozenset(
    {
        "int4", "int8", "fp4", "mxfp4", "nvfp4", "fp6",
        "fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown",
    }
)
SORTS = frozenset({"price", "throughput", "latency"})
_BOOL_KEYS = frozenset({"allow_fallbacks", "require_parameters", "zdr"})
_LIST_KEYS = frozenset({"order", "only", "ignore", "quantizations"})
_OTHER_KEYS = frozenset({"sort", "data_collection", "max_price"})
KNOWN_KEYS = _BOOL_KEYS | _LIST_KEYS | _OTHER_KEYS
#: `max_price` is a per-unit ceiling, in USD, keyed by request part.
MAX_PRICE_KEYS = frozenset({"prompt", "completion", "request", "image"})


def validate_preferences(where: str, raw: object) -> dict[str, Any]:
    """Return `raw` as a plain dict, or raise ValueError naming the bad key.

    Strict on purpose: a misspelt key (`quantisations`) is otherwise silently ignored by
    OpenRouter, and the fp4 hosts it was meant to exclude keep serving the request.
    """
    if not isinstance(raw, Mapping):
        raise ValueError(f"{where}: provider_preferences must be a mapping")
    prefs = dict(raw)
    for key, value in prefs.items():
        if key not in KNOWN_KEYS:
            raise ValueError(
                f"{where}: unknown key {key!r} in provider_preferences; "
                f"known keys: {', '.join(sorted(KNOWN_KEYS))}"
            )
        if key in _BOOL_KEYS and not isinstance(value, bool):
            raise ValueError(f"{where}: provider_preferences.{key} must be true or false")
        if key in _LIST_KEYS and not (
            isinstance(value, list) and all(isinstance(v, str) for v in value)
        ):
            raise ValueError(f"{where}: provider_preferences.{key} must be a list of strings")
    if "quantizations" in prefs and not prefs["quantizations"]:
        raise ValueError(
            f"{where}: provider_preferences.quantizations must not be empty; "
            "omit the key for no filter"
        )
    bad = sorted(set(prefs.get("quantizations", ())) - QUANTIZATIONS)
    if bad:
        raise ValueError(
            f"{where}: provider_preferences.quantizations has {bad}; "
            f"allowed: {', '.join(sorted(QUANTIZATIONS))}"
        )
    # Wrong-type `sort`/`data_collection` values (a list, a mapping) are unhashable, so
    # `not in SORTS` — a set membership test — raised TypeError instead of the intended
    # ValueError. Checking the type first turns that crash into the same clear message.
    if "sort" in prefs and (not isinstance(prefs["sort"], str) or prefs["sort"] not in SORTS):
        raise ValueError(
            f"{where}: provider_preferences.sort must be one of {', '.join(sorted(SORTS))}"
        )
    if "data_collection" in prefs and (
        not isinstance(prefs["data_collection"], str)
        or prefs["data_collection"] not in {"allow", "deny"}
    ):
        raise ValueError(f"{where}: provider_preferences.data_collection must be allow or deny")
    if "max_price" in prefs:
        max_price = prefs["max_price"]
        if not isinstance(max_price, Mapping):
            raise ValueError(f"{where}: provider_preferences.max_price must be a mapping")
        bad_keys = sorted(set(max_price) - MAX_PRICE_KEYS)
        if bad_keys:
            raise ValueError(
                f"{where}: provider_preferences.max_price has unknown keys {bad_keys}; "
                f"allowed: {', '.join(sorted(MAX_PRICE_KEYS))}"
            )
        for k, v in max_price.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(
                    f"{where}: provider_preferences.max_price[{k!r}] must be a "
                    "non-negative number"
                )
    return prefs


def with_provider_preferences(
    kwargs: dict[str, Any], model: Any, *, overrides: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """`kwargs` for chat.completions.create with the model's preferences merged into
    `extra_body["provider"]`, keeping any other `extra_body` keys (thinking/reasoning).

    `overrides` apply to THIS request only, on top of the model's preferences — e.g. the
    reviewer's structured-output call sets `require_parameters: True` so OpenRouter
    routes only to hosts that honour `response_format`. The model's (and the global
    default's) preferences are never mutated.
    """
    prefs = getattr(model, "provider_preferences", None)
    if not prefs and not overrides:
        return kwargs
    merged = dict(kwargs)
    # deepcopy, not dict(): a shallow copy still shares list-valued entries (e.g.
    # `quantizations`) with `model.provider_preferences`. The request body must not be
    # able to alias — and, through it, mutate — the registry's own preferences dict.
    provider = copy.deepcopy(dict(prefs or {}))
    provider.update(copy.deepcopy(dict(overrides or {})))
    merged["extra_body"] = {
        **dict(kwargs.get("extra_body") or {}),
        "provider": provider,
    }
    return merged
