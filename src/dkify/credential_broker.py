"""Short-lived Carbon GitHub grants in the common credential store. [NOLOG]"""
from __future__ import annotations

from datetime import UTC, datetime
import json
import hashlib
from urllib.parse import quote
import urllib.error
import urllib.request
from uuid import UUID

from dkify import auth, __version__
from dkify.credential_store import CredentialStoreError
from dkify.run_sync import content_hash


class BrokerError(CredentialStoreError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _uuid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise BrokerError("Broker grant and repository identities must be UUIDs") from None


def _expiry(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError()
        return parsed
    except (ValueError, TypeError, AttributeError):
        raise BrokerError("Broker response has no valid expiry") from None


def _binding(profile, org_id, api_base):
    return {"profile": profile, "org_id": org_id, "api_base": auth.normalize_api_base(api_base)}


def _call(binding, method, path="", body=None):
    credential = auth.bound_credential(**binding)
    request = urllib.request.Request(
        f"{binding['api_base']}/orgs/{quote(binding['org_id'], safe='')}/credentials/github{path}",
        method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"User-Agent": f"dkify/{__version__}", "Content-Type": "application/json", "Accept": "application/json"})
    request.add_unredirected_header("Authorization", "Bearer " + credential.token)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=10) as response:
            if response.status not in (200, 201):
                raise BrokerError("Broker operation was not acknowledged")
            raw = response.read(64_001)
            if len(raw) > 64_000:
                raise BrokerError("Broker response exceeds the supported size")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise BrokerError(f"Broker operation refused (HTTP {exc.code}); no credential state was changed") from None
    except (OSError, ValueError):
        raise BrokerError("Broker acknowledgement is unavailable; remote outcome is unconfirmed") from None


def _permissions(value):
    if (not isinstance(value, dict) or value.get("contents") not in ("read", "write")
            or set(value) - {"contents", "pull_requests"}
            or ("pull_requests" in value and value["pull_requests"] not in ("read", "write"))):
        raise BrokerError("Request contents and optional pull_requests with read or write access")
    return {"metadata": "read", **value}


def _actor_binding(credential):
    # OAuth subjects come from the verified userinfo response. API keys and env
    # overrides have no verified local subject, so changing their token is a new identity.
    if credential.source == "oauth" and credential.subject:
        return {"subject": credential.subject}
    return {"credential_sha256": hashlib.sha256(credential.token.encode()).hexdigest()}


def _assert_actor(record, binding):
    credential = auth.bound_credential(**binding)
    expected = record.get("credentialActor")
    if expected is None:
        # Legacy grants may be retained for audit/revocation, but are not silently
        # handed to a different login when there is no immutable issuing identity.
        raise BrokerError("GitHub grant has no issuing credential binding; request a new grant")
    if expected != _actor_binding(credential):
        raise BrokerError("GitHub grant belongs to another issuing credential or actor")
    return credential


def remove_profile_tokens(data, profile):
    """Drop usable broker tokens on logout while keeping uncertain provider evidence."""
    removed = 0
    for record in ((data.get("broker") or {}).get("github") or {}).values():
        if isinstance(record, dict) and (record.get("binding") or {}).get("profile") == profile and "token" in record:
            record.pop("token")
            record["localTokenRemovedAt"] = datetime.now(UTC).isoformat()
            record["revocationStatus"] = "confirmed" if record.get("state") == "revoked" else "unconfirmed"
            removed += 1
    return removed


def revoke_profile(profile):
    """Best effort before OAuth logout; failed revocations stay visible after local purge."""
    records = ((auth._read_file().get("broker") or {}).get("github") or {}).values()
    report = {"revoked": 0, "unconfirmed": 0}
    for record in list(records):
        if not isinstance(record, dict) or (record.get("binding") or {}).get("profile") != profile or not record.get("token"):
            continue
        try:
            revoke(record["grantId"], **record["binding"])
            report["revoked"] += 1
        except (CredentialStoreError, KeyError, ValueError, OSError):
            report["unconfirmed"] += 1
    return report


def _safe(record):
    return {key: value for key, value in record.items() if key != "token"}


def _load(grant_id, binding):
    key = content_hash([binding, _uuid(grant_id)])
    data = auth._read_file()
    record = data.get("broker", {}).get("github", {}).get(key)
    if not isinstance(record, dict) or record.get("binding") != binding or record.get("grantId") != grant_id:
        raise BrokerError("No GitHub grant bound to this profile, organization and destination")
    return data, key, record


def _save(record):
    data = auth._read_file()
    key = content_hash([record["binding"], record["grantId"]])
    data.setdefault("broker", {}).setdefault("github", {})[key] = record
    auth._write_store(data)


