"""The `oauth` namespace, rotation, and refresh-before-the-call.

The two rules worth testing hardest are the ones whose failure is SILENT:

  * an unrotated refresh response must not wipe the stored refresh token — doing so is a
    logout the user never asked for, discovered one call later;
  * an unreachable issuer must not look like a logout — dkify's offline story depends on
    it, and the failure mode is a mesh queue that stops draining for no visible reason.
"""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dkify import auth, oauth


@pytest.fixture()
def store(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(path))
    for name in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_SUBJECT"):
        monkeypatch.delenv(name, raising=False)
    return path


def signed_in(store_path: Path, *, expires_in: int = 3600, refresh: str = "rt_ORIGINAL"):
    credential = auth.Credential(
        org_id="org_1", token="at_1", subject="user_1", source="oauth",
        expires_at=datetime.now(UTC) + timedelta(seconds=expires_in),
    )
    auth.save_oauth(
        credential,
        auth.OAuthState(refresh_token=refresh, client_id="cid", issuer="https://issuer.test",
                        scopes=("email", "offline_access")),
    )
    return credential


# ------------------------------------------------------------------- the namespace


def test_the_oauth_namespace_round_trips(store):
    signed_in(store)
    state = auth.oauth_state()
    assert state is not None
    assert state.refresh_token == "rt_ORIGINAL"
    assert state.scopes == ("email", "offline_access")


def test_oauth_state_has_no_environment_channel(store, monkeypatch):
    # The structural guarantee: DK_API_TOKEN can reach `load()`, and must never be able
    # to make a CI credential look like it carries a refresh token.
    monkeypatch.setenv("DK_API_TOKEN", "at_from_env")
    monkeypatch.setenv("DK_ORG_ID", "org_env")
    assert auth.oauth_state() is None
    assert auth.load().source == "env"  # type: ignore[union-attr]


def test_the_state_never_prints_the_refresh_token(store):
    state = auth.OAuthState(refresh_token="rt_SECRET", client_id="cid")
    assert "rt_SECRET" not in str(state.redacted())
    assert state.redacted()["refresh_token"] == "set"


def test_a_missing_namespace_reads_as_none_rather_than_raising(store):
    auth.save(auth.Credential(org_id="org_1", token="ak_1"))
    assert auth.oauth_state() is None


def test_save_oauth_keeps_the_file_owner_only(store):
    signed_in(store)
    assert stat.S_IMODE(store.stat().st_mode) == 0o600


def test_save_oauth_narrows_a_pre_existing_0644_file(store):
    store.write_text("{}")
    os.chmod(store, 0o644)
    signed_in(store)
    assert stat.S_IMODE(store.stat().st_mode) == 0o600


# ------------------------------------------------------------------------- source


def test_source_round_trips_now_that_save_persists_it(store):
    # `save()` wrote six keys and dropped `source`, so `load()` hardcoded "profile" and
    # FR-003's "a stored credential MUST record its source" was not actually met.
    auth.save(auth.Credential(org_id="org_1", token="ak_1", source="api-key"))
    assert auth.load().source == "api-key"  # type: ignore[union-attr]


def test_an_old_file_without_source_still_reads(store):
    import json
    store.write_text(json.dumps(
        {"version": 1, "profiles": {"default": {"org_id": "o", "token": "t"}}}))
    assert auth.load().source == "profile"  # type: ignore[union-attr]


# ------------------------------------------------------------------------ rotation


def test_an_unrotated_refresh_keeps_the_stored_token(store):
    # THE rule. An empty refresh_token means UNCHANGED, never revoked. A dict.update()
    # here would overwrite a live token with "" — a silent logout on the next call.
    signed_in(store)
    auth.record_refresh(oauth.TokenSet(access_token="at_2", refresh_token="", expires_at=None))
    assert auth.oauth_state().refresh_token == "rt_ORIGINAL"  # type: ignore[union-attr]
    assert auth.load().token == "at_2"  # type: ignore[union-attr]


def test_a_rotated_refresh_replaces_the_stored_token(store):
    signed_in(store)
    auth.record_refresh(oauth.TokenSet(access_token="at_2", refresh_token="rt_NEW"))
    assert auth.oauth_state().refresh_token == "rt_NEW"  # type: ignore[union-attr]


def test_a_refresh_preserves_the_org_and_subject(store):
    signed_in(store)
    auth.record_refresh(oauth.TokenSet(access_token="at_2"))
    credential = auth.load()
    assert (credential.org_id, credential.subject) == ("org_1", "user_1")  # type: ignore[union-attr]
    assert credential.source == "oauth"  # type: ignore[union-attr]


# ------------------------------------------------------------- active_credential


