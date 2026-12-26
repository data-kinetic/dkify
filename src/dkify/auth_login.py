"""`dkify auth login`: a person's Clerk OAuth sign-in (Authorization Code + PKCE).

The CLI is a public OAuth client: it binds a loopback listener on 127.0.0.1, opens the issuer's
authorize URL, verifies `state`, exchanges the code plus the PKCE verifier at the token endpoint,
and stores the session file `dk.session.v1` at `~/.config/dkify/session.json` (0600 in a 0700
directory). It then resolves the person's org, offers invite / verified-domain / create-org
admission when they have none, and mints a scoped API key stored through `api.py`. Nothing here
prints a token, code, verifier or key.

Tags: [SECRT] [ZVAL] [TYPED]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from dkify import api, emit

SESSION_SCHEMA = "dk.session.v1"
SESSION_NAME = "session.json"
DEFAULT_CLIENT_ID = "dkify-cli"
ISSUER_ENV = "DK_OIDC_ISSUER"
CLIENT_ID_ENV = "DK_OIDC_CLIENT_ID"
DEFAULT_SCOPES = ("dk:org:read", "dk:intents:write", "dk:repositories:write")


class AuthError(Exception):
    """A usage or authorization failure; no token is in the message."""


# ----------------------------------------------------------------------------- session file


def session_path() -> Path:
    return api.config_dir() / SESSION_NAME


def _private_write(path: Path, payload: dict) -> None:
    directory = path.parent
    temporary = directory / f".{path.name}.tmp"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True)
                handle.write("\n")
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise AuthError(f"cannot write {path}: {exc.strerror or exc}") from None


def save_session(session: dict) -> Path:
    if not isinstance(session, dict) or session.get("schema") != SESSION_SCHEMA:
        raise AuthError(f"session must have schema {SESSION_SCHEMA}")
    path = session_path()
    _private_write(path, session)
    return path


def load_session() -> dict | None:
    path = session_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AuthError(f"cannot read {path}: {exc.strerror or exc}") from None
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise AuthError(f"{path} is {oct(mode)}: the session must be owner-only; chmod 600 {path}")
    try:
        session = json.loads(text)
    except ValueError:
        raise AuthError(f"{path} is not JSON: run `dkify auth login` again") from None
    if not isinstance(session, dict) or session.get("schema") != SESSION_SCHEMA:
        raise AuthError(f"{path} is not a {SESSION_SCHEMA} session: run `dkify auth login` again")
    return session


def clear_session() -> bool:
    path = session_path()
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise AuthError(f"cannot remove {path}: {exc.strerror or exc}") from None
    return True


# ----------------------------------------------------------------------------- OAuth PKCE


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode("ascii")
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def authorize_url(
    authorization_endpoint: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: tuple[str, ...] = ("openid", "profile", "email"),
) -> str:
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{authorization_endpoint}?{query}"


def _json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict | None = None,
    body: dict | None = None,
    timeout: float = 20.0,
) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Accept": "application/json",
            "User-Agent": "dkify/auth-login",
            **(headers or {}),
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            parsed = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            parsed = {}
        reason = (
            (parsed.get("error_description") or parsed.get("error") or f"HTTP {exc.code}")
            if isinstance(parsed, dict)
            else f"HTTP {exc.code}"
        )
        raise AuthError(f"OAuth endpoint refused the request: {reason}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise AuthError(f"cannot reach OAuth endpoint: {getattr(exc, 'reason', exc)}") from None
    try:
        parsed = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise AuthError("OAuth endpoint answered with non-JSON") from None
    if not isinstance(parsed, dict):
        raise AuthError("OAuth endpoint answered with an unexpected document")
    return parsed


def discover(issuer: str) -> dict:
    base = issuer.rstrip("/")
    document = _json_request(f"{base}/.well-known/openid-configuration")
    authorization = document.get("authorization_endpoint")
    token = document.get("token_endpoint")
    if not isinstance(authorization, str) or not isinstance(token, str):
        raise AuthError("OIDC discovery did not name authorization_endpoint and token_endpoint")
    return {"authorization_endpoint": authorization, "token_endpoint": token}


def exchange_code(
    token_endpoint: str, client_id: str, code: str, redirect_uri: str, verifier: str
) -> dict:
    answer = _json_request(
        token_endpoint,
        method="POST",
        body={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
    )
    if not isinstance(answer.get("access_token"), str) or not answer["access_token"]:
        raise AuthError("token endpoint returned no access_token")
    return answer


def _session_from_token(answer: dict, issuer: str, client_id: str) -> dict:
    now = datetime.now(UTC)
    expires_in = answer.get("expires_in")
    expires_at = None
    if isinstance(expires_in, (int, float)):
        expires_at = (now + timedelta(seconds=expires_in)).strftime("%Y-%m-%dT%H:%M:%SZ")
    session = {
        "schema": SESSION_SCHEMA,
        "issuer": issuer,
        "client_id": client_id,
        "obtained_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": expires_at,
    }
    for field in ("access_token", "refresh_token", "id_token"):
        if isinstance(answer.get(field), str) and answer[field]:
            session[field] = answer[field]
    return session


class _CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path != "/callback":
            self.send_error(404)
            return
        self.server.callback = urllib.parse.parse_qs(parsed.query)  # type: ignore[attr-defined]
        body = b"<html><body>Signed in. You can close this window.</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def login(
    args: argparse.Namespace, *, browser_open=webbrowser.open, opener=_json_request, port: int = 0
) -> tuple[dict, str]:
    issuer = (getattr(args, "issuer", None) or os.environ.get(ISSUER_ENV) or "").strip()
    if not issuer:
        raise AuthError(f"no OIDC issuer: set {ISSUER_ENV} or pass --issuer")
    client_id = (
        getattr(args, "client_id", None) or os.environ.get(CLIENT_ID_ENV) or DEFAULT_CLIENT_ID
    ).strip()
    configured_url = (
        getattr(args, "api_url", None)
        or os.environ.get(api.URL_ENV)
        or api.load_config().get("url")
    )
    if not configured_url:
        raise AuthError(f"no API URL: set {api.URL_ENV} or pass --api-url")
    endpoints = discover(issuer) if opener is _json_request else _discover_with(opener, issuer)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    # Bind the listener first so the redirect URI names the actual ephemeral port.
    server = HTTPServer(("127.0.0.1", port), _CallbackHandler)
    chosen_port = server.server_port
    redirect_uri = f"http://127.0.0.1:{chosen_port}/callback"
    url = authorize_url(
        endpoints["authorization_endpoint"], client_id, redirect_uri, state, challenge
    )
    server.callback = None  # type: ignore[attr-defined]
    server.timeout = 300
    try:
        if not browser_open(url):
            raise AuthError(f"could not open the browser; open this URL to sign in: {url}")
        server.handle_request()
        callback = getattr(server, "callback", None)
    finally:
        server.server_close()
    if not isinstance(callback, dict):
        raise AuthError("login callback did not arrive")
    if callback.get("state", [""])[0] != state:
        raise AuthError("login callback state did not match")
    if callback.get("error"):
        raise AuthError(f"login was refused: {callback['error'][0]}")
    code = callback.get("code", [""])[0]
    if not code:
        raise AuthError("login callback carried no code")
    if opener is _json_request:
        answer = exchange_code(endpoints["token_endpoint"], client_id, code, redirect_uri, verifier)
    else:
        answer = _exchange_with(
            opener, endpoints["token_endpoint"], client_id, code, redirect_uri, verifier
        )
    session = _session_from_token(answer, issuer, client_id)
    save_session(session)
    return session, configured_url.rstrip("/")


def _discover_with(opener, issuer: str) -> dict:
    document = opener(f"{issuer.rstrip('/')}/.well-known/openid-configuration")
    if (
        not isinstance(document, dict)
        or not document.get("authorization_endpoint")
        or not document.get("token_endpoint")
    ):
        raise AuthError("OIDC discovery did not name authorization_endpoint and token_endpoint")
    return {
        "authorization_endpoint": document["authorization_endpoint"],
        "token_endpoint": document["token_endpoint"],
    }


def _exchange_with(
    opener, token_endpoint: str, client_id: str, code: str, redirect_uri: str, verifier: str
) -> dict:
    answer = opener(
        token_endpoint,
        method="POST",
        body={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
    )
    if not isinstance(answer, dict) or not answer.get("access_token"):
        raise AuthError("token endpoint returned no access_token")
    return answer


# ----------------------------------------------------------------------------- session API


class SessionApi:
    """The session bearer can list/join orgs; org-scoped calls add X-DK-Org + Idempotency-Key."""

    def __init__(self, base_url: str, access_token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.access_token = access_token

    def _call(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        org_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.access_token}"}
        if org_id:
            headers["x-dk-org"] = org_id
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        data = None if body is None else json.dumps(body).encode("utf-8")
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}/{path.lstrip('/')}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                status = response.status
        except urllib.error.HTTPError as exc:
            raw, status = exc.read(), exc.code
        except (urllib.error.URLError, OSError) as exc:
            raise api.ApiUnreachable(
                f"cannot reach {self.base_url}: {getattr(exc, 'reason', exc)}"
            ) from None
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except (ValueError, UnicodeDecodeError):
            raise api.ApiError(
                status, "invalid_response", f"{path} answered a non-JSON body"
            ) from None
        if status >= 300:
            error = parsed.get("error") if isinstance(parsed, dict) else None
            if isinstance(error, dict) and isinstance(error.get("code"), str):
                details = error.get("details") if isinstance(error.get("details"), dict) else {}
                raise api.ApiError(
                    status,
                    error["code"],
                    str(error.get("message") or f"{path} refused {status}"),
                    details,
                )
            raise api.ApiError(status, f"http_{status}", f"{path} answered {status}")
        return parsed if isinstance(parsed, dict) else {"value": parsed}

    def get(self, path: str) -> dict:
        return self._call("GET", path)

    def post(
        self,
        path: str,
        body: dict,
        *,
        org_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        return self._call("POST", path, body, org_id=org_id, idempotency_key=idempotency_key)


def _stable_key(*parts: object) -> str:
    return hashlib.sha256(
        json.dumps(parts, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def resolve_org(orgs: list[dict], requested: str | None) -> dict:
    if requested:
        matches = [org for org in orgs if requested in (org.get("slug"), org.get("id"))]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise AuthError(f"org {requested!r} is ambiguous; pass its id")
        raise AuthError(
            f"no membership in org {requested!r}; available: "
            + ", ".join(str(org.get("slug")) for org in orgs)
            if orgs
            else f"no membership in org {requested!r}"
        )
    if len(orgs) == 1:
        return orgs[0]
    if not orgs:
        raise AuthError(
            "you have no orgs yet: redeem an invite (--invite CODE), join by your verified company "
            "domain, or create one (--create-org slug:name)"
        )
    raise AuthError(
        "you belong to multiple orgs: pass --org with one of "
        + ", ".join(str(org.get("slug")) for org in orgs)
    )


def run(args: argparse.Namespace) -> int:
    try:
        session, api_url = login(args)
    except AuthError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    try:
        client = SessionApi(api_url, session["access_token"])
        if getattr(args, "invite", None):
            invite = args.invite.strip()
            client.post(
                "/v1/orgs/join", {"code": invite}, idempotency_key=_stable_key("join", invite)
            )
        if getattr(args, "create_org", None):
            if ":" not in args.create_org:
                raise AuthError("--create-org must be slug:name")
            slug, name = (part.strip() for part in args.create_org.split(":", 1))
            if not slug or not name:
                raise AuthError("--create-org must be slug:name")
            client.post(
                "/v1/orgs",
                {"slug": slug, "name": name},
                idempotency_key=_stable_key("org-create", slug, name),
            )
        listed = client.get("/v1/orgs")
        orgs = [org for org in listed.get("orgs", []) if isinstance(org, dict)]
        org = resolve_org(orgs, getattr(args, "org", None))
        scopes = [
            scope.strip()
            for scope in (getattr(args, "scopes", None) or ",".join(DEFAULT_SCOPES)).split(",")
            if scope.strip()
        ]
        if not scopes:
            raise AuthError("--scopes must name at least one scope")
        minted = client.post(
            "/v1/api-keys",
            {"scopes": scopes},
            org_id=str(org["id"]),
            idempotency_key=_stable_key("api-key", org["id"], scopes),
        )
        token = minted.get("token")
        if not isinstance(token, str) or not token:
            raise AuthError("the API answered a key without its one-time token")
        path = api.save_config(api_url, token, str(org["id"]))
        session = {
            **session,
            "org": {"id": org.get("id"), "slug": org.get("slug"), "role": org.get("role")},
        }
        save_session(session)
        emit.result(
            {
                "url": api_url,
                "org": org.get("slug"),
                "role": org.get("role"),
                "scopes": scopes,
                "session": str(session_path()),
                "config": str(path),
                "expires_at": session.get("expires_at"),
            },
            f"signed in; org {org.get('slug')} ({org.get('role')}); stored the API key in "
            f"{path} (0600) for scopes {', '.join(scopes)}; session in {session_path()}",
        )
        return 0
    except AuthError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiUnreachable as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiError as exc:
        emit.event("error", exc.describe(), log=False)
        return 1


def logout() -> int:
    try:
        removed = clear_session()
    except AuthError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    path = session_path()
    emit.result(
        {"path": str(path), "removed": removed},
        f"removed {path}" if removed else f"nothing stored at {path}",
    )
    return 0


def register_command(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser(
        "auth", help="sign in to the DK API with Clerk OAuth (PKCE), or sign out"
    )
    actions = parser.add_subparsers(dest="auth_action", metavar="<action>", required=True)
    login_parser = actions.add_parser(
        "login", help="sign in, choose an org, mint and store a scoped API key"
    )
    login_parser.add_argument(
        "--org", metavar="ORG", help="org slug or id (required when you belong to more than one)"
    )
    login_parser.add_argument(
        "--invite", metavar="CODE", help="redeem an invite code after sign-in"
    )
    login_parser.add_argument(
        "--create-org", metavar="SLUG:NAME", help="create an org and become its admin"
    )
    login_parser.add_argument(
        "--scopes",
        metavar="A,B",
        help="comma-separated API key scopes (default: org read, intents write, repos write)",
    )
    login_parser.add_argument(
        "--issuer", metavar="URL", help=f"OIDC issuer (default: {ISSUER_ENV})"
    )
    login_parser.add_argument(
        "--client-id",
        metavar="ID",
        help=f"OAuth client id (default: {CLIENT_ID_ENV} or {DEFAULT_CLIENT_ID})",
    )
    login_parser.add_argument(
        "--api-url",
        metavar="URL",
        help=f"DK API base URL (default: {api.URL_ENV} or stored config)",
    )
    login_parser.set_defaults(fn=_cmd_auth)
    actions.add_parser("logout", help="remove the stored dk.session.v1 session file").set_defaults(
        fn=_cmd_auth
    )


def _cmd_auth(args: argparse.Namespace) -> int:
    return logout() if getattr(args, "auth_action", None) == "logout" else run(args)
