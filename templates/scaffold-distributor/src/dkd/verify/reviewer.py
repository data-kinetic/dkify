"""LLM-as-judge reviewer. Returns a strict ReviewerVerdict. [NOLOG]

Structured Outputs (`response_format=json_schema`) on OpenAI and OpenRouter; a
`<json>...</json>` block elsewhere. On OpenRouter the structured call also sends
`require_parameters: true` for that request only, so it is never routed to a host that
would silently drop `response_format`. If OpenRouter answers that no endpoint supports
the request, the call falls back ONCE to the `<json>` path.

A reply that won't parse, misses a required key or breaks the schema is a *contract*
error, not an outage: it is retried once (on the structured path when available) and,
if it fails again, raised as `ReviewerContractError` with every raw reply kept on the
`ReviewTrace` so the adapter can save it. It used to surface as `KeyError: 'score'`,
recorded as `model_error` with nothing else to go on.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from dkd.errors import describe_error
from dkd.providers.preferences import with_provider_preferences
from dkd.registry import ModelAlias
from dkd.telemetry.recorder import redact_text as redact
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

#: The cause recorded when the reviewer answered but its answer broke the verdict
#: contract. Distinct from provider unavailability (`model_error`, `auth_error`, …).
REVIEWER_CONTRACT_ERROR = "reviewer_contract_error"

#: Contract attempts per review: the first call plus one retry.
MAX_CONTRACT_ATTEMPTS = 2

_REQUIRED = ("score", "approved", "blockers", "nits")


class _ChatClient(Protocol):
    @property
    def chat(self) -> Any: ...


class ReviewerError(RuntimeError):
    pass


class ReviewerContractError(ReviewerError):
    """The reviewer replied, but not with a usable verdict."""

    cause = REVIEWER_CONTRACT_ERROR

    def __init__(self, message: str, *, trace: ReviewTrace | None = None) -> None:
        # Messages can quote model output; they land in run.error, result.json and the
        # trace, so they are redacted once, here.
        super().__init__(redact(message))
        self.trace = trace


@dataclass
class ReviewTrace:
    """What one `review()` call did: modes tried, contract errors, fallback, raw replies."""

    attempts: list[dict[str, Any]] = field(default_factory=list)
    #: Why the structured path was abandoned (the provider's "no endpoints" text), or None.
    fallback: str | None = None
    raw_responses: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        contract_attempts = [a for a in self.attempts if a.get("kind") == "contract"]
        return {
            "attempts": [dict(a) for a in self.attempts],
            "fallback": self.fallback,
            "retried": len(contract_attempts) > 1,
            "mode": self.attempts[-1]["mode"] if self.attempts else None,
        }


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


def _parse(text: str) -> Any:
    """The reply as JSON: the whole text first, then an embedded block. Never raises
    anything but ReviewerContractError."""
    if not text.strip():
        raise ReviewerContractError("reviewer returned an empty response")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return _parse_json_fallback(text)
    except (ReviewerError, json.JSONDecodeError) as exc:
        raise ReviewerContractError(f"reviewer output is not valid JSON: {exc}") from exc


def validate_verdict(data: Any, model_alias: str, raw_id: str | None) -> ReviewerVerdict:
    """A ReviewerVerdict, or ReviewerContractError naming what is wrong. Never KeyError."""
    if not isinstance(data, dict):
        raise ReviewerContractError("reviewer verdict is not a JSON object")
    missing = [key for key in _REQUIRED if key not in data]
    if missing:
        raise ReviewerContractError(
            "reviewer verdict missing required key(s): " + ", ".join(missing)
        )
    score = data["score"]
    if isinstance(score, float) and score.is_integer():
        score = int(score)
    if type(score) is not int or not 1 <= score <= 5:
        raise ReviewerContractError(f"reviewer score must be an integer 1..5, got {score!r}")
    if type(data["approved"]) is not bool:
        raise ReviewerContractError("reviewer approved must be a boolean")
    for key in ("blockers", "nits"):
        value = data[key]
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise ReviewerContractError(f"reviewer {key} must be a list of strings")
    # `approved` requires score >= 3 and no blockers: the established reviewer contract
    # (the engine's validate_verdict and both review prompts). A contradictory verdict is
    # a contract error — retried once — never a ValueError from ReviewerVerdict.
    if data["approved"] and (data["blockers"] or score <= 2):
        raise ReviewerContractError("reviewer approval contradicts its score or blockers")
    return ReviewerVerdict(
        model=model_alias,
        score=score,
        approved=data["approved"],
        blockers=list(data["blockers"]),
        nits=list(data["nits"]),
        raw_response_id=raw_id,
    )


def _is_openrouter(model: ModelAlias) -> bool:
    # A provider block may point at OpenRouter under another name; routing preferences
    # are OpenRouter-only (the registry refuses them elsewhere), so either marks it.
    return model.provider == "openrouter" or bool(getattr(model, "provider_preferences", None))


def _no_endpoints(exc: BaseException) -> bool:
    """OpenRouter's refusal when no host supports every parameter of the request."""
    status = getattr(exc, "status_code", None)
    text = f"{getattr(exc, 'message', '') or ''} {exc}".lower()
    return status in (400, 404) and "no endpoints found" in text


