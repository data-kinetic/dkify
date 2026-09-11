"""Local OS keyring with an explicit secure-file fallback. No platform dependency. [NOLOG]"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

SERVICE = "dkify.credentials"


class CredentialStoreError(RuntimeError):
    """Credential material cannot be read safely; never treat it as an empty store."""


def _keyring():
    try:
        import keyring
        backend = keyring.get_keyring()
        if backend.priority <= 0 or any(part in type(backend).__module__ for part in (".fail", ".null", "keyrings.alt.file")):
            return None
        return keyring
    except Exception:
        return None


def _document(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            raise ValueError()
        marker = data.get("storage")
        if marker is not None and (not isinstance(marker, dict) or marker.get("kind") not in ("file", "keyring")):
            raise ValueError()
        if isinstance(marker, dict) and marker.get("kind") == "keyring" and not isinstance(marker.get("account"), str):
            raise ValueError()
        return data
    except (OSError, ValueError):
        raise CredentialStoreError("Credential store is unreadable; existing material was retained") from None


def read(path: Path) -> dict:
    document = _document(path)
    marker = document.get("storage") or {}
    if marker.get("kind") != "keyring":
        return document
    backend = _keyring()
    if backend is None:
        raise CredentialStoreError("OS keyring is unavailable; unlock it before accessing this profile")
    try:
        text = backend.get_password(SERVICE, marker["account"])
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except Exception:
        raise CredentialStoreError("OS keyring entry is unavailable; existing material was retained") from None


def provenance(path: Path) -> dict:
    marker = _document(path).get("storage") or {}
    return {"kind": marker.get("kind", "file"), "reason": marker.get("reason", "secure-file store")}


def write(path: Path, data: dict) -> None:
    from dkify.auth import _write_secure
    previous = _document(path).get("storage") or {}
    choice = os.environ.get("DK_CREDENTIAL_STORE", "file" if os.environ.get("DK_CREDENTIALS") else "auto")
    if choice not in ("auto", "file", "keyring"):
        raise CredentialStoreError("DK_CREDENTIAL_STORE must be auto, file or keyring")
    # A keyring marker must never silently become an empty fallback store.
    backend = _keyring() if choice != "file" or previous.get("kind") == "keyring" else None
    if previous.get("kind") == "keyring" and backend is None:
        raise CredentialStoreError("OS keyring is unavailable; existing material was retained")
    account = hashlib.sha256(str(path.resolve()).encode()).hexdigest()
    clean = {key: value for key, value in data.items() if key != "storage"}
    if backend is not None and choice != "file":
        try:
            backend.set_password(SERVICE, account, json.dumps(clean))
        except Exception:
            if choice == "keyring" or previous.get("kind") == "keyring":
                raise CredentialStoreError("OS keyring rejected the update; existing material was retained") from None
        else:
            _write_secure(path, json.dumps({"version": 2, "storage": {"kind": "keyring", "account": account,
                                                                        "reason": "OS keyring"}}, indent=2) + "\n")
            return
    if choice == "keyring":
        raise CredentialStoreError("No usable OS keyring is available")
    reason = "explicit secure-file selection" if choice == "file" else "OS keyring unavailable; secure-file fallback"
    _write_secure(path, json.dumps({**clean, "storage": {"kind": "file", "reason": reason}}, indent=2) + "\n")
    if previous.get("kind") == "keyring" and backend is not None:
        try:
            backend.delete_password(SERVICE, previous["account"])
        except Exception:
            raise CredentialStoreError("File migration succeeded but obsolete keyring material needs removal") from None
