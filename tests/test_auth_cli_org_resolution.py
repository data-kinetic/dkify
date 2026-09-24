"""`dkify auth login` finds the organization id instead of demanding it.

The prompt this replaces was unconditional, and on the browser path it fired AFTER the
token exchange had already succeeded — so a flow that had done all its real work stopped to
ask a question the machine could usually answer. It also made `login` impossible to run
unattended, and it had no test at all: every `login` call in `test_auth_cli_oauth.py` passes
`--org org_1`, which is precisely why an interactive block could ship.

One test per rung, plus the ordering between them, plus the one case that must still ask.
"""

from __future__ import annotations

import queue
import threading
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import auth, oauth, oauth_listener
from dkify.auth_cli import auth_app

runner = CliRunner()

#: The browser path binds the loopback listener. On 8765 these tests failed whenever
#: something local held that port; each test gets a free one (conftest `free_callback_port`).
pytestmark = pytest.mark.usefixtures("free_callback_port")

STORED = "org_FROM_A_PREVIOUS_LOGIN"
CLAIMED = "org_FROM_CLERK"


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


def _drive_browser(url: str) -> bool:
    """Answer the authorize URL on the real loopback listener, as the other suite does."""

    def go() -> None:
        parsed = urllib.parse.urlparse(url)
        state = urllib.parse.parse_qs(parsed.query)["state"][0]
        redirect = urllib.parse.parse_qs(parsed.query)["redirect_uri"][0]
        try:
            urllib.request.urlopen(f"{redirect}?code=CODE&state={state}", timeout=5).read()
        except Exception:  # pragma: no cover - the listener records it either way
            pass

    threading.Thread(target=go, daemon=True).start()
    return True


import urllib.parse  # noqa: E402  (after _drive_browser's definition reads clearer)


@pytest.fixture()
def browser(monkeypatch):
    """The token exchange succeeds; userinfo carries no org unless a test adds one."""
    monkeypatch.setattr(oauth_listener, "open_browser", _drive_browser)
    monkeypatch.setattr(
        oauth, "exchange_code",
        lambda request, code, **kw: oauth.TokenSet(
            access_token="at_BROWSER", refresh_token="rt_BROWSER",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            scopes=("email", "user:org:read", "offline_access"),
        ),
    )
    claims: dict = {"sub": "user_42", "email": "nick@example.test"}
    monkeypatch.setattr(oauth, "fetch_userinfo", lambda token, **kw: claims)
    return claims


def _seed(store: Path, org: str) -> None:
    """A profile a previous login left behind."""
    auth.save(auth.Credential(org_id=org, token="ak_OLD", source="api-key"))
    assert auth.stored_org() == org


# ------------------------------------------------------------------ rung by rung

def test_the_flag_wins_over_everything(store, browser, stub_backend, monkeypatch):
    monkeypatch.setenv("DK_ORG_ID", "org_FROM_ENV")
    _seed(store, STORED)
    browser["org_id"] = CLAIMED

    result = runner.invoke(auth_app, ["login", "--org", "org_EXPLICIT", "--port", "0"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == "org_EXPLICIT"


def test_the_environment_is_consulted_so_ci_can_run_unattended(store, browser, stub_backend, monkeypatch):
    # DK_ORG_ID was already honoured by auth.load()'s env channel and ignored by login,
    # so a CI job could supply a token and not the org it belonged to.
    monkeypatch.setenv("DK_ORG_ID", "org_FROM_ENV")
    _seed(store, STORED)

    result = runner.invoke(auth_app, ["login", "--port", "0"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == "org_FROM_ENV"


def test_a_returning_human_is_not_asked_again(store, browser, stub_backend):
    # THE rung that matters. They answered this once; asking again is the bug.
    _seed(store, STORED)

    result = runner.invoke(auth_app, ["login", "--port", "0"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == STORED
    assert "Organization id" not in result.output


def test_the_clerk_claim_is_used_on_a_machine_with_no_history(store, browser, stub_backend):
    # `user:org:read` has been requested since the browser flow shipped and never read.
    browser["org_id"] = CLAIMED

    result = runner.invoke(auth_app, ["login", "--port", "0"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == CLAIMED


def test_a_stored_org_outranks_the_claim(store, browser, stub_backend):
    # Predictability for a returning user beats the issuer's idea of their active org:
    # the stored value is the one their mesh already works against.
    _seed(store, STORED)
    browser["org_id"] = CLAIMED

    result = runner.invoke(auth_app, ["login", "--port", "0"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == STORED


# ------------------------------------------------------------------ the last resort

def test_a_genuinely_new_machine_still_asks(store, browser, stub_backend):
    # Nothing to infer from: no flag, no env, no profile, no claim. Asking is correct here
    # — what was wrong was asking when the answer was already known.
    result = runner.invoke(auth_app, ["login", "--port", "0"], input="org_TYPED\n")

    assert result.exit_code == 0, result.output
    assert "Organization id" in result.output
    assert auth.load().org_id == "org_TYPED"


def test_the_source_of_an_inferred_org_is_named(store, browser, stub_backend):
    # An org silently inherited from a stale profile is a correct-looking wrong answer.
    # Naming the rung costs one line and answers "why that one?" before it is asked.
    _seed(store, STORED)

    result = runner.invoke(auth_app, ["login", "--port", "0"])

    assert STORED in result.output
    assert "previous login" in result.output


# ------------------------------------------------------------------ the api-key path

def test_the_api_key_path_resolves_the_org_too(store, stub_backend):
    # The same prompt existed twice. Fixing one would have left `--api-key` interactive,
    # which is the path CI actually uses.
    _seed(store, STORED)

    result = runner.invoke(auth_app, ["login", "--api-key", "--token", "ak_NEW"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == STORED
    assert auth.load().token == "ak_NEW"


def test_an_empty_environment_value_is_not_an_answer(store, browser, stub_backend, monkeypatch):
    # `DK_ORG_ID=` set-but-empty is the shape a misfiring CI script produces. Treating it
    # as a value would store an empty org, and HttpBackend would then build /orgs//mesh/...
    # — a malformed URL and a 404 rather than a refusal that says what is wrong.
    monkeypatch.setenv("DK_ORG_ID", "   ")
    _seed(store, STORED)

    result = runner.invoke(auth_app, ["login", "--port", "0"])

    assert result.exit_code == 0, result.output
    assert auth.load().org_id == STORED


def test_stored_org_ignores_the_environment_credential_channel(store, monkeypatch):
    # `auth.load()` prefers DK_API_TOKEN, and rightly. `stored_org` answers a different
    # question — what this machine established — so an env token's org is not evidence.
    _seed(store, STORED)
    monkeypatch.setenv("DK_API_TOKEN", "ak_FROM_ENV")
    monkeypatch.setenv("DK_ORG_ID", "org_FROM_ENV")

    assert auth.load().org_id == "org_FROM_ENV"
    assert auth.stored_org() == STORED


def test_stored_org_on_a_machine_with_no_file_is_empty_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "nothing.json"))
    assert auth.stored_org() == ""