def _call(client: _ChatClient, model: ModelAlias, prompt: str, structured: bool) -> Any:
    system = {"role": "system", "content": "You are a strict code reviewer. Return JSON only."}
    if structured:
        kwargs: dict[str, Any] = {
            "model": model.id,
            "messages": [system, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": REVIEWER_JSON_SCHEMA},
        }
        if _is_openrouter(model):
            # No `temperature`: gpt-6-sol does not list it, and with require_parameters
            # OpenRouter would then find no host at all.
            kwargs = with_provider_preferences(
                kwargs, model, overrides={"require_parameters": True}
            )
        else:
            kwargs["temperature"] = 0.0
        return client.chat.completions.create(**kwargs)
    boxed = prompt + "\n\nReturn ONLY a `<json>...</json>` block with the verdict."
    return client.chat.completions.create(
        model=model.id,
        messages=[system, {"role": "user", "content": boxed}],
        temperature=0.0,
        **with_provider_preferences({}, model),
    )


def review(
    client: _ChatClient,
    *,
    reviewer_model: ModelAlias,
    prompt: str,
    trace: ReviewTrace | None = None,
) -> ReviewerVerdict:
    """Invoke the reviewer model and return a ReviewerVerdict.

    Raises ReviewerContractError after two unusable replies; provider errors propagate
    unchanged (except OpenRouter's one-time "no endpoints" fallback). `trace`, when
    given, is filled in either way.
    """
    trace = trace if trace is not None else ReviewTrace()
    structured = reviewer_model.provider == "openai" or _is_openrouter(reviewer_model)
    contract_attempts = 0
    while True:
        mode = "structured" if structured else "json_block"
        try:
            resp = _call(client, reviewer_model, prompt, structured)
        except Exception as exc:
            if (structured and _is_openrouter(reviewer_model) and trace.fallback is None
                    and _no_endpoints(exc)):
                trace.fallback = describe_error(exc)
                trace.attempts.append({"mode": mode, "kind": "provider",
                                       "error": trace.fallback})
                structured = False
                continue
            raise
        raw_id = getattr(resp, "id", None)
        try:
            text = resp.choices[0].message.content or ""
        except (AttributeError, IndexError, TypeError):
            text = ""
        trace.raw_responses.append(text)
        contract_attempts += 1
        try:
            verdict = validate_verdict(_parse(text), reviewer_model.alias, raw_id)
        except ReviewerContractError as exc:
            trace.attempts.append({"mode": mode, "kind": "contract", "error": str(exc)})
            if contract_attempts >= MAX_CONTRACT_ATTEMPTS:
                raise ReviewerContractError(str(exc), trace=trace) from exc
            continue
        trace.attempts.append({"mode": mode, "kind": "contract", "error": None})
        return verdict
