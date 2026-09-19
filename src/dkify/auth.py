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
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Callable

    from dkify.oauth import TokenSet

CREDENTIALS_REL = ".dk/credentials.json"
DEFAULT_API_BASE = "https://api.datakinetic.com"

#: The second key namespace of the credentials store (D007): `telemetry.otlp`
#: holds the OTLP HTTP basic-auth pair (FR-015), beside the `profiles` that
#: carry the Clerk bearer. Two top-level keys, one 0600 file.
#: The third key namespace (003 FR-004/FR-006): `oauth.<profile>` holds the REFRESH
#: material for a browser sign-in, beside the `profiles` that carry the access token.
#:
#: Deliberately not fields on `Credential`. Two reasons, and the first is structural:
#: this reader has NO environment branch, so `DK_API_TOKEN` cannot reach it — whereas a
#: `Credential.refresh_token` would depend on `load()`'s env path remembering to blank it
#: forever. And `Credential.redacted()` is what `auth status` dumps into bug reports; the
#: cheapest guarantee a refresh token never lands in one is for it not to be on that
#: object at all.
OAUTH_NAMESPACE = "oauth"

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
    storage: str = "file"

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
            "storage": self.storage,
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


@dataclass(frozen=True)
class OAuthState:
    """The refresh material for one profile. Never printed, never in `Credential`."""

    refresh_token: str = ""
    client_id: str = ""
    issuer: str = ""
    scopes: tuple[str, ...] = ()

    def redacted(self) -> dict:
        """What a log line or `auth status` may show. [NOLOG]"""
        return {
            "refresh_token": "set" if self.refresh_token else "none",
            "client_id": self.client_id,
            "issuer": self.issuer,
            "scopes": list(self.scopes),
        }


def _read_file() -> dict:
    from dkify.credential_store import read
    return read(credentials_path())


def _write_store(data: dict) -> None:
    from dkify.credential_store import write
    write(credentials_path(), data)


def storage_provenance() -> dict:
    from dkify.credential_store import provenance
    return provenance(credentials_path())


def load(profile: str = "default") -> Credential | None:
    """The active credential: environment first, then the stored profile.

    Environment wins so a CI job, a container, or a one-off `DK_API_TOKEN=… dkify …`
    does not have to disturb the developer's own login.
    """
    token = os.environ.get("DK_API_TOKEN")
    if token and profile == os.environ.get("DK_PROFILE", "default"):
        return Credential(
            org_id=os.environ.get("DK_ORG_ID", ""),
            token=token,
            api_base=os.environ.get("DK_API_BASE", DEFAULT_API_BASE),
            subject=os.environ.get("DK_SUBJECT", ""),
            label="environment",
            source="env",
            storage="env",
        )

    entry = (_read_file().get("profiles") or {}).get(profile)
    if not entry or not entry.get("token"):
        return None
    expires = entry.get("expires_at")
    parsed = None
    if expires:
        try:
            parsed = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
        except ValueError:
            parsed = None
    return Credential(
        org_id=str(entry.get("org_id", "")),
        token=str(entry["token"]),
        api_base=str(entry.get("api_base") or DEFAULT_API_BASE),
        subject=str(entry.get("subject", "")),
        label=str(entry.get("label", "")),
        expires_at=parsed,
        source=str(entry.get("source") or "profile"),
        storage=storage_provenance()["kind"],
    )


def stored_org(profile: str = "default") -> str:
    """The organization id a previous login settled on for `profile`, or `""`.

    Reads the profile entry ALONE, deliberately bypassing `load()`'s environment channel.
    `load()` answers "what credential should this call use", and a `DK_API_TOKEN` in the
    environment rightly wins there. This answers a different question — "what org did this
    machine already establish" — and an env token's org is not evidence about that.

    Absence is `""`, never an exception: this feeds a resolver whose whole job is to try the
    next thing, and a missing file is the ordinary state on a new machine.
    """
    entry = (_read_file().get("profiles") or {}).get(profile) or {}
    return str(entry.get("org_id") or "")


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
    profiles[profile] = _profile_entry(credential)
    _write_store(data)
    return path


