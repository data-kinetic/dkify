"""Tests for `dk.oauth.v1` — the flow that replaces dk-cli's device login.

No network (NFR-003). Every transport is injected, which is possible because the parts
carrying the security properties — PKCE, the state check, the callback parse, the token
parse — are pure functions.

The state check gets a real adversarial test rather than a happy-path one. It is the
whole CSRF defence: without it, anything that can reach the loopback listener can hand
the CLI a code of its choosing and have it exchanged.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from dkify import oauth


def fixed_entropy(n: int) -> bytes:
    return bytes(range(n))


def req(**kw) -> oauth.AuthRequest:
    kw.setdefault("client_id", "client_abc")
    kw.setdefault("port", 51789)
    return oauth.begin(entropy=fixed_entropy, **kw)


# ------------------------------------------------------------------------------ PKCE


def test_the_challenge_is_the_sha256_of_the_verifier():
    pkce = oauth.make_pkce(fixed_entropy)
    expected = base64.urlsafe_b64encode(
        hashlib.sha256(pkce.verifier.encode("ascii")).digest()
    ).decode().rstrip("=")
    assert pkce.challenge == expected
    assert pkce.method == "S256"


def test_the_verifier_is_within_the_length_rfc7636_allows():
    verifier = oauth.make_pkce().verifier
    assert 43 <= len(verifier) <= 128


def test_neither_half_carries_base64_padding():
    # `=` is not in the unreserved set. A padded verifier verifies at some servers and
    # not others, which is the worst kind of bug to have.
    pkce = oauth.make_pkce()
    assert "=" not in pkce.verifier and "=" not in pkce.challenge


def test_two_logins_never_share_a_verifier_or_a_state():
    a, b = req(), oauth.begin("client_abc", 51789)
    assert a.pkce.verifier != b.pkce.verifier
    assert a.state != b.state


# --------------------------------------------------------------------- the request


def test_the_redirect_matches_what_is_registered_not_what_rfc8252_prefers():
    # RFC 8252 §7.3 prefers the IP literal, because `localhost` goes through name
    # resolution. That preference LOSES to the registry: Clerk matches redirect URIs
    # exactly, so a "more correct" 127.0.0.1 would simply never authenticate.
    # The listener binds both families instead — see dkify.oauth_listener.
    assert req().redirect_uri == "http://localhost:51789/callback"


def test_the_redirect_host_is_never_a_wildcard():
    # A callback listener on 0.0.0.0 or :: is reachable from the whole network, and
    # hands the authorization code to whoever answers first. RFC 8252 §8.3.
    for bad in ("0.0.0.0", "::", "[::]", "*"):
        assert bad not in req().redirect_uri


def test_the_authorize_url_carries_pkce_and_state():
    request = req()
    url = request.authorize_url
    assert url.startswith("https://clerk.datakinetic.com/oauth/authorize?")
    for fragment in (
        "response_type=code",
        "code_challenge_method=S256",
        f"code_challenge={request.pkce.challenge}",
        "client_id=client_abc",
    ):
        assert fragment in url


def test_openid_is_not_requested():
    # Measured: the registered application answers `invalid_scope` for `openid`. The
    # discovery document lists what the SERVER supports, not what a client is permitted.
    assert "openid" not in oauth.DEFAULT_SCOPES
    assert "openid" not in req().authorize_url


def test_offline_access_is_requested_because_without_it_there_is_no_refresh():
    assert "offline_access" in oauth.DEFAULT_SCOPES


def test_beginning_without_a_client_id_says_how_to_get_one():
    with pytest.raises(oauth.OAuthError, match="Clerk dashboard"):
        oauth.begin("", 51789)


# -------------------------------------------------------------------- the callback


def test_a_matching_state_yields_the_code():
    assert oauth.parse_callback("/callback?code=abc123&state=s1", "s1") == "abc123"


def test_a_MISMATCHED_state_is_refused():
    # The CSRF case. This is the test that matters.
    with pytest.raises(oauth.OAuthError, match="state did not match"):
        oauth.parse_callback("/callback?code=attacker_code&state=WRONG", "s1")


def test_a_MISSING_state_is_refused_rather_than_treated_as_absent_check():
    with pytest.raises(oauth.OAuthError, match="state did not match"):
        oauth.parse_callback("/callback?code=abc123", "s1")


def test_an_empty_expected_state_still_refuses_an_empty_callback_state():
    # Guards against a degenerate ''=='' passing the check.
    with pytest.raises(oauth.OAuthError, match="state did not match"):
        oauth.parse_callback("/callback?code=abc123&state=", "")


def test_the_state_is_checked_before_the_code_is_read():
    # Order matters: reading the code first would mean a mismatched callback still got
    # its code parsed and, in a careless refactor, exchanged.
    with pytest.raises(oauth.OAuthError, match="state did not match"):
        oauth.parse_callback("/callback?state=WRONG", "s1")


def test_an_error_callback_is_reported_with_its_description():
    with pytest.raises(oauth.OAuthError, match="access_denied"):
        oauth.parse_callback("/callback?error=access_denied&error_description=User+said+no", "s1")


def test_invalid_scope_points_at_the_application_not_the_server():
    # This exact error cost an hour once. The message names the cause.
    with pytest.raises(oauth.OAuthError, match="permitted a narrower set"):
        oauth.parse_callback("/callback?error=invalid_scope", "s1")


def test_a_callback_with_neither_code_nor_error_is_refused():
    with pytest.raises(oauth.OAuthError, match="no authorization code"):
        oauth.parse_callback("/callback?state=s1", "s1")


# ------------------------------------------------------------------ token response


def test_expires_in_becomes_an_absolute_expiry():
    # US-3: `auth login` never populated expires_at, so the expiry check was dead code
    # and every lapse cost a wasted 401 to discover.
    frozen = datetime(2026, 9, 10, 12, 0, tzinfo=UTC)
    tokens = oauth.parse_token_response(
        json.dumps({"access_token": "at", "expires_in": 3600}), now=lambda: frozen
    )
    assert tokens.expires_at == frozen + timedelta(seconds=3600)


def test_no_expires_in_means_NO_EXPIRY_RECORDED_not_never_expires():
    # FR-003 turns on this distinction.
    tokens = oauth.parse_token_response(json.dumps({"access_token": "at"}))
    assert tokens.expires_at is None


def test_scopes_come_back_as_a_tuple():
    tokens = oauth.parse_token_response(
        json.dumps({"access_token": "at", "scope": "email profile user:org:read"})
    )
    assert tokens.scopes == ("email", "profile", "user:org:read")


def test_a_response_without_an_access_token_is_refused():
    with pytest.raises(oauth.OAuthError, match="no access_token"):
        oauth.parse_token_response(json.dumps({"refresh_token": "rt"}))


def test_a_non_json_response_is_refused_with_a_sentence():
    with pytest.raises(oauth.OAuthError, match="did not return JSON"):
        oauth.parse_token_response("<html>502 Bad Gateway</html>")


def test_the_tokenset_never_prints_its_secrets():
    # [NOLOG]
    tokens = oauth.TokenSet(access_token="at_ABCDEFGH1234", refresh_token="rt_SECRET")
    printed = str(tokens.redacted())
    assert "at_ABCDEFGH1234" not in printed
    assert "rt_SECRET" not in printed
    assert tokens.redacted()["refresh_token"] == "set"


# --------------------------------------------------------------------- the exchange


def test_the_exchange_sends_the_verifier_and_never_a_secret():
    seen: dict = {}

    def transport(url, form, headers):
        seen.update(url=url, form=form)
        return 200, json.dumps({"access_token": "at", "expires_in": 60})

    request = req()
    oauth.exchange_code(request, "code123", transport=transport)
    assert seen["url"] == "https://clerk.datakinetic.com/oauth/token"
    assert seen["form"]["code_verifier"] == request.pkce.verifier
    assert seen["form"]["grant_type"] == "authorization_code"
    # A public client. A secret shipped inside a CLI is not a secret.
    assert "client_secret" not in seen["form"]


def test_an_invalid_grant_says_the_code_was_already_used():
    def transport(url, form, headers):
        return 400, json.dumps({"error": "invalid_grant"})

    with pytest.raises(oauth.OAuthError, match="already used"):
        oauth.exchange_code(req(), "code123", transport=transport)


def test_a_401_is_reported_as_a_rejected_credential_not_a_missing_scope():
    # 401 and 403 were once reported as one guess, which sent people to check an org id
    # when the token was simply dead.
    def transport(url, form, headers):
        return 401, "{}"

    with pytest.raises(oauth.OAuthError, match="401 — the credential was rejected"):
        oauth.exchange_code(req(), "code123", transport=transport)


def test_a_failure_never_echoes_the_response_body():
    # The body of a token-endpoint error can carry a token.
    def transport(url, form, headers):
        return 400, json.dumps({"error": "invalid_grant", "access_token": "LEAKED_TOKEN"})

    with pytest.raises(oauth.OAuthError) as caught:
        oauth.exchange_code(req(), "code123", transport=transport)
    assert "LEAKED_TOKEN" not in str(caught.value)


# ----------------------------------------------------------------- refresh + revoke


def test_refresh_sends_the_refresh_grant():
    seen: dict = {}

    def transport(url, form, headers):
        seen.update(form=form)
        return 200, json.dumps({"access_token": "at2", "expires_in": 60})

    tokens = oauth.refresh("rt_1", "client_abc", transport=transport)
    assert seen["form"]["grant_type"] == "refresh_token"
    assert tokens.access_token == "at2"


def test_refreshing_without_a_stored_token_tells_you_to_sign_in():
    with pytest.raises(oauth.OAuthError, match="sign in again"):
        oauth.refresh("", "client_abc")


def test_an_unrotated_refresh_token_reads_as_unchanged_not_revoked():
    # Clerk may or may not rotate. An empty refresh_token in the response means the
    # caller keeps the one it has — treating it as revoked would log people out.
    def transport(url, form, headers):
        return 200, json.dumps({"access_token": "at2", "expires_in": 60})

    assert oauth.refresh("rt_1", "client_abc", transport=transport).refresh_token == ""


def test_revoke_reports_whether_the_issuer_accepted_the_request():
    def ok(url, form, headers):
        return 200, ""

    def refused(url, form, headers):
        return 400, ""

    assert oauth.revoke("at", "client_abc", transport=ok) is True
    assert oauth.revoke("at", "client_abc", transport=refused) is False


def test_revoking_nothing_is_a_no_op_rather_than_a_request():
    called = False

    def transport(url, form, headers):
        nonlocal called
        called = True
        return 200, ""

    assert oauth.revoke("", "client_abc", transport=transport) is False
    assert called is False


# ------------------------------------------------- offline is not the same as refused


def test_an_unreachable_issuer_raises_OAuthUnavailable(monkeypatch):
    # The distinction decides whether a caller may carry on. dkify's whole offline story
    # — the mesh queue, the unattended telemetry flush — depends on "the network is down"
    # not being treated as "your login is over".
    #
    # The mapping lives in `_post`, so `_post` is what is exercised — with urlopen
    # monkeypatched, because a test that reaches a real host is exactly what NFR-003
    # forbids. (The first draft of this test passed the real `_post` and made a live
    # request to Clerk, which answered 401. It went green for the wrong reason.)
    def unreachable(*args, **kwargs):
        raise OSError("Network is unreachable")

    monkeypatch.setattr(oauth.urllib.request, "urlopen", unreachable)
    with pytest.raises(oauth.OAuthUnavailable, match="Could not reach"):
        oauth._post("https://clerk.datakinetic.com/oauth/token", {}, {})


def test_a_refused_grant_is_NOT_OAuthUnavailable():
    def transport(url, form, headers):
        return 400, json.dumps({"error": "invalid_grant"})

    with pytest.raises(oauth.OAuthError) as caught:
        oauth.exchange_code(req(), "code123", transport=transport)
    assert not isinstance(caught.value, oauth.OAuthUnavailable)


def test_OAuthUnavailable_is_still_caught_as_OAuthError():
    # A subclass, so every existing `except OAuthError` keeps working.
    assert issubclass(oauth.OAuthUnavailable, oauth.OAuthError)
