"""`dkify auth` — the credential for the hosted mesh and telemetry.

WHERE IT LIVES, AND WHY NOT IN THE REPO. `~/.dk/credentials.json`, mode 0600 — never
under `.dk/`. Everything under `.dk/` is designed to be committed; a token there is one
`git add -A` from being published, and `.gitignore` is not a security boundary.

WHAT IS STORED. Two key namespaces on the same file, and neither is ever printed.
`profiles` — a bearer token and the org it is scoped to, for the hosted mesh and the
harness-runs sink. `telemetry.otlp` — the OTLP HTTP basic-auth pair (FR-015), read by
the telemetry flush. `dkify auth status` prints the subject and the expiry and never
the token, because the common reason to run it is to paste the output into a bug report.

CI AND HEADLESS. `DK_API_TOKEN` / `DK_ORG_ID` / `DK_API_BASE` beat the stored profile.
A CI job should not need a login flow, and a token in the environment is the one place a
CI system can put a secret.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

CREDENTIALS_REL = ".dk/credentials.json"
DEFAULT_API_BASE = "https://api.datakinetic.com"

#: The second key namespace of the credentials store (D007): `telemetry.otlp`
#: holds the OTLP HTTP basic-auth pair (FR-015), beside the `profiles` that
#: carry the Clerk bearer. Two top-level keys, one 0600 file.
TELEMETRY_NAMESPACE = "telemetry"
OTLP_NAMESPACE = "otlp"


def credentials_path() -> Path:
    """`~/.dk/credentials.json`. `DK_CREDENTIALS` overrides it, for tests and for a
    machine that keeps its secrets somewhere specific."""
    override = os.environ.get("DK_CREDENTIALS")
    return Path(override) if override else Path.home() / CREDENTIALS_REL


@dataclass(frozen=True)
class Credential:
    org_id: str
    token: str
    api_base: str = DEFAULT_API_BASE
    subject: str = ""
    label: str = ""
    expires_at: datetime | None = None
    source: str = "profile"        # profile | env

    @property
    def expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= datetime.now(UTC)

    def redacted(self) -> dict:
        """Everything except the token. What `auth status` prints."""
        return {
            "org_id": self.org_id,
            "api_base": self.api_base,
            "subject": self.subject,
            "label": self.label,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "source": self.source,
            "token": f"…{self.token[-4:]}" if len(self.token) > 8 else "set",
        }


@dataclass(frozen=True)
class OTLPCredential:
    """The OTLP HTTP basic-auth pair (FR-015 / D007).

    The second key namespace of `~/.dk/credentials.json` — `telemetry.otlp`,
    beside the `profiles` that carry the Clerk bearer. Read whole by the
    telemetry flush; never logged.
    """

    username: str
    password: str

    def redacted(self) -> dict:
        """What a log line may show. The password never prints (`[NOLOG]`)."""
        return {"username": self.username, "password": "set"}


def _read_file() -> dict:
    path = credentials_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load(profile: str = "default") -> Credential | None:
    """The active credential: environment first, then the stored profile.

    Environment wins so a CI job, a container, or a one-off `DK_API_TOKEN=… dkify …`
    does not have to disturb the developer's own login.
    """
    token = os.environ.get("DK_API_TOKEN")
    if token:
        return Credential(
            org_id=os.environ.get("DK_ORG_ID", ""),
            token=token,
            api_base=os.environ.get("DK_API_BASE", DEFAULT_API_BASE),
            subject=os.environ.get("DK_SUBJECT", ""),
            label="environment",
            source="env",
        )

    entry = (_read_file().get("profiles") or {}).get(profile)
    if not entry or not entry.get("token"):
        return None
    expires = entry.get("expires_at")
    parsed = None
    if expires:
        try:
            parsed = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
        except ValueError:
            parsed = None
    return Credential(
        org_id=str(entry.get("org_id", "")),
        token=str(entry["token"]),
        api_base=str(entry.get("api_base") or DEFAULT_API_BASE),
        subject=str(entry.get("subject", "")),
        label=str(entry.get("label", "")),
        expires_at=parsed,
    )


def otlp_credential() -> OTLPCredential | None:
    """The OTLP HTTP basic-auth pair, or None when it is not stored.

    Reads the `telemetry.otlp` namespace of `~/.dk/credentials.json` — the
    machine-level store outside the project, never under `.dk/` (FR-015).
    Absence and malformation both read as None: a missing pair is a "not
    configured" condition for the flush, never a crash, and never something
    logged. There is no environment channel for this pair — `DK_API_TOKEN` is
    the bearer channel and stays that way (D007).
    """
    namespace = _read_file().get(TELEMETRY_NAMESPACE)
    if not isinstance(namespace, dict):
        return None
    entry = namespace.get(OTLP_NAMESPACE)
    if not isinstance(entry, dict):
        return None
    username = entry.get("username")
    password = entry.get("password")
    if (
        not isinstance(username, str)
        or not username
        or not isinstance(password, str)
        or not password
    ):
        return None
    return OTLPCredential(username=username, password=password)


#: Owner read/write only. The one mode a credential file may ever have.
_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR


def _write_secure(path: Path, body: str) -> None:
    """Write a credential file that is NEVER briefly readable by anyone else.

    The previous version wrote the file and then chmod'd it. Between those two calls the
    token existed on disk at whatever the umask allowed — 0644 on a typical developer
    machine. That is a window, not a race anyone has to win: whoever is watching the
    directory just opens it.

    So the mode goes on a temp file BEFORE any secret is written into it, and the temp is
    then renamed over the destination. Same directory, so `os.replace` is a rename within
    one filesystem rather than a copy with a window of its own. The pattern is gladys's
    file vault (`store/file/vault.py`), which got it right first — NFR-002 names that as
    the reference for this reason.

    A failed write leaves the previous file untouched and no half-written credential
    beside it.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_name = tmp.name
            os.chmod(tmp_name, _FILE_MODE)  # BEFORE the body. This is the whole point.
            tmp.write(body)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, path)
        tmp_name = None
    finally:
        if tmp_name is not None:
            with suppress(OSError):
                os.unlink(tmp_name)
    # `os.replace` carries the temp file's mode across, so this is already 0600. Kept as
    # a second pass for the case where the destination pre-existed at a wider mode on a
    # filesystem that preserves the target's permissions instead.
    with suppress(OSError):
        path.chmod(_FILE_MODE)


