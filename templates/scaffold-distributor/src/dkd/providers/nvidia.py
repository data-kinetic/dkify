"""NVIDIA OpenAI-compatible client factory (integrate.api.nvidia.com)."""

from __future__ import annotations

import os
from typing import Any

from openai import OpenAI

from dkd.errors import MissingCredentialError
from dkd.registry import ProviderConfig

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"


def make_client(provider: ProviderConfig) -> OpenAI:
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise MissingCredentialError(
            f"missing env var {provider.api_key_env} for provider {provider.name!r}"
        )
    return OpenAI(api_key=api_key, base_url=provider.base_url or DEFAULT_BASE_URL)


def list_models(client: OpenAI) -> list[str]:
    """Return all model ids advertised by the provider's /v1/models endpoint."""
    resp: Any = client.models.list()
    return sorted({m.id for m in resp.data})
