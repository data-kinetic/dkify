"""One-line, redacted descriptions of provider failures. [NOLOG]

`pipeline_adapter` used to record only `type(exc).__name__`, so a 429, a 401 and a
malformed-request 400 all reached the ledger as "RateLimitError"/"APIStatusError" with
no status and no provider message. This keeps both, and runs the text through the same
redaction the telemetry recorder uses, because provider messages can echo a key back.
"""

from __future__ import annotations

from dkd.telemetry.recorder import redact

#: The ledger and telemetry carry this much of the message; provider bodies can be long.
MAX_ERROR_CHARS = 500


def describe_error(exc: BaseException) -> str:
    """`<Class> (HTTP <status>): <message>` — status only when the exception has one."""
    status = getattr(exc, "status_code", None)
    head = type(exc).__name__
    if isinstance(status, int):
        head += f" (HTTP {status})"
    message = getattr(exc, "message", None) or str(exc)
    text = f"{head}: {message}" if message else head
    return redact(" ".join(text.split()))[:MAX_ERROR_CHARS]
