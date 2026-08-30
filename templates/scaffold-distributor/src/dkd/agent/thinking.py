"""Provider-specific thinking/reasoning kwargs translation."""

from __future__ import annotations

from typing import Any

from dkd.registry import ModelAlias


def kwargs_for(model: ModelAlias, *, effort: str = "medium") -> dict[str, Any]:
    """Return the OpenAI-SDK keyword arguments that enable thinking on this model.

    NVIDIA OpenAI-compat:    extra_body={"chat_template_kwargs": {"thinking": True}}
    OpenAI gpt-5.x family:    reasoning={"effort": "<low|medium|high>"}

    Models with thinking=False return {} (sending the kwarg risks rejection).
    """
    if not model.thinking:
        return {}
    if model.provider == "nvidia":
        return {"extra_body": {"chat_template_kwargs": {"thinking": True}}}
    if model.provider == "openai":
        return {"reasoning": {"effort": effort}}
    if model.provider == "anthropic":
        # Reserved — Anthropic SDK has its own param shape; the dispatcher
        # currently does not call Anthropic directly for the implementer pool.
        return {"thinking": {"type": "enabled", "budget_tokens": 1600}}
    return {}
