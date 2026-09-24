"""`dkify auth login/logout` — both paths, no remote call.

The browser path is driven end to end over the REAL loopback listener, with only the
token exchange and userinfo stubbed. That covers begin → listener → parse → exchange →
save, which is where the wiring bugs live; nothing here reaches Clerk (NFR-003).
"""

from __future__ import annotations

import queue
import stat
import threading
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import auth, oauth, oauth_listener
from dkify.auth_cli import auth_app

runner = CliRunner()


@pytest.fixture(autouse=True)
def _free_callback_port(monkeypatch):
    """Each test's loopback listener gets its own free port. The real default (8765) is
    fixed by the Clerk registration, so two xdist workers both binding it collided with
    "Port 8765 is already in use". The redirect URI follows the port, so nothing else moves."""
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(oauth, "DEFAULT_REDIRECT_PORT", port)


@pytest.fixture()
def store(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(path))
    for name in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_SUBJECT"):
        monkeypatch.delenv(name, raising=False)
    return path


class _OkHealth:
    def __init__(self, **_kw) -> None: ...
    def health(self) -> str:
        return "ok"


@pytest.fixture()
def stub_backend(monkeypatch):
    import dkify.mesh.backends.http as http_mod

    monkeypatch.setattr(http_mod, "HttpBackend", _OkHealth)
    return _OkHealth


# ------------------------------------------------------------------- the api-key path


def test_the_api_key_path_still_stores_exactly_what_it_stored_before(store, stub_backend):
    result = runner.invoke(auth_app, ["login", "--token", "ak_1", "--org", "org_1"])
    assert result.exit_code == 0, result.output
    credential = auth.load()
    assert credential is not None
    assert (credential.org_id, credential.token) == ("org_1", "ak_1")
    assert credential.expires_at is None
    assert auth.oauth_state() is None  # an API key has no refresh material
    assert stat.S_IMODE(store.stat().st_mode) == 0o600


def test_the_api_key_path_records_its_source(store, stub_backend):
    runner.invoke(auth_app, ["login", "--token", "ak_1", "--org", "org_1"])
    assert auth.load().source == "api-key"  # type: ignore[union-attr]


def test_token_implies_api_key_and_opens_no_browser(store, stub_backend, monkeypatch):
    def explode(_url):
        raise AssertionError("a browser must not open on the --token path")

    monkeypatch.setattr(oauth_listener, "open_browser", explode)
    assert runner.invoke(auth_app, ["login", "--token", "ak_1", "--org", "org_1"]).exit_code == 0


def test_a_rejected_api_key_saves_nothing(store, monkeypatch):
    class _Bad(_OkHealth):
        def health(self) -> str:
            return "401 rejected"

    import dkify.mesh.backends.http as http_mod

    monkeypatch.setattr(http_mod, "HttpBackend", _Bad)
    result = runner.invoke(auth_app, ["login", "--token", "ak_1", "--org", "org_1"])
    assert result.exit_code == 1
    assert auth.load() is None


# ------------------------------------------------------------------- the browser path


def _drive_browser(url: str) -> bool:
    """Stand in for the browser: fetch the authorize URL's redirect_uri with a code."""
    import urllib.parse

    params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    redirect = params["redirect_uri"][0]
    state = params["state"][0]

    def visit() -> None:
        try:
            urllib.request.urlopen(f"{redirect}?code=THECODE&state={state}", timeout=5).read()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=visit, daemon=True).start()
    return True


@pytest.fixture()
def browser(monkeypatch):
    monkeypatch.setattr(oauth_listener, "open_browser", _drive_browser)
    monkeypatch.setattr(
        oauth, "exchange_code",
        lambda request, code, **kw: oauth.TokenSet(
            access_token="at_BROWSER", refresh_token="rt_BROWSER",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            scopes=("email", "offline_access"),
        ),
    )
    monkeypatch.setattr(
        oauth, "fetch_userinfo",
        lambda token, **kw: {"sub": "user_42", "email": "nick@example.test"},
    )


