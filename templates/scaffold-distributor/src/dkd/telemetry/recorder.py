"""Telemetry writers — atomic <run_id>.json + append-only <run_id>.transcript.jsonl.

[NOLOG]: redact known secret-shaped strings from any captured text.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any

from dkd.telemetry.schema import Run

_SECRET_PATTERNS = [
    re.compile(r"\b(nvapi-[A-Za-z0-9_\-]{16,})\b"),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{20,})\b"),
    re.compile(r"\b(sk-ant-[A-Za-z0-9_\-]{20,})\b"),
    # Matches "Authorization: Bearer <token>" too: the label is not part of the match,
    # so it survives untouched while the token after "Bearer" is redacted either way.
    # `+`, `/` and `=` are in the class so a base64-encoded bearer token (which commonly
    # uses them) is redacted in full, not just its alphanumeric prefix.
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9_\-\.+/=]{8,})"),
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
    """Replace known API-key shapes with REDACTED. Best-effort; not a guarantee."""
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


def _default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    raise TypeError(f"unserializable: {type(obj).__name__}")


def _atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        dir=path.parent,
        delete=False,
        encoding="utf-8",
        suffix=".tmp",
    ) as fh:
        tmp = Path(fh.name)
        fh.write(payload)
    os.replace(tmp, path)


def _scrub_leaves(obj: Any) -> Any:
    """`redact_text` on every string leaf of a JSON-shaped value."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [_scrub_leaves(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _scrub_leaves(v) for k, v in obj.items()}
    return obj


class TelemetryRecorder:
    """One recorder per run. Writes the summary JSON on close; appends events live."""

    def __init__(self, runs_dir: Path | str, run_id: str) -> None:
        self.runs_dir = Path(runs_dir)
        self.run_id = run_id
        self.summary_path = self.runs_dir / f"{run_id}.json"
        self.transcript_path = self.runs_dir / f"{run_id}.transcript.jsonl"
        self._fh: TextIOWrapper | None = None  # opened lazily

    def __enter__(self) -> TelemetryRecorder:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._fh = self.transcript_path.open("a", encoding="utf-8")
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None

    def event(self, type_: str, **data: Any) -> None:
        """Append one transcript event."""
        if self._fh is None:
            raise RuntimeError("TelemetryRecorder used outside of context manager")
        # Secret env VALUES are scrubbed from string leaves (tool output, messages), never
        # from the serialized line, where they could match a number or a path.
        leaves = _scrub_leaves(json.loads(json.dumps(data, default=_default)))
        line = json.dumps(
            {
                "ts": datetime.now(tz=UTC).isoformat(),
                "type": type_,
                "data": leaves,
            },
            default=_default,
        )
        self._fh.write(redact(line) + "\n")
        self._fh.flush()

    def write_summary(self, run: Run) -> Path:
        payload = json.dumps(run.to_json_dict(), default=_default, indent=2)
        _atomic_write(self.summary_path, redact(payload))
        return self.summary_path


@contextmanager
def open_recorder(runs_dir: Path | str, run_id: str) -> Iterator[TelemetryRecorder]:
    rec = TelemetryRecorder(runs_dir, run_id)
    with rec:
        yield rec
