"""Credential provenance and secure fallbacks. [NOLOG]"""
import stat

import pytest
from typer.testing import CliRunner

from dkify import auth
from dkify.cli import app
from dkify.credential_store import CredentialStoreError


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(path))
    for key in ("DK_API_TOKEN", "DK_API_BASE", "DK_ORG_ID", "DK_PROFILE", "DK_CREDENTIAL_STORE"):
        monkeypatch.delenv(key, raising=False)
    return path


class MemoryKeyring:
    def __init__(self): self.entries = {}
    def set_password(self, service, account, secret): self.entries[(service, account)] = secret
    def get_password(self, service, account): return self.entries.get((service, account))
    def delete_password(self, service, account): self.entries.pop((service, account), None)


def test_keyring_keeps_access_and_refresh_material_out_of_file_and_logout_clears_both(store, monkeypatch):
    backend = MemoryKeyring()
    monkeypatch.setenv("DK_CREDENTIAL_STORE", "auto")
    monkeypatch.setattr("dkify.credential_store._keyring", lambda: backend)
    auth.save_oauth(auth.Credential(org_id="org_one", token="ACCESS_SECRET", source="oauth"),
                    auth.OAuthState(refresh_token="REFRESH_SECRET"))
    assert "ACCESS_SECRET" not in store.read_text() and "REFRESH_SECRET" not in store.read_text()
    assert auth.load().token == "ACCESS_SECRET" and auth.load().storage == "keyring"
    assert auth.oauth_state().refresh_token == "REFRESH_SECRET"
    assert auth.forget()
    assert auth.load() is None and auth.oauth_state() is None
    assert "SECRET" not in str(backend.entries)


def test_missing_keyring_falls_back_explicitly_without_weak_permissions(store, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIAL_STORE", "auto")
    monkeypatch.setattr("dkify.credential_store._keyring", lambda: None)
    store.write_text("{}")
    store.chmod(0o644)
    auth.save(auth.Credential(org_id="org_one", token="secret"))
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert auth.storage_provenance()["kind"] == "file"
    assert "fallback" in auth.storage_provenance()["reason"]


def test_locked_keyring_never_looks_like_empty_store_or_resurrects_file_credentials(store, monkeypatch):
    backend = MemoryKeyring()
    monkeypatch.setenv("DK_CREDENTIAL_STORE", "keyring")
    monkeypatch.setattr("dkify.credential_store._keyring", lambda: backend)
    auth.save(auth.Credential(org_id="org_one", token="secret"))
    original = store.read_bytes()
    monkeypatch.setattr("dkify.credential_store._keyring", lambda: None)
    with pytest.raises(CredentialStoreError, match="unavailable"):
        auth.load()
    with pytest.raises(CredentialStoreError):
        auth.save(auth.Credential(org_id="org_two", token="another"))
    assert store.read_bytes() == original


def test_malformed_existing_store_is_not_overwritten(store):
    store.write_text("{broken")
    with pytest.raises(CredentialStoreError):
        auth.save(auth.Credential(org_id="org_one", token="new"))
    assert store.read_text() == "{broken"


def test_explicit_profile_does_not_inherit_another_environment_profile(store, monkeypatch):
    auth.save(auth.Credential(org_id="org_two", token="stored", api_base="https://two.test"), "two")
    monkeypatch.setenv("DK_API_TOKEN", "default-env")
    monkeypatch.setenv("DK_ORG_ID", "org_one")
    assert auth.load().token == "default-env"
    assert auth.load("two").token == "stored"
    assert auth.bound_credential(profile="two", org_id="org_two", api_base="https://two.test").token == "stored"
    with pytest.raises(CredentialStoreError, match="does not match"):
        auth.bound_credential(profile="two", org_id="org_one", api_base="https://two.test")


def test_profile_binding_supplies_omitted_control_plane_destination(store):
    auth.save(
        auth.Credential(
            org_id="org_one", token="stored", api_base="https://carbon.example.test"
        )
    )

    credential = auth.bound_credential(profile="default")

    assert credential.org_id == "org_one"
    assert credential.api_base == "https://carbon.example.test"
    with pytest.raises(CredentialStoreError, match="does not match"):
        auth.bound_credential(profile="default", org_id="org_other")
    with pytest.raises(CredentialStoreError, match="does not match"):
        auth.bound_credential(profile="default", api_base="https://other.example.test")


def test_status_is_local_and_reports_storage_provenance(store, monkeypatch):
    auth.save(auth.Credential(org_id="org_one", token="secret"))
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: pytest.fail("local status made a network call"))
    result = CliRunner().invoke(app, ["auth", "status"])
    assert result.exit_code == 0 and "storage" in result.output and "file" in result.output
    assert "secret" not in result.output


def test_bad_storage_marker_and_unsafe_destination_are_rejected(store):
    store.write_text('{"storage": "keyring"}')
    with pytest.raises(CredentialStoreError):
        auth.load()
    store.write_text('{}')
    with pytest.raises(CredentialStoreError, match="destination"):
        auth.save(auth.Credential(org_id="org", token="secret", api_base="https://user:password@example.test"))
    assert store.read_text() == '{}'


def test_login_rejects_url_credentials_before_any_probe(store, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("unsafe destination reached network"))
    result = CliRunner().invoke(app, ["auth", "login", "--org", "org_one", "--api-base", "https://user:password@example.test", "--token", "secret"])
    assert result.exit_code == 1 and "destination" in result.output
    assert "password" not in result.output and "secret" not in result.output
    assert not store.exists()