def _profile_entry(credential: Credential) -> dict:
    """The stored shape of a profile — one definition, so the three writers cannot drift.

    `source` is here because it was NOT: `save()` wrote six keys and dropped it, so
    `load()` hardcoded `"profile"` and FR-003's "a stored credential MUST record its
    source" was not actually met. Values: `oauth` | `api-key` | `env`. An old file with
    no `source` reads back as `profile`, so nothing breaks.
    """
    return {
        "org_id": credential.org_id,
        "token": credential.token,
        "api_base": normalize_api_base(credential.api_base),
        "subject": credential.subject,
        "label": credential.label,
        "expires_at": credential.expires_at.isoformat() if credential.expires_at else None,
        "source": credential.source,
    }


def forget(profile: str = "default") -> bool:
    """Drop a profile.

    Goes through `_write_secure` too: the file still holds every OTHER profile's token
    after this returns, so a logout must not be the one write that leaves them at 0644.
    """
    data = _read_file()
    profiles = data.get("profiles") or {}
    oauth_ns = data.get(OAUTH_NAMESPACE) or {}
    had_profile = profile in profiles
    had_oauth = profile in oauth_ns
    from dkify.credential_broker import remove_profile_tokens
    removed_broker = remove_profile_tokens(data, profile)
    if not had_profile and not had_oauth and not removed_broker:
        return False
    profiles.pop(profile, None)
    legacy = ((data.get("legacy") or {}).get("typescript-dk-cli") or {}).get(profile)
    if isinstance(legacy, dict):
        legacy.pop("auth", None)
    # The refresh token outlives the access token, so leaving it behind would mean a
    # logout that did not log anything out.
    oauth_ns.pop(profile, None)
    if oauth_ns or OAUTH_NAMESPACE in data:
        data[OAUTH_NAMESPACE] = oauth_ns
    _write_store(data)
    return True


#: How long before expiry a credential is renewed. Twelve times the mesh backend's
#: 10-second request timeout, and a rounding error against a one-hour Clerk token — so a
#: `mesh sync` making several sequential calls plus a queue drain cannot cross the line
#: mid-run.
REFRESH_SKEW_SECONDS = 120


def oauth_state(profile: str = "default") -> OAuthState | None:
    """The refresh material for a profile, or None.

    NOTE THE ABSENCE: there is no environment branch here, unlike `load()`. A
    `DK_API_TOKEN` in CI must never appear to carry a refresh token, and the structural
    way to guarantee that is for the environment to have no path into this function.
    """
    namespace = _read_file().get(OAUTH_NAMESPACE)
    if not isinstance(namespace, dict):
        return None
    entry = namespace.get(profile)
    if not isinstance(entry, dict):
        return None
    scopes = entry.get("scopes")
    return OAuthState(
        refresh_token=str(entry.get("refresh_token") or ""),
        client_id=str(entry.get("client_id") or ""),
        issuer=str(entry.get("issuer") or ""),
        scopes=tuple(scopes) if isinstance(scopes, (list, tuple)) else (),
    )


def save_oauth(credential: Credential, state: OAuthState, profile: str = "default") -> Path:
    """Persist a browser sign-in: the access token AND its refresh material, in ONE write.

    One write, not two, so a crash cannot leave a fresh access token beside a wiped
    refresh token — which is exactly the state that costs an unnecessary re-login.
    """
    path = credentials_path()
    data = _read_file()
    data.setdefault("version", 1)
    data.setdefault("profiles", {})[profile] = _profile_entry(credential)
    data.setdefault(OAUTH_NAMESPACE, {})[profile] = {
        "refresh_token": state.refresh_token,
        "client_id": state.client_id,
        "issuer": state.issuer,
        "scopes": list(state.scopes),
    }
    _write_store(data)
    return path


