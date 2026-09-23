"""LLM-as-judge reviewer. Returns a strict ReviewerVerdict."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from dkd.providers.preferences import with_provider_preferences
from dkd.registry import ModelAlias
from dkd.telemetry.schema import ReviewerVerdict

REVIEWER_JSON_SCHEMA: dict[str, Any] = {
    "name": "reviewer_verdict",
    "schema": {
        "type": "object",
        "required": ["score", "approved", "blockers", "nits"],
        "additionalProperties": False,
        "properties": {
            "score": {"type": "integer", "minimum": 1, "maximum": 5},
            "approved": {"type": "boolean"},
            "blockers": {"type": "array", "items": {"type": "string"}},
            "nits": {"type": "array", "items": {"type": "string"}},
        },
    },
    "strict": True,
}


class _ChatClient(Protocol):
    @property
    def chat(self) -> Any: ...


class ReviewerError(RuntimeError):
    pass


def _parse_json_fallback(text: str) -> dict[str, Any]:
    """Locate a JSON object in `text` and parse it. Used for non-Structured-Outputs paths."""
    # Try a fenced ```json block.
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))  # type: ignore[no-any-return]
    # Try a <json>...</json> block.
    m = re.search(r"<json>\s*(\{.*?\})\s*</json>", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))  # type: ignore[no-any-return]
    # Try the first top-level {...}.
    m = re.search(r"(\{.*\})", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))  # type: ignore[no-any-return]
    raise ReviewerError(f"reviewer output contains no JSON object: {text[:200]!r}")


def review(
    client: _ChatClient,
    *,
    reviewer_model: ModelAlias,
    prompt: str,
) -> ReviewerVerdict:
    """Invoke the reviewer model and return a ReviewerVerdict.

    For OpenAI providers, uses Structured Outputs (response_format=json_schema).
    For other providers, prompts for `<json>...</json>` block and parses defensively.
    """
    messages = [
        {"role": "system", "content": "You are a strict code reviewer. Return JSON only."},
        {"role": "user", "content": prompt},
    ]
    raw_id: str | None = None
    if reviewer_model.provider == "openai":
        resp = client.chat.completions.create(
            model=reviewer_model.id,
            messages=messages,
            temperature=0.0,
            response_format={"type": "json_schema", "json_schema": REVIEWER_JSON_SCHEMA},
        )
        raw_id = getattr(resp, "id", None)
        text = resp.choices[0].message.content or "{}"
        data = json.loads(text)
    else:
        # NVIDIA / others — request the json fence and parse defensively.
        boxed_messages = [
            messages[0],
            {
                "role": "user",
                "content": prompt
                + "\n\nReturn ONLY a `<json>...</json>` block with the verdict.",
            },
        ]
        resp = client.chat.completions.create(
            model=reviewer_model.id,
            messages=boxed_messages,
            temperature=0.0,
            **with_provider_preferences({}, reviewer_model),
        )
        raw_id = getattr(resp, "id", None)
        text = resp.choices[0].message.content or ""
        data = _parse_json_fallback(text)

    return ReviewerVerdict(
        model=reviewer_model.alias,
        score=int(data["score"]),
        approved=bool(data["approved"]),
        blockers=list(data.get("blockers") or []),
        nits=list(data.get("nits") or []),
        raw_response_id=raw_id,
    )
