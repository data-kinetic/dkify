"""OpenAI client factory (default reviewer endpoint)."""

from __future__ import annotations

import os
from typing import Any

from openai import OpenAI

from dkd.errors import MissingCredentialError
from dkd.registry import ProviderConfig


def make_client(provider: ProviderConfig) -> OpenAI:
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise MissingCredentialError(
            f"missing env var {provider.api_key_env} for provider {provider.name!r}"
        )
    kwargs: dict[str, Any] = {"api_key": api_key}
    if provider.base_url:
        kwargs["base_url"] = provider.base_url
    return OpenAI(**kwargs)


def list_models(client: OpenAI) -> list[str]:
    resp: Any = client.models.list()
    return sorted({m.id for m in resp.data})
