"""Shared secret-shape and string-leaf redaction. [NOLOG]"""
from __future__ import annotations
import os
import re
from typing import Any

#: [NOLOG]. Best-effort, not a guarantee — the real protection is that prompts and diffs
#: never leave the machine at all (see the telemetry projection). These shapes are the
#: ones that turn up in a captured tool output or an error string.
_SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9_\-\.+/=]{8,})"),
    re.compile(r"\b(nvapi-[A-Za-z0-9_\-]{16,})\b"),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{20,})\b"),
    re.compile(r"\b(sk-ant-[A-Za-z0-9_\-]{20,})\b"),
    re.compile(r"\b(sk_(?:live|test)_[A-Za-z0-9]{16,})\b"),   # Clerk, for the hosted API
    re.compile(r"\b(dk_[A-Za-z0-9]{24,})\b"),                  # dkify's own tokens
    re.compile(r"(?i)(authorization:\s*(?:bearer|basic)\s+)([A-Za-z0-9_\-\.=+/]{8,})"),
    # GitHub (classic personal/OAuth/server tokens, fine-grained PATs), AWS access key
    # ids, Slack tokens.
    re.compile(r"\b((?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{20,})\b"),
    re.compile(r"\b(github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\b((?:AKIA|ASIA)[A-Z0-9]{16})\b"),
    re.compile(r"\b(xox[abprs]-[A-Za-z0-9-]{10,})"),
]

#: `scheme://user:password@host` (the user may be empty: `redis://:pw@host`) — the
#: password becomes `***`, the rest stays readable.
_URL_CREDENTIALS = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.\-]*://[^\s:/@]*:)([^\s@/]+)(@)")

#: Environment variables whose VALUES are secrets by name: a whole `_`-separated word of
#: the name is one of these (`OPENAI_API_KEY`, `DB_PASSWORD`; not `KEYBOARD_LAYOUT`,
#: `UV_KEYRING_PROVIDER` or `X_MAX_TOKENS`) ...
_SECRET_ENV_WORDS = frozenset({"KEY", "APIKEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD"})
#: ... and the name does not end in a word that says the value merely DESCRIBES a secret
#: (`GH_TOKEN_FILE`, `SSH_KEY_TYPE`, `AWS_ACCESS_KEY_ID` — whose value has a shape rule).
_NOT_A_SECRET_SUFFIX = frozenset({
    "FILE", "PATH", "DIR", "TYPE", "PROVIDER", "LAYOUT", "NAME", "ID", "URL", "HOST",
    "PORT", "COUNT", "LIMIT", "SIZE", "MAX", "MIN", "MODE", "FORMAT", "ALGORITHM",
})
_SECRET_ENV_MIN_LEN = 8


def _looks_like_env_secret(name: str, value: str) -> bool:
    words = [w for w in re.split(r"[^A-Z0-9]+", name.upper()) if w]
    if not words or words[-1] in _NOT_A_SECRET_SUFFIX:
        return False
    if not any(w in _SECRET_ENV_WORDS for w in words):
        return False
    v = value.strip()
    if len(v) < _SECRET_ENV_MIN_LEN or re.fullmatch(r"[-+]?[0-9][0-9_.,]*", v):
        return False  # short, or a number: replacing it would corrupt unrelated numbers
    # A path: replacing it would rewrite stored paths. Only an explicit path prefix or a
    # path that exists counts — a base64 secret (AWS's secret keys) contains `/` too.
    if v.startswith(("/", "~", "./")):
        return False
    try:
        return not os.path.exists(v)
    except (OSError, ValueError):
        return True


def _secret_env_values() -> list[str]:
    values = {v.strip() for k, v in os.environ.items() if v and _looks_like_env_secret(k, v)}
    return sorted(values, key=len, reverse=True)  # longest first: no partial leftovers


def redact(text: str) -> str:
    out = text
    for pat in _SECRET_PATTERNS:
        out = pat.sub(lambda m: m.group(0).replace(m.group(len(m.groups())), "REDACTED"), out)
    return _URL_CREDENTIALS.sub(lambda m: m.group(1) + "***" + m.group(3), out)


def redact_text(text: str) -> str:
    """`redact`, plus the VALUES of secret-named environment variables.

    FREE TEXT ONLY — gate output, error strings, transcript string leaves, raw reviewer
    replies, diffs. Never serialized JSON as a whole: a value that happens to equal a
    number or a path elsewhere in the document would corrupt it (a numeric
    `X_API_TOKEN` made `Ledger.save` fail). `redact` alone is safe anywhere.
    """
    out = redact(text)
    for value in _secret_env_values():
        if value in out:
            out = out.replace(value, "REDACTED")
    return out



def redact_leaves(obj: Any) -> Any:
    """`redact_text` on every string leaf of a JSON-shaped value — the safe way to apply
    the env-value scrub to structured data (never to the serialized document)."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_leaves(v) for v in obj]
    if isinstance(obj, dict):
        return {k: redact_leaves(v) for k, v in obj.items()}
    return obj