def save(credential: Credential, profile: str = "default") -> Path:
    """Write the profile. The file is never group- or world-readable, not even briefly.

    See `_write_secure`: the mode is set on a temp file before the token is written into
    it, and the temp is renamed into place.
    """
    path = credentials_path()
    data = _read_file()
    data.setdefault("version", 1)
    profiles = data.setdefault("profiles", {})
    profiles[profile] = {
        "org_id": credential.org_id,
        "token": credential.token,
        "api_base": credential.api_base,
        "subject": credential.subject,
        "label": credential.label,
        "expires_at": credential.expires_at.isoformat() if credential.expires_at else None,
    }
    _write_secure(path, json.dumps(data, indent=2) + "\n")
    return path


def forget(profile: str = "default") -> bool:
    """Drop a profile.

    Goes through `_write_secure` too: the file still holds every OTHER profile's token
    after this returns, so a logout must not be the one write that leaves them at 0644.
    """
    data = _read_file()
    profiles = data.get("profiles") or {}
    if profile not in profiles:
        return False
    del profiles[profile]
    _write_secure(credentials_path(), json.dumps(data, indent=2) + "\n")
    return True


def token_shaped(text: str) -> bool:
    """Whether a string looks like a credential.

    Used by `doctor` to check that nothing token-shaped is git-tracked. Deliberately
    narrow: a broad pattern over a repo carrying finance and pharma templates matches
    account numbers constantly, and a check that cries wolf is one people learn to skip.
    """
    import re

    return bool(
        re.search(
            r"\b(sk-ant-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{20,}|sk_(?:live|test)_[A-Za-z0-9]{16,}"
            r"|nvapi-[A-Za-z0-9_-]{16,}|dk_[A-Za-z0-9]{24,})\b",
            text,
        )
    )