def test_a_browser_login_stores_the_token_and_its_refresh_material(store, browser, stub_backend):
    result = runner.invoke(auth_app, ["login", "--org", "org_1", "--port", "0"])
    assert result.exit_code == 0, result.output
    credential = auth.load()
    assert credential is not None
    assert credential.token == "at_BROWSER"
    assert credential.subject == "user_42"
    assert credential.source == "oauth"
    assert credential.expires_at is not None  # US-3: a real expiry, at last
    state = auth.oauth_state()
    assert state is not None and state.refresh_token == "rt_BROWSER"


def test_a_browser_login_never_prints_either_token(store, browser, stub_backend):
    result = runner.invoke(auth_app, ["login", "--org", "org_1", "--port", "0"])
    assert "at_BROWSER" not in result.output
    assert "rt_BROWSER" not in result.output
    assert "THECODE" not in result.output


def test_a_browser_login_prints_the_url_so_a_headless_box_can_still_sign_in(
    store, browser, stub_backend
):
    result = runner.invoke(auth_app, ["login", "--org", "org_1", "--port", "0"])
    assert "/oauth/authorize?" in result.output


def test_a_mismatched_state_saves_nothing(store, stub_backend, monkeypatch):
    def wrong_state(url: str) -> bool:
        import urllib.parse

        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        redirect = params["redirect_uri"][0]

        def visit() -> None:
            try:
                urllib.request.urlopen(f"{redirect}?code=EVIL&state=WRONG", timeout=5).read()
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=visit, daemon=True).start()
        return True

    monkeypatch.setattr(oauth_listener, "open_browser", wrong_state)
    result = runner.invoke(auth_app, ["login", "--org", "org_1", "--port", "0"])
    assert result.exit_code == 1
    assert auth.load() is None
    assert auth.oauth_state() is None


def test_a_busy_port_is_a_sentence_and_saves_nothing(store, stub_backend):
    slot: queue.Queue = queue.Queue(maxsize=1)
    servers, port = oauth_listener.bind_loopback(0, slot)
    try:
        result = runner.invoke(auth_app, ["login", "--org", "org_1", "--port", str(port)])
        assert result.exit_code == 1
        assert str(port) in result.output
        assert auth.load() is None
    finally:
        oauth_listener.shutdown(servers)


# ------------------------------------------------------------------------- logout


def _signed_in() -> None:
    auth.save_oauth(
        auth.Credential(org_id="org_1", token="at_1", source="oauth",
                        expires_at=datetime.now(UTC) + timedelta(hours=1)),
        auth.OAuthState(refresh_token="rt_1", client_id="cid", issuer="https://issuer.test"),
    )


def test_logout_revokes_the_refresh_token_FIRST(store, monkeypatch):
    # It outlives the access token, so if only one call gets through it must be that one.
    order: list[str] = []

    def record(token, client_id, **kw):
        order.append(token)
        return True

    monkeypatch.setattr(oauth, "revoke", record)
    _signed_in()
    assert runner.invoke(auth_app, ["logout"]).exit_code == 0
    assert order == ["rt_1", "at_1"]
    assert auth.load() is None and auth.oauth_state() is None


def test_logout_deletes_locally_even_when_the_issuer_is_unreachable(store, monkeypatch):
    def unreachable(*_a, **_k):
        raise oauth.OAuthUnavailable("no network")

    monkeypatch.setattr(oauth, "revoke", unreachable)
    _signed_in()
    result = runner.invoke(auth_app, ["logout"])
    assert result.exit_code == 0
    # The whole point: an offline user must still be able to log out.
    assert auth.load() is None
    assert auth.oauth_state() is None
    assert "could not reach the issuer" in result.output


def test_no_revoke_skips_the_issuer_but_still_deletes(store, monkeypatch):
    monkeypatch.setattr(oauth, "revoke", lambda *a, **k: pytest.fail("must not revoke"))
    _signed_in()
    assert runner.invoke(auth_app, ["logout", "--no-revoke"]).exit_code == 0
    assert auth.load() is None


def test_logout_of_an_api_key_profile_revokes_nothing(store, stub_backend, monkeypatch):
    monkeypatch.setattr(oauth, "revoke", lambda *a, **k: pytest.fail("nothing to revoke"))
    runner.invoke(auth_app, ["login", "--token", "ak_1", "--org", "org_1"])
    assert runner.invoke(auth_app, ["logout"]).exit_code == 0
    assert auth.load() is None
