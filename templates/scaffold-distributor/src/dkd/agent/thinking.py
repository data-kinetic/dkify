"""Provider-specific thinking/reasoning kwargs translation."""

from __future__ import annotations

from typing import Any

from dkd.registry import ModelAlias


def kwargs_for(model: ModelAlias, *, effort: str = "medium") -> dict[str, Any]:
    """Return the OpenAI-SDK keyword arguments that enable thinking on this model.

    NVIDIA OpenAI-compat:    extra_body={"chat_template_kwargs": {"thinking": True}}
    OpenRouter:               extra_body={"reasoning": {"effort": "<low|medium|high>"}}
                              OpenRouter maps effort to each upstream's own knob
                              (Anthropic/Gemini thinking budgets, OpenAI effort).
    OpenAI chat.completions:  reasoning_effort="<low|medium|high>"
                              (`reasoning=` is the Responses API; chat.completions
                              rejects it as an unexpected keyword.)

    Models with thinking=False return {} (sending the kwarg risks rejection).
    """
    if not model.thinking:
        return {}
    if model.provider == "nvidia":
        return {"extra_body": {"chat_template_kwargs": {"thinking": True}}}
    if model.provider == "openrouter":
        return {"extra_body": {"reasoning": {"effort": effort}}}
    if model.provider == "openai":
        return {"reasoning_effort": effort}
    if model.provider == "anthropic":
        # Reserved — Anthropic SDK has its own param shape; the dispatcher
        # currently does not call Anthropic directly for the implementer pool.
        return {"thinking": {"type": "enabled", "budget_tokens": 1600}}
    return {}
