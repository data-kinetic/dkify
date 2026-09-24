"""Actual broker shapes, secure persistence, narrow scope and uncertain acknowledgements. [NOLOG]"""
from datetime import UTC, datetime, timedelta
import json
import stat
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from dkify import auth, credential_broker as broker
from dkify.cli import app
from dkify.credential_store import CredentialStoreError

ORG = "org_one"
BASE = "https://carbon.test"
BINDING = dict(profile="one", org_id=ORG, api_base=BASE)
REPOSITORY = str(uuid4())
GRANT = str(uuid4())
SECRET = "GITHUB_GRANT_SECRET"


def grant():
    return {"schema": "carbon.github-grant.v1", "grantId": GRANT, "repositoryId": REPOSITORY,
            "token": SECRET, "permissions": {"contents": "read", "metadata": "read"},
            "issuedBy": "user_one", "expiresAt": (datetime.now(UTC) + timedelta(minutes=60)).isoformat()}


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(path))
    for key in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_PROFILE", "DK_CREDENTIAL_STORE"):
        monkeypatch.delenv(key, raising=False)
    auth.save(auth.Credential(org_id=ORG, api_base=BASE, token="CARBON_SECRET"), "one")
    return path


def issue(monkeypatch, response=None):
    monkeypatch.setattr(broker, "_call", lambda *a, **k: response if response is not None else grant())
    return broker.issue(repository_id=REPOSITORY, permissions={"contents": "read"}, **BINDING)


def test_issue_stores_common_secure_file_and_returns_only_nonsecret_evidence(store, monkeypatch):
    result = issue(monkeypatch)
    assert SECRET not in json.dumps(result)
    assert result["binding"] == BINDING and result["state"] == "issued"
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert auth.load("one").token == "CARBON_SECRET"
    assert broker.token(GRANT, **BINDING) == SECRET


@pytest.mark.parametrize(
    "field,value",
    [
        ("grantId", "bad"), ("repositoryId", str(uuid4())), ("schema", "wrong"),
        ("permissions", {"metadata": "read", "contents": "write"}),
        ("permissions", {"metadata": "read", "contents": "read", "administration": "write"}),
        ("expiresAt", (datetime.now(UTC) + timedelta(days=1)).isoformat()),
        ("expiresAt", "2026-01-01T00:00:00"), ("expiresAt", "not a date"), ("token", ""),
    ],
    # Explicit ids: `repositoryId` and the first `expiresAt` case are generated at import
    # time (uuid4() / datetime.now()), which pytest's default id-from-value would bake a
    # fresh, different string into each xdist worker's collected test IDs — and a worker
    # whose test IDs don't match the reference worker's is an immediate collection error
    # ("Different tests were collected"), not a flaky test.
    ids=[
        "grantId-bad", "repositoryId-random", "schema-wrong",
        "permissions-contents-write", "permissions-administration-write",
        "expiresAt-future", "expiresAt-2026-01-01", "expiresAt-not-a-date", "token-empty",
    ],
)
def test_issue_rejects_wider_or_wrong_grant_without_storing_it(store, monkeypatch, field, value):
    body = {**grant(), field: value}
    with pytest.raises(broker.BrokerError):
        issue(monkeypatch, body)
    assert SECRET not in store.read_text()


def test_uncertain_revoke_retains_token_then_accepts_matching_receipt(store, monkeypatch):
    issue(monkeypatch)
    monkeypatch.setattr(broker, "_call", lambda *a, **k: {"grantId": str(uuid4()), "revoked": True, "replayed": False})
    with pytest.raises(broker.BrokerError, match="retained"):
        broker.revoke(GRANT, **BINDING)
    assert broker.token(GRANT, **BINDING) == SECRET
    monkeypatch.setattr(broker, "_call", lambda *a, **k: {"grantId": GRANT, "revoked": True, "replayed": False})
    assert broker.revoke(GRANT, **BINDING)["revoked"] is True
    assert SECRET not in store.read_text()
    with pytest.raises(broker.BrokerError, match="expired or revoked"):
        broker.token(GRANT, **BINDING)
    assert broker.revoke(GRANT, **BINDING)["replayed"] is True


def test_profile_change_or_other_binding_cannot_release_old_token(store, monkeypatch):
    issue(monkeypatch)
    auth.save(auth.Credential(org_id="org_other", api_base=BASE, token="OTHER"), "one")
    with pytest.raises(CredentialStoreError, match="does not match"):
        broker.token(GRANT, **BINDING)
    with pytest.raises(CredentialStoreError, match="No GitHub grant bound"):
        broker.token(GRANT, **{**BINDING, "org_id": "org_other"})


def test_store_failure_attempts_immediate_revoke_without_leaking_token(store, monkeypatch):
    calls = []
    def call(binding, method, path="", body=None):
        calls.append((path, body))
        return {"grantId": GRANT, "revoked": True, "replayed": False} if path else grant()
    monkeypatch.setattr(broker, "_call", call)
    monkeypatch.setattr(broker, "_save", lambda _: (_ for _ in ()).throw(CredentialStoreError("locked")))
    with pytest.raises(broker.BrokerError, match="grant was revoked") as error:
        broker.issue(repository_id=REPOSITORY, permissions={"contents": "read"}, **BINDING)
    assert calls[1] == (f"/{GRANT}/revoke", {"token": SECRET})
    assert SECRET not in str(error.value) and SECRET not in store.read_text()