def test_a_credential_far_from_expiry_is_not_refreshed(store, monkeypatch):
    signed_in(store, expires_in=3600)
    monkeypatch.setattr(oauth, "refresh", _never)
    assert auth.active_credential().token == "at_1"  # type: ignore[union-attr]


def test_a_credential_inside_the_skew_is_refreshed_before_the_call(store, monkeypatch):
    signed_in(store, expires_in=30)  # inside REFRESH_SKEW_SECONDS
    monkeypatch.setattr(oauth, "refresh", lambda *a, **k: oauth.TokenSet(
        access_token="at_REFRESHED", refresh_token="", expires_at=datetime.now(UTC) + timedelta(hours=1)))
    assert auth.active_credential().token == "at_REFRESHED"  # type: ignore[union-attr]


def test_an_already_expired_credential_is_refreshed(store, monkeypatch):
    signed_in(store, expires_in=-10)
    monkeypatch.setattr(oauth, "refresh", lambda *a, **k: oauth.TokenSet(access_token="at_R"))
    assert auth.active_credential().token == "at_R"  # type: ignore[union-attr]


def test_a_credential_with_no_expiry_is_never_refreshed(store, monkeypatch):
    auth.save(auth.Credential(org_id="org_1", token="ak_1", source="api-key"))
    monkeypatch.setattr(oauth, "refresh", _never)
    assert auth.active_credential().token == "ak_1"  # type: ignore[union-attr]


def test_an_env_credential_is_never_refreshed(store, monkeypatch):
    """CI owns its own token lifecycle — dkify must not renew or rewrite it.

    `load()`'s env branch does not set `expires_at` today, so a plain
    `DK_API_TOKEN` test passes through the `expires_at is None` check and never reaches
    the `source == "env"` guard at all: mutation-testing showed that removing the guard
    broke nothing. That made the test a decoration.

    So the credential is injected WITH an expiry inside the skew, which is the only way
    to put the guard on the actual path. The guard is defence for exactly that future —
    the day the env branch learns to carry an expiry, this stops it rewriting a token CI
    put in the environment.
    """
    # Refresh material MUST exist, or the function returns early for a different reason
    # and the guard is still off the path. Both conditions are needed to test it.
    signed_in(store, expires_in=3600)
    monkeypatch.setattr(
        auth, "load",
        lambda profile="default": auth.Credential(
            org_id="org_env", token="at_env", source="env",
            expires_at=datetime.now(UTC) + timedelta(seconds=5),
        ),
    )
    monkeypatch.setattr(oauth, "refresh", _never)
    credential = auth.active_credential()
    assert credential.source == "env"  # type: ignore[union-attr]
    assert credential.token == "at_env"  # type: ignore[union-attr]


def test_no_stored_refresh_token_means_no_refresh_attempt(store, monkeypatch):
    signed_in(store, expires_in=10, refresh="")
    monkeypatch.setattr(oauth, "refresh", _never)
    assert auth.active_credential().token == "at_1"  # type: ignore[union-attr]


def test_an_unreachable_issuer_keeps_the_stale_token_because_offline_is_not_a_logout(
    store, monkeypatch
):
    signed_in(store, expires_in=10)

    def unreachable(*_a, **_k):
        raise oauth.OAuthUnavailable("Could not reach issuer.test")

    monkeypatch.setattr(oauth, "refresh", unreachable)
    assert auth.active_credential().token == "at_1"  # type: ignore[union-attr]
    assert auth.oauth_state().refresh_token == "rt_ORIGINAL"  # type: ignore[union-attr]


def test_a_REFUSED_refresh_is_allowed_out_because_that_login_is_over(store, monkeypatch):
    signed_in(store, expires_in=10)

    def refused(*_a, **_k):
        raise oauth.OAuthError("invalid_grant")

    monkeypatch.setattr(oauth, "refresh", refused)
    with pytest.raises(oauth.OAuthError):
        auth.active_credential()


def _never(*_a, **_k):
    raise AssertionError("refresh must not have been attempted")


# -------------------------------------------------------------------------- forget


def test_forget_removes_the_refresh_token_too(store):
    # A logout that left the refresh token behind would not have logged anything out —
    # it outlives the access token.
    signed_in(store)
    assert auth.forget() is True
    assert auth.load() is None
    assert auth.oauth_state() is None


def test_forget_is_true_when_only_an_oauth_entry_remains(store):
    signed_in(store)
    auth.save(auth.Credential(org_id="o", token="t"), profile="other")
    assert auth.forget("default") is True


def test_forget_of_an_unknown_profile_is_false(store):
    signed_in(store)
    assert auth.forget("nope") is False
