"""TypeScript dk-cli 0.1.x credentials, distinct from tumeke-tools scaffolds. [NOLOG]"""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime, date
from pathlib import Path

import yaml

from dkify import auth
from dkify.credential_store import CredentialStoreError

LEGACY_API = "https://dk.datakinetic.com"
SOURCE_REVISION = "8b2585d9bbcc70c6c66b81137c4245333fc60181"


def migrate_typescript(source: Path, *, org_id: str, profile: str = "legacy-dk-cli", dry_run: bool = False) -> dict:
    """Preserve all legacy auth/Doppler/settings; never reinterpret its platform token as Clerk OAuth."""
    if not org_id.strip() or not profile.strip():
        raise CredentialStoreError("Migration needs an explicit organization ID and destination profile")
    try:
        raw = source.read_bytes()
        config = yaml.safe_load(raw)
    except (OSError, ValueError, yaml.YAMLError):
        raise CredentialStoreError("Legacy TypeScript config could not be read") from None
    if not isinstance(config, dict) or not isinstance(config.get("auth"), dict):
        raise CredentialStoreError("This is not a TypeScript dk-cli credential config; Python projects use dkify migrate --from tumeke-tools")
    # YAML timestamps are typed by safe_load; preserve their value in the JSON store.
    def json_value(value):
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise CredentialStoreError("Legacy settings must have string keys")
            return {key: json_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [json_value(item) for item in value]
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        raise CredentialStoreError("Legacy config contains an unsupported setting value")
    config = json_value(config)
    legacy_auth = config["auth"]
    selected = legacy_auth.get("api_key") or legacy_auth.get("token")
    if not isinstance(selected, str) or not selected:
        raise CredentialStoreError("Legacy config has no usable auth.api_key or auth.token")
    endpoint = auth.normalize_api_base(str(config.get("api_url") or LEGACY_API))
    digest = hashlib.sha256(raw).hexdigest()
    data = auth._read_file()
    existing = (data.get("profiles") or {}).get(profile)
    imported = (((data.get("legacy") or {}).get("typescript-dk-cli") or {}).get(profile) or {})
    expiry = None
    if legacy_auth.get("expires_at"):
        try:
            expiry = datetime.fromisoformat(str(legacy_auth["expires_at"]).replace("Z", "+00:00"))
            expiry = expiry if expiry.tzinfo else expiry.replace(tzinfo=UTC)
        except ValueError:
            raise CredentialStoreError("Legacy expiry is invalid; fix the source before migration") from None
    result = {"state": "preview" if dry_run else "migrated", "profile": profile, "api_base": endpoint,
              "org_id": org_id, "doppler": "preserved" if config.get("doppler_token") else "absent",
              "credential_kind": "legacy-platform-api-key" if legacy_auth.get("api_key") else "legacy-platform-token"}
    credential = auth.Credential(org_id=org_id, token=selected, api_base=endpoint,
                                 subject=str(legacy_auth.get("user") or ""), expires_at=expiry,
                                 label="Imported TypeScript dk-cli", source=result["credential_kind"])
    expected_profile = auth._profile_entry(credential)
    if existing:
        if (existing == expected_profile and imported.get("source_sha256") == digest
                and all(key in imported and imported[key] == value for key, value in config.items())):
            return {**result, "state": "already-present"}
        raise CredentialStoreError("Destination profile already exists with different binding or material; choose another profile")
    if dry_run:
        return result
    data.setdefault("version", 2)
    data.setdefault("profiles", {})[profile] = expected_profile
    # Keep BOTH token kinds, refresh material, Doppler and all unknown settings. The
    # platform refresh token has no route into the Clerk OAuth namespace.
    data.setdefault("legacy", {}).setdefault("typescript-dk-cli", {})[profile] = {
        **config, "source_sha256": digest, "source_path": str(source.resolve()), "source_revision": SOURCE_REVISION,
    }
    auth._write_store(data)
    result["storage"] = auth.storage_provenance()["kind"]
    return result
