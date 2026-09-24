"""One-line, redacted descriptions of provider failures. [NOLOG]

`pipeline_adapter` used to record only `type(exc).__name__`, so a 429, a 401 and a
malformed-request 400 all reached the ledger as "RateLimitError"/"APIStatusError" with
no status and no provider message. This keeps both, and runs the text through the same
redaction the telemetry recorder uses, because provider messages can echo a key back.
"""

from __future__ import annotations

from dkd.telemetry.recorder import redact_text as redact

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


class MissingCredentialError(RuntimeError):
    """Raised by a provider factory (`dkd.providers.*.make_client`) when its API key env
    var is unset. A plain `RuntimeError` (or one of its other subclasses, such as
    `NotImplementedError`) does NOT mean a missing credential — `classify_outcome` below
    keys off this type specifically, not off `RuntimeError` in general, so a bug that
    happens to raise `RuntimeError` still escalates like any other `model_error` instead
    of being silently swallowed as `config_error`."""


#: Minor 8 (DK-OS PR 3, silent failures). A missing/misconfigured API key and a 401/402/403
#: used to become `model_error` like any other provider failure, and `model_error` escalates
#: up the chain — trying a PRICIER model when the actual problem is a bad or absent
#: credential, which a different model will hit identically. `config_error`/`auth_error` are
#: deliberately NOT in `escalation._RETRYABLE_OUTCOMES` or `executor._ESCALATING_CAUSES`, so
#: a task classified this way fails once and stops, instead of burning the whole chain on a
#: problem no model swap fixes.
def classify_outcome(exc: BaseException) -> str:
    """`config_error`, `auth_error`, or `model_error` — the run outcome a provider call's
    exception should record, for escalation to key off of.

    `config_error`: a `MissingCredentialError` — how the provider factories
    (`dkd.providers.*.make_client`) report a missing/unset API key env var. The project is
    misconfigured; no model on the chain will authenticate any better.

    `auth_error`: HTTP 401 (bad/expired credential), 402 (payment required — the account,
    not the request, is the problem) or 403 (forbidden). The provider rejected the
    credential itself, not the request.

    `model_error`: everything else — a 429, a 5xx, a malformed request, a connection drop —
    the ordinary "try a different model or configuration" failure the chain exists for.
    """
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status in (401, 402, 403):
        return "auth_error"
    if isinstance(exc, MissingCredentialError):
        return "config_error"
    return "model_error"