def test_inspect_checks_scope_and_preserves_local_revocation(store, monkeypatch):
    original = grant()
    issue(monkeypatch, original)
    body = {**original, "state": "issued", "issuedAt": datetime.now(UTC).isoformat()}
    body.pop("token")
    monkeypatch.setattr(broker, "_call", lambda *a, **k: body)
    assert "not a live token probe" in broker.inspect(GRANT, **BINDING)["evidence"]
    body["repositoryId"] = str(uuid4())
    with pytest.raises(broker.BrokerError, match="does not match"):
        broker.inspect(GRANT, **BINDING)
    assert broker.token(GRANT, **BINDING) == SECRET


def test_real_request_has_destination_binding_user_agent_and_no_redirects(store, monkeypatch):
    captured = []
    class Response:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size): return json.dumps(grant()).encode()
    class Opener:
        def open(self, request, timeout):
            captured.append(request)
            return Response()
    monkeypatch.setattr(broker.urllib.request, "build_opener", lambda handler: Opener())
    broker.issue(repository_id=REPOSITORY, permissions={"contents": "read"}, **BINDING)
    request = captured[0]
    assert request.full_url == BASE + "/orgs/org_one/credentials/github"
    assert request.get_header("Authorization") == "Bearer CARBON_SECRET"
    assert request.get_header("User-agent").startswith("dkify/")
    assert json.loads(request.data) == {"repositoryId": REPOSITORY, "permissions": {"contents": "read"}}
    auth.save(auth.Credential(org_id="org_other", api_base=BASE, token="OTHER"), "one")
    with pytest.raises(CredentialStoreError):
        broker.issue(repository_id=REPOSITORY, permissions={"contents": "read"}, **BINDING)
    assert len(captured) == 1


def test_cli_issue_is_nonsecret_and_explicit_token_handoff_is_narrow(store, monkeypatch):
    monkeypatch.setattr(broker, "_call", lambda *a, **k: grant())
    args = ["--org", ORG, "--profile", "one", "--api-base", BASE]
    result = CliRunner().invoke(app, ["auth", "github", "issue", "--repository", REPOSITORY, *args])
    assert result.exit_code == 0, result.output
    assert SECRET not in result.output and json.loads(result.output)["grantId"] == GRANT
    output = CliRunner().invoke(app, ["auth", "github", "token", GRANT, *args])
    assert output.exit_code == 0, output.output
    assert output.output == SECRET + "\n"


def test_logout_removes_old_admin_grant_before_another_actor_reuses_profile(store, monkeypatch):
    issue(monkeypatch)
    assert auth.forget("one") is True
    data = json.loads(store.read_text())
    saved = next(iter(data["broker"]["github"].values()))
    assert "token" not in saved and saved["revocationStatus"] == "unconfirmed"
    assert saved["issuedBy"] == "user_one" and saved["expiresAt"]
    auth.save(auth.Credential(org_id=ORG, api_base=BASE, token="MEMBER_SECRET", subject="other-user"), "one")
    with pytest.raises(broker.BrokerError):
        broker.token(GRANT, **BINDING)
    assert SECRET not in store.read_text()


def test_actor_binding_refuses_profile_replacement_without_logout(store, monkeypatch):
    auth.save(auth.Credential(org_id=ORG, api_base=BASE, token="ADMIN_OAUTH", subject="admin", source="oauth"), "one")
    issue(monkeypatch)
    # An ordinary refresh for the same verified OAuth subject keeps the grant usable.
    auth.save(auth.Credential(org_id=ORG, api_base=BASE, token="REFRESHED_OAUTH", subject="admin", source="oauth"), "one")
    assert broker.token(GRANT, **BINDING) == SECRET
    auth.save(auth.Credential(org_id=ORG, api_base=BASE, token="MEMBER_OAUTH", subject="member", source="oauth"), "one")
    with pytest.raises(broker.BrokerError, match="another issuing"):
        broker.token(GRANT, **BINDING)


def test_logout_revoke_precedes_oauth_and_uncertain_broker_grant_cannot_resurrect(store, monkeypatch):
    from dkify import oauth
    auth.save_oauth(auth.Credential(org_id=ORG, api_base=BASE, token="ACCESS", subject="admin", source="oauth"),
                    auth.OAuthState(refresh_token="REFRESH"), "one")
    issue(monkeypatch)
    calls = []
    def failed_broker(*a, **kw):
        calls.append("broker")
        raise broker.BrokerError("offline")
    monkeypatch.setattr(broker, "_call", failed_broker)
    monkeypatch.setattr(oauth, "revoke", lambda value, *a, **kw: calls.append(value) or True)
    result = CliRunner().invoke(app, ["auth", "logout", "--profile", "one"])
    assert result.exit_code == 0, result.output
    assert calls == ["broker", "REFRESH", "ACCESS"]
    assert "GitHub grant revocation(s) unconfirmed" in result.output
    assert auth.load("one") is None and auth.oauth_state("one") is None
    assert SECRET not in store.read_text()
    auth.save(auth.Credential(org_id=ORG, api_base=BASE, token="ACCESS", subject="admin", source="oauth"), "one")
    with pytest.raises(broker.BrokerError, match="expired or revoked"):
        broker.token(GRANT, **BINDING)


def test_no_revoke_logout_still_purges_broker_token_and_preserves_other_profiles(store, monkeypatch):
    issue(monkeypatch)
    auth.save(auth.Credential(org_id="org_other", api_base=BASE, token="OTHER"), "two")
    monkeypatch.setattr(broker, "_call", lambda *a, **kw: pytest.fail("no-revoke sent request"))
    result = CliRunner().invoke(app, ["auth", "logout", "--profile", "one", "--no-revoke"])
    assert result.exit_code == 0, result.output
    assert SECRET not in store.read_text() and auth.load("two").token == "OTHER"