def record_refresh(tokens: "TokenSet", profile: str = "default") -> Credential:
    """Store a refreshed token set, WITHOUT losing the refresh token when it is not rotated.

    `oauth.refresh()` returns an empty `refresh_token` when Clerk does not rotate, and an
    empty string means UNCHANGED, never revoked. So the rule is `new or stored` — never a
    `dict.update()` or a `{**stored, **new}`, both of which would cheerfully overwrite a
    live refresh token with `""`. That is a silent logout on the next call, and it is the
    single easiest way to get this wrong.
    """
    existing = load(profile)
    stored = oauth_state(profile) or OAuthState()
    credential = Credential(
        org_id=existing.org_id if existing else "",
        token=tokens.access_token,
        api_base=existing.api_base if existing else DEFAULT_API_BASE,
        subject=existing.subject if existing else "",
        label=existing.label if existing else "",
        expires_at=tokens.expires_at,
        source="oauth",
    )
    save_oauth(
        credential,
        OAuthState(
            refresh_token=tokens.refresh_token or stored.refresh_token,
            client_id=stored.client_id,
            issuer=stored.issuer,
            scopes=tuple(tokens.scopes) or stored.scopes,
        ),
        profile,
    )
    return credential


def active_credential(
    profile: str = "default", *, now: "Callable[[], datetime] | None" = None
) -> Credential | None:
    """The credential to make a call with — renewed first if it is about to lapse.

    This is FR-004/SC-005: no command should spend a 401 to discover its credential
    expired. Called at the one point where a hosted-mesh backend is constructed, so a
    single hook covers every read and write.

    Three refusals to refresh, each deliberate:

      * `source == "env"` — CI owns its own token lifecycle. Never touch it.
      * no `expires_at` — nothing to reason about, and an API key is a different class.
      * no stored refresh token — there is nothing to refresh WITH.

    And one that matters more: an issuer that cannot be REACHED leaves the existing
    credential in place and returns it. dkify's offline story — the mesh queue, the
    unattended telemetry flush — depends on a dead network not being treated as a logout.
    An issuer that REFUSES us is a different thing, and that exception is allowed out.
    """
    from datetime import datetime as _dt

    credential = load(profile)
    if credential is None or credential.source == "env" or credential.expires_at is None:
        return credential

    clock = now or (lambda: _dt.now(UTC))
    remaining = (credential.expires_at - clock()).total_seconds()
    if remaining > REFRESH_SKEW_SECONDS:
        return credential

    state = oauth_state(profile)
    if state is None or not state.refresh_token:
        return credential

    from dkify import oauth as _oauth

    try:
        tokens = _oauth.refresh(
            state.refresh_token,
            state.client_id or _oauth.DEFAULT_CLIENT_ID,
            issuer=state.issuer or _oauth.DEFAULT_ISSUER,
        )
    except _oauth.OAuthUnavailable:
        return credential  # offline is not a logout
    return record_refresh(tokens, profile)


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


def normalize_api_base(value: str) -> str:
    """Normalize one explicit destination, excluding credentials and URL suffix tricks."""
    from urllib.parse import urlsplit
    from dkify.credential_store import CredentialStoreError
    parsed = urlsplit(value)
    if (parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment
            or (parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"))):
        raise CredentialStoreError("API destination requires HTTPS or loopback HTTP without URL credentials")
    return value.rstrip("/")


def bound_credential(
    *, profile: str, org_id: str | None = None, api_base: str | None = None
) -> Credential:
    """Resolve one profile and enforce any explicitly requested destination identity.

    A command that selects only a profile inherits that profile's organization and API
    endpoint. Explicit overrides remain fail-closed: neither may redirect the selected
    credential to another tenant or host.
    """
    from dkify.credential_store import CredentialStoreError
    credential = active_credential(profile)
    if credential is None:
        raise CredentialStoreError("No credential in the selected profile")
    requested_org = org_id or credential.org_id
    endpoint = normalize_api_base(api_base or credential.api_base)
    if not requested_org:
        raise CredentialStoreError("Selected profile has no organization binding")
    if credential.org_id != requested_org or normalize_api_base(credential.api_base) != endpoint:
        raise CredentialStoreError("Selected profile does not match the requested organization and API destination")
    if credential.expired:
        raise CredentialStoreError("Selected credential is expired and could not be renewed")
    return credential
