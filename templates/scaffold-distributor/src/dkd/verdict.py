"""Pure reviewer field validation with explicit consumer strictness. [NOLOG]"""
from __future__ import annotations

from .redaction import redact_text

_REQUIRED = ("score", "approved", "blockers", "nits")


def validate_fields(data: object, *, strict: bool = True) -> dict:
    """Return validated fields, raising ValueError; caller supplies its result type."""
    if strict:
        if not isinstance(data, dict) or set(data) != set(_REQUIRED):
            raise ValueError("reviewer returned no complete verdict")
    else:
        if not isinstance(data, dict):
            raise ValueError("reviewer verdict is not a JSON object")
        missing = [key for key in _REQUIRED if key not in data]
        if missing:
            raise ValueError("reviewer verdict missing required key(s): " + ", ".join(missing))
    score = data["score"]
    if not strict and isinstance(score, float) and score.is_integer():
        score = int(score)
    if type(score) is not int or not 1 <= score <= 5:
        if strict:
            raise ValueError("reviewer score must be an integer from 1 to 5")
        # This exception may become a retained cause or formatted traceback. Scrub
        # at its source, before any consumer translates it to a contract error.
        raise ValueError(redact_text(f"reviewer score must be an integer 1..5, got {score!r}"))
    if type(data["approved"]) is not bool:
        raise ValueError("reviewer approved must be a boolean")
    for key in ("blockers", "nits"):
        value = data[key]
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise ValueError(f"reviewer {key} must be a list of strings")
    if data["approved"] and (score < 3 or data["blockers"]):
        raise ValueError("reviewer approval contradicts its score or blockers")
    return {**data, "score": score}
