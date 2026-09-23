"""OpenRouter OpenAI-compatible client factory (openrouter.ai).

OpenRouter aggregates frontier models (Claude, GPT, Gemini, Grok, etc.) behind
a single OpenAI-compatible endpoint. We pass the recommended `HTTP-Referer` and
`X-Title` headers when configured so the project shows up on OpenRouter
attribution leaderboards.
"""

from __future__ import annotations

import os
from typing import Any

from openai import OpenAI

from dkd.errors import MissingCredentialError
from dkd.registry import ProviderConfig

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


def make_client(provider: ProviderConfig) -> OpenAI:
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise MissingCredentialError(
            f"missing env var {provider.api_key_env} for provider {provider.name!r}"
        )
    kwargs: dict[str, Any] = {
        "api_key": api_key,
        "base_url": provider.base_url or DEFAULT_BASE_URL,
    }
    if provider.default_headers:
        kwargs["default_headers"] = dict(provider.default_headers)
    return OpenAI(**kwargs)


def list_models(client: OpenAI) -> list[str]:
    resp: Any = client.models.list()
    return sorted({m.id for m in resp.data})
