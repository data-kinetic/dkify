"""OpenRouter provider routing preferences — the request's `provider` object.

One OpenRouter model id is served by many hosts, some at fp4. The default price-weighted
balancing prefers the cheapest one. These preferences restrict which hosts a request may
land on. Pure data and validation: no `openai` import, so the registry can use it at
config load. [NOLOG]
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: Sent when `providers.openrouter.provider_preferences` is absent. `unknown` stays in
#: the allow-list on purpose: OpenRouter reports every Anthropic, OpenAI and Google
#: endpoint as quantization "unknown", so a list without it leaves those models with no
#: host at all. `require_parameters` keeps requests off hosts that drop `tools`.
DEFAULT_OPENROUTER_PREFERENCES: dict[str, Any] = {
    "quantizations": ["fp8", "fp16", "bf16", "fp32", "unknown"],
    "require_parameters": True,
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
    bad = sorted(set(prefs.get("quantizations", ())) - QUANTIZATIONS)
    if bad:
        raise ValueError(
            f"{where}: provider_preferences.quantizations has {bad}; "
            f"allowed: {', '.join(sorted(QUANTIZATIONS))}"
        )
    if "sort" in prefs and prefs["sort"] not in SORTS:
        raise ValueError(
            f"{where}: provider_preferences.sort must be one of {', '.join(sorted(SORTS))}"
        )
    if "data_collection" in prefs and prefs["data_collection"] not in {"allow", "deny"}:
        raise ValueError(f"{where}: provider_preferences.data_collection must be allow or deny")
    return prefs


def with_provider_preferences(kwargs: dict[str, Any], model: Any) -> dict[str, Any]:
    """`kwargs` for chat.completions.create with the model's preferences merged into
    `extra_body["provider"]`, keeping any other `extra_body` keys (thinking/reasoning)."""
    prefs = getattr(model, "provider_preferences", None)
    if not prefs:
        return kwargs
    merged = dict(kwargs)
    merged["extra_body"] = {**dict(kwargs.get("extra_body") or {}), "provider": dict(prefs)}
    return merged