def issue(*, repository_id, permissions, profile="default", org_id, api_base=auth.DEFAULT_API_BASE):
    """Issue once; lost responses are uncertain, never queued or automatically retried."""
    binding = _binding(profile, org_id, api_base)
    repository_id, expected = _uuid(repository_id), _permissions(permissions)
    issuer = _actor_binding(auth.bound_credential(**binding))
    body = _call(binding, "POST", body={"repositoryId": repository_id, "permissions": permissions})
    if not isinstance(body, dict):
        raise BrokerError("Broker response is not a grant; issuance remains unconfirmed")
    grant_id = _uuid(body.get("grantId"))
    expiry = _expiry(body.get("expiresAt"))
    remaining = (expiry - datetime.now(UTC)).total_seconds()
    if (body.get("schema") != "carbon.github-grant.v1" or body.get("repositoryId") != repository_id
            or body.get("permissions") != expected or not 0 < remaining <= 65 * 60
            or not isinstance(body.get("token"), str) or not 1 <= len(body["token"]) <= 1000
            or not isinstance(body.get("issuedBy"), str) or not body["issuedBy"]):
        raise BrokerError("Broker grant does not match the requested repository, scope or expiry")
    record = {"schema": body["schema"], "grantId": grant_id, "binding": binding,
              "repositoryId": repository_id, "permissions": expected, "expiresAt": expiry.isoformat(),
              "issuedBy": body["issuedBy"], "credentialActor": issuer, "token": body["token"], "state": "issued"}
    try:
        _save(record)
    except (CredentialStoreError, OSError):
        try:
            result = _call(binding, "POST", f"/{grant_id}/revoke", {"token": body["token"]})
            confirmed = isinstance(result, dict) and result.get("grantId") == grant_id and result.get("revoked") is True
        except CredentialStoreError:
            confirmed = False
        suffix = "The grant was revoked." if confirmed else "Revocation is unconfirmed; provider expiry remains authoritative."
        raise BrokerError("The common credential store rejected the grant. " + suffix) from None
    return _safe(record)


def inspect(grant_id, *, profile="default", org_id, api_base=auth.DEFAULT_API_BASE):
    binding = _binding(profile, org_id, api_base)
    data, key, record = _load(_uuid(grant_id), binding)
    body = _call(binding, "GET", "/" + record["grantId"])
    if (not isinstance(body, dict) or body.get("schema") != "carbon.github-grant.v1"
            or body.get("grantId") != record["grantId"] or body.get("repositoryId") != record["repositoryId"]
            or body.get("permissions") != record["permissions"] or body.get("issuedBy") != record["issuedBy"]
            or body.get("state") not in ("issued", "expired", "revoked")
            or _expiry(body.get("expiresAt")) != _expiry(record["expiresAt"])):
        raise BrokerError("Broker status does not match the saved grant")
    state = body["state"]
    if record["state"] == "revoked" and state != "revoked":
        raise BrokerError("Broker status conflicts with confirmed revocation")
    record["state"] = state
    if state in ("expired", "revoked"):
        record.pop("token", None)
    data["broker"]["github"][key] = record
    auth._write_store(data)
    return {**_safe(record), "evidence": "broker audit and provider expiry; not a live token probe"}


def token(grant_id, *, profile="default", org_id, api_base=auth.DEFAULT_API_BASE):
    binding = _binding(profile, org_id, api_base)
    _, _, record = _load(_uuid(grant_id), binding)
    # A reusable profile name and organization are not an actor identity.
    _assert_actor(record, binding)
    if record["state"] != "issued" or _expiry(record["expiresAt"]) <= datetime.now(UTC) or not record.get("token"):
        raise BrokerError("GitHub grant is expired or revoked; request a new grant")
    return record["token"]


def revoke(grant_id, *, profile="default", org_id, api_base=auth.DEFAULT_API_BASE):
    binding = _binding(profile, org_id, api_base)
    data, key, record = _load(_uuid(grant_id), binding)
    auth.bound_credential(**binding)
    if record["state"] == "revoked":
        return {"grantId": record["grantId"], "revoked": True, "replayed": True}
    if not record.get("token"):
        raise BrokerError("Original grant token is unavailable; provider expiry is the remaining revocation boundary")
    body = _call(binding, "POST", "/" + record["grantId"] + "/revoke", {"token": record["token"]})
    if (not isinstance(body, dict) or body.get("grantId") != record["grantId"]
            or body.get("revoked") is not True or type(body.get("replayed")) is not bool):
        raise BrokerError("Broker revocation has no matching acknowledgement; token was retained for retry")
    record.pop("token", None)
    record["state"] = "revoked"
    data["broker"]["github"][key] = record
    auth._write_store(data)
    return {"grantId": record["grantId"], "revoked": True, "replayed": body["replayed"]}
