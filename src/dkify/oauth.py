"""`dk.oauth.v1` — signing in to Clerk from a terminal.

Replaces dk-cli's device-code login, which is retired with the server that made it
possible. That flow talked to platform-api, not to Clerk: platform-api held the session
and minted its own opaque `dk_clerk_*`. Clerk itself does not offer the device grant —
measured 2026-09-10 at `/.well-known/oauth-authorization-server`:

    grant_types_supported: ['authorization_code', 'refresh_token']

with no `device_authorization_endpoint`. So this is a replacement, not a port.

What it is instead: **authorization code + PKCE (S256) on a loopback redirect** — RFC
8252, the standard flow for a native app on a machine with a browser.

    public client, no secret   a secret shipped inside a CLI is not a secret, and
                               PKCE is what makes one unnecessary
    loopback redirect          localhost on a FIXED port, never a wildcard host —
                               fixed because Clerk matches the redirect exactly
    state, checked             a callback whose state does not match is discarded
    S256 only                  `plain` is a downgrade this never offers

Everything here is pure except `exchange_code` and `revoke`, which take an injected
`transport`. That is deliberate: PKCE generation, the authorize URL, the callback parse
and the token-response parse are where the security properties live, and all four are
testable without a socket (NFR-003 — no network in the test suite).

[NOLOG] No function here returns a string containing a token in an error message.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Callable, Protocol

SCHEMA = "dk.oauth.v1"

DEFAULT_ISSUER = "https://clerk.datakinetic.com"

#: What a CLI needs and no more. `openid` is deliberately ABSENT: the registered
#: application rejects it (`invalid_scope`), and the discovery document lists what the
#: SERVER supports, not what a given client is permitted. `offline_access` is what makes
#: a refresh token possible, and therefore FR-004 possible at all.
DEFAULT_SCOPES: tuple[str, ...] = ("email", "profile", "user:org:read", "offline_access")

#: The loopback host, and it is `localhost` for one reason only: Clerk matches redirect
#: URIs EXACTLY, and `http://localhost:8765/callback` is what is registered.
#:
#: RFC 8252 §7.3 prefers the IP literal `127.0.0.1`, because `localhost` goes through
#: name resolution and can land on `::1` instead. That preference loses to the registry:
#: an unregistered redirect is refused outright, so a "more correct" 127.0.0.1 would
#: simply never authenticate. The listener therefore binds BOTH families — see
#: `dkify.oauth_listener.bind_loopback`, which lives in its own module so that this one
#: stays pure and socket-free. `localhost` resolves to `::1` FIRST on macOS, so an
#: IPv4-only listener loses the browser's first attempt every time.
LOOPBACK_HOST = "localhost"

#: Fixed, not ephemeral — for the same reason. RFC 8252 §7.3 asks servers to allow any
#: port on a loopback redirect precisely so a CLI can take whatever the OS gives it, but
#: Clerk requires an exact string match, so the port is part of the registration.
#: Changing it means changing the dashboard entry in the same breath.
DEFAULT_REDIRECT_PORT = 8765

#: The `gladys-remote-connector` application in the `dkc` Clerk instance — a PUBLIC
#: client, which is what permits PKCE with no secret. A client id is a public
#: identifier, not a credential: it is in the authorize URL of every sign-in, so it
#: belongs in source rather than in the credential store. `DKIFY_OAUTH_CLIENT_ID`
#: overrides it, which is how a dedicated dkify application gets adopted without a
#: release.
DEFAULT_CLIENT_ID = "TZQnALpHPHAyn5ig"

USER_AGENT = "dkify/2.0 (+https://github.com/data-kinetic/dkify)"

#: Clerk's edge 401s Python's default `Python-urllib/…` User-Agent as a banned client
#: signature. That cost a day once already — the mesh backend carries the same note.
_HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json"}


class OAuthError(RuntimeError):
    """A failure the user can act on, phrased as a sentence that says what to do."""


class OAuthUnavailable(OAuthError):
    """The issuer could not be reached at all — as distinct from refusing us.

    The difference decides whether a caller may carry on. A refused refresh means the
    login is over and the user must sign in again; an unreachable issuer means the
    network is down, and dkify's whole offline story (the mesh queue, the unattended
    telemetry flush) depends on that NOT being treated as a logout.

    A subclass rather than a flag, so every existing `except OAuthError` still catches it.
    """


class Transport(Protocol):
    """A POST that returns (status, body). Injected so the tests need no socket."""

    def __call__(self, url: str, form: dict[str, str], headers: dict[str, str]) -> tuple[int, str]:
        ...


# ------------------------------------------------------------------------------ PKCE


@dataclass(frozen=True)
class Pkce:
    verifier: str
    challenge: str
    method: str = "S256"


def make_pkce(entropy: Callable[[int], bytes] = secrets.token_bytes) -> Pkce:
    """A fresh PKCE pair.

    RFC 7636 §4.1 puts the verifier between 43 and 128 characters; 32 random bytes
    base64url-encoded is 43. Unpadded, because `=` is not in the unreserved set and a
    padded verifier fails verification at some servers and not others — which is the
    worst kind of bug to have.
    """
    verifier = _b64url(entropy(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return Pkce(verifier=verifier, challenge=challenge)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


# ----------------------------------------------------------------------- the request


@dataclass(frozen=True)
class AuthRequest:
    """One in-flight login. `state` and `verifier` must survive until the callback."""

    client_id: str
    redirect_uri: str
    pkce: Pkce
    state: str
    scopes: tuple[str, ...] = DEFAULT_SCOPES
    issuer: str = DEFAULT_ISSUER
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def authorize_url(self) -> str:
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(self.scopes),
            "state": self.state,
            "code_challenge": self.pkce.challenge,
            "code_challenge_method": self.pkce.method,
            **self.extra,
        }
        return f"{self.issuer.rstrip('/')}/oauth/authorize?" + urllib.parse.urlencode(params)


def begin(
    client_id: str,
    port: int,
    *,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
    issuer: str = DEFAULT_ISSUER,
    entropy: Callable[[int], bytes] = secrets.token_bytes,
) -> AuthRequest:
    if not client_id:
        raise OAuthError(
            "No OAuth client id. Register a dkify application in the Clerk dashboard and "
            "set DKIFY_OAUTH_CLIENT_ID, or pass --client-id."
        )
    return AuthRequest(
        client_id=client_id,
        redirect_uri=f"http://{LOOPBACK_HOST}:{port}/callback",
        pkce=make_pkce(entropy),
        state=_b64url(entropy(24)),
        scopes=scopes,
        issuer=issuer,
    )


# ---------------------------------------------------------------------- the callback


def parse_callback(raw_path: str, expected_state: str) -> str:
    """The authorization code out of the redirect, or a refusal that names the reason.

    The state check is the CSRF defence and is not optional: without it, anyone able to
    reach the loopback listener can feed it a code of their choosing and have the CLI
    exchange it. Compared with `secrets.compare_digest` — this is a security comparison,
    and a short-circuiting `==` leaks length and prefix through timing.
    """
    query = urllib.parse.urlparse(raw_path).query
    params = urllib.parse.parse_qs(query, keep_blank_values=True)

    def one(name: str) -> str:
        values = params.get(name) or []
        return values[0] if values else ""

    error = one("error")
    if error:
        description = one("error_description") or ""
        if error == "invalid_scope":
            raise OAuthError(
                "Clerk refused the requested scopes (invalid_scope). The application is "
                "permitted a narrower set than the server advertises — check the scopes on "
                "the dkify application in the Clerk dashboard. "
                f"{description}".strip()
            )
        raise OAuthError(f"Authorization failed: {error}. {description}".strip())

    state = one("state")
    if not state or not secrets.compare_digest(state, expected_state):
        raise OAuthError(
            "The callback's state did not match the one this login started with. "
            "Discarding it — this is what stops someone else's code being exchanged."
        )

    code = one("code")
    if not code:
        raise OAuthError("The callback carried no authorization code.")
    return code


# --------------------------------------------------------------------------- tokens


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str = ""
    expires_at: datetime | None = None
    scopes: tuple[str, ...] = ()
    token_type: str = "Bearer"

    def redacted(self) -> dict:
        """What may be printed or logged. [NOLOG]"""
        return {
            "token_type": self.token_type,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "scopes": list(self.scopes),
            "access_token": f"…{self.access_token[-4:]}" if len(self.access_token) > 8 else "set",
            "refresh_token": "set" if self.refresh_token else "none",
        }


def parse_token_response(body: str, *, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> TokenSet:
    """A token response into a TokenSet.

    `expires_in` is seconds-from-now, and it is the thing that closes US-3: dkify's
    `auth login` never populated `expires_at`, so the existing expiry check was dead
    code and every lapse cost a wasted 401 to discover. An OAuth token states its
    lifetime, so there is nothing to guess.

    A response with no `expires_in` yields `expires_at=None`, which reads as "no expiry
    recorded" — deliberately NOT as "does not expire" (FR-003).
    """
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise OAuthError("The token endpoint did not return JSON.") from exc
    if not isinstance(data, dict):
        raise OAuthError("The token endpoint returned something that is not an object.")

    access = data.get("access_token")
    if not access or not isinstance(access, str):
        raise OAuthError("The token endpoint returned no access_token.")

    expires_at = None
    lifetime = data.get("expires_in")
    if isinstance(lifetime, (int, float)) and lifetime > 0:
        expires_at = now() + timedelta(seconds=int(lifetime))

    scope = data.get("scope") or ""
    return TokenSet(
        access_token=access,
        refresh_token=str(data.get("refresh_token") or ""),
        expires_at=expires_at,
        scopes=tuple(scope.split()) if isinstance(scope, str) and scope else (),
        token_type=str(data.get("token_type") or "Bearer"),
    )


def _post(url: str, form: dict[str, str], headers: dict[str, str]) -> tuple[int, str]:
    request = urllib.request.Request(
        url, data=urllib.parse.urlencode(form).encode(), method="POST"
    )
    for key, value in {**_HEADERS, **headers}.items():
        request.add_header(key, value)
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return int(response.status), response.read().decode()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode(errors="replace")
    except Exception as exc:  # noqa: BLE001 — surfaced as a sentence, never a traceback
        raise OAuthUnavailable(
            f"Could not reach {urllib.parse.urlsplit(url).netloc}: {exc}"
        ) from exc


def exchange_code(
    request: AuthRequest, code: str, *, transport: Transport = _post,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> TokenSet:
    """Authorization code -> tokens. The verifier is what proves this is the same client."""
    status, body = transport(
        f"{request.issuer.rstrip('/')}/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": request.redirect_uri,
            "client_id": request.client_id,
            "code_verifier": request.pkce.verifier,
        },
        {},
    )
    if status != 200:
        raise OAuthError(_describe(status, body, "exchange the authorization code"))
    return parse_token_response(body, now=now)


def refresh(
    refresh_token: str, client_id: str, *, issuer: str = DEFAULT_ISSUER,
    transport: Transport = _post, now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> TokenSet:
    """Renew before the call, rather than spending a 401 to discover the lapse (FR-004).

    Clerk may or may not rotate the refresh token. When it returns a new one it is used;
    when it does not, the caller must keep the old one — so a TokenSet with an empty
    `refresh_token` means "unchanged", never "revoked".
    """
    if not refresh_token:
        raise OAuthError("No refresh token stored — sign in again with `dkify auth login`.")
    status, body = transport(
        f"{issuer.rstrip('/')}/oauth/token",
        {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id},
        {},
    )
    if status != 200:
        raise OAuthError(_describe(status, body, "refresh the credential"))
    return parse_token_response(body, now=now)


def revoke(
    token: str, client_id: str, *, issuer: str = DEFAULT_ISSUER, transport: Transport = _post
) -> bool:
    """Revoke at the issuer, so logout means something server-side (FR-006).

    platform-api's revoke deleted the access-token key and left the refresh key live for
    up to 24 hours (R-04a). Revoking against Clerk directly is what removes that whole
    class of bug rather than reimplementing it.

    RFC 7009 says a revocation endpoint answers 200 even for a token it does not
    recognise, so a `True` here means "the issuer accepted the request", never "a live
    credential was definitely destroyed".
    """
    if not token:
        return False
    status, _body = transport(
        f"{issuer.rstrip('/')}/oauth/token/revoke",
        {"token": token, "client_id": client_id},
        {},
    )
    return status in (200, 204)


def _describe(status: int, body: str, action: str) -> str:
    """A sentence naming the fix. Never echoes the body wholesale — it can carry a token."""
    hint = ""
    try:
        parsed = json.loads(body)
        code = parsed.get("error") if isinstance(parsed, dict) else None
        if code == "invalid_grant":
            hint = " The code or refresh token was already used, or has expired."
        elif code == "invalid_client":
            hint = " The client id is not one this issuer knows."
        elif code == "invalid_scope":
            hint = " The application is permitted a narrower scope set than was requested."
        elif isinstance(code, str) and code:
            hint = f" ({code})"
    except (json.JSONDecodeError, AttributeError):
        pass
    if status == 401:
        return f"Could not {action}: 401 — the credential was rejected.{hint}"
    if status == 403:
        return f"Could not {action}: 403 — valid, but not permitted here.{hint}"
    return f"Could not {action}: HTTP {status}.{hint}"


def fetch_userinfo(
    access_token: str, *, issuer: str = DEFAULT_ISSUER,
    opener: Callable[[urllib.request.Request], tuple[int, str]] | None = None,
) -> dict:
    """Subject and verified email — what `subject` is populated from, and the claim
    gladys's roster joins on. An empty dict on failure: a missing profile is not a
    reason to throw away a working token."""
    request = urllib.request.Request(f"{issuer.rstrip('/')}/oauth/userinfo")
    for key, value in _HEADERS.items():
        request.add_header(key, value)
    request.add_header("Authorization", f"Bearer {access_token}")
    try:
        if opener is not None:
            status, body = opener(request)
        else:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, body = int(response.status), response.read().decode()
        if status != 200:
            return {}
        parsed = json.loads(body)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:  # noqa: BLE001
        return {}
