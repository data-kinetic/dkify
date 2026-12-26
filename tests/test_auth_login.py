"""`dkify auth login`: PKCE callback, private session file, org choice and key mint (859 T008)."""

from __future__ import annotations

import argparse
import base64
import hashlib
import threading
import urllib.parse
import urllib.request

import pytest
from dkify import api, auth_login


def test_pkce_pair_is_s256() -> None:
    verifier, challenge = auth_login.pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert challenge == expected


def test_authorize_url_carries_pkce_and_state() -> None:
    url = auth_login.authorize_url(
        "https://issuer/authorize", "dkify-cli", "http://127.0.0.1:9/cb", "state-1", "challenge-1"
    )
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["dkify-cli"]
    assert query["state"] == ["state-1"]
    assert query["code_challenge"] == ["challenge-1"]
    assert query["code_challenge_method"] == ["S256"]
    assert "email" in query["scope"][0]


def test_session_file_is_owner_only_and_roundtrips(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    session = {
        "schema": auth_login.SESSION_SCHEMA,
        "issuer": "https://issuer",
        "access_token": "token-1",
    }
    path = auth_login.save_session(session)
    assert path == tmp_path / ".config" / "dkify" / "session.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert auth_login.load_session() == session
    path.chmod(0o644)
    with pytest.raises(auth_login.AuthError, match="owner-only"):
        auth_login.load_session()
    path.chmod(0o600)
    assert auth_login.clear_session() is True
    assert auth_login.clear_session() is False


def test_login_exchanges_code_and_stores_session(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv(api.URL_ENV, "https://api.example.test")
    calls: list[tuple[str, dict | None]] = []

    def opener(url: str, *, method: str = "GET", body: dict | None = None, **kwargs):
        calls.append((url, body))
        if url.endswith("/.well-known/openid-configuration"):
            return {
                "authorization_endpoint": "https://issuer.example/authorize",
                "token_endpoint": "https://issuer.example/token",
            }
        assert url == "https://issuer.example/token" and method == "POST"
        assert body and body["grant_type"] == "authorization_code" and body["code"] == "code-1"
        assert body["code_verifier"]
        return {"access_token": "access-1", "refresh_token": "refresh-1", "expires_in": 3600}

    def browser_open(url: str) -> bool:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        redirect = query["redirect_uri"][0]
        state = query["state"][0]

        def hit() -> None:
            urllib.request.urlopen(f"{redirect}?code=code-1&state={state}", timeout=10).read()

        threading.Thread(target=hit, daemon=True).start()
        return True

    args = argparse.Namespace(
        issuer="https://issuer.example",
        client_id="dkify-cli",
        api_url=None,
        org=None,
        invite=None,
        create_org=None,
        scopes=None,
    )
    session, base = auth_login.login(args, browser_open=browser_open, opener=opener)
    assert base == "https://api.example.test"
    assert session["schema"] == auth_login.SESSION_SCHEMA
    assert session["access_token"] == "access-1" and session["expires_at"]
    assert auth_login.load_session() == session
    assert calls[0][0].endswith("/.well-known/openid-configuration")
    assert calls[1][0] == "https://issuer.example/token"


def test_resolve_org_refuses_to_guess() -> None:
    orgs = [
        {"id": "o1", "slug": "one", "role": "admin"},
        {"id": "o2", "slug": "two", "role": "viewer"},
    ]
    assert auth_login.resolve_org(orgs, "two")["id"] == "o2"
    with pytest.raises(auth_login.AuthError, match="multiple orgs"):
        auth_login.resolve_org(orgs, None)
    with pytest.raises(auth_login.AuthError, match="redeem an invite"):
        auth_login.resolve_org([], None)


def test_run_mints_and_stores_a_scoped_key_without_printing_it(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        auth_login,
        "login",
        lambda args: (
            {"schema": auth_login.SESSION_SCHEMA, "access_token": "session-token"},
            "https://api.example.test",
        ),
    )
    calls: list[dict] = []

    class FakeSessionApi:
        def __init__(self, base_url: str, access_token: str) -> None:
            assert base_url == "https://api.example.test" and access_token == "session-token"

        def get(self, path: str) -> dict:
            assert path == "/v1/orgs"
            return {"orgs": [{"id": "org-1", "slug": "acme", "role": "admin"}]}

        def post(
            self,
            path: str,
            body: dict,
            *,
            org_id: str | None = None,
            idempotency_key: str | None = None,
        ) -> dict:
            calls.append({"path": path, "body": body, "org_id": org_id, "key": idempotency_key})
            assert path == "/v1/api-keys" and org_id == "org-1" and idempotency_key
            return {"token": "dk_key_secret_once"}

    monkeypatch.setattr(auth_login, "SessionApi", FakeSessionApi)
    args = argparse.Namespace(
        org=None, invite=None, create_org=None, scopes="dk:org:read,dk:intents:write"
    )
    assert auth_login.run(args) == 0
    assert api.load_config() == {
        "url": "https://api.example.test",
        "key": "dk_key_secret_once",
        "org": "org-1",
    }
    assert "dk_key_secret_once" not in capsys.readouterr().out
    assert calls[0]["body"] == {"scopes": ["dk:org:read", "dk:intents:write"]}
