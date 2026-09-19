"""Authenticated Carbon project/provisioning client. Tokens never enter payloads or logs. [NOLOG]"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from dkify import auth
from dkify.credential_store import CredentialStoreError


class ControlPlaneError(ValueError):
    pass


class Client:
    def __init__(self, *, profile="default", org_id=None, api_base=None):
        try:
            credential = auth.bound_credential(
                profile=profile, org_id=org_id, api_base=api_base
            )
        except CredentialStoreError as exc:
            raise ControlPlaneError(str(exc)) from None
        self.profile, self.org_id = profile, credential.org_id
        self.api_base, self.token = credential.api_base.rstrip("/"), credential.token

    def request(self, method: str, path: str, body=None, *, idempotency_key=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json", "User-Agent": "dkify-control-plane"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        url = f"{self.api_base}/orgs/{quote(self.org_id, safe='')}/{path.lstrip('/')}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=60) as response:
                payload = response.read()
                return json.loads(payload) if payload else {}
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("message") or "Carbon rejected the request"
            except Exception:
                detail = "Carbon rejected the request"
            raise ControlPlaneError(f"{detail} (HTTP {exc.code})") from None
        except urllib.error.URLError:
            raise ControlPlaneError("Carbon is unavailable; no remote state was assumed") from None

    def get(self, path): return self.request("GET", path)
    def post(self, path, body, *, idempotency_key=None): return self.request("POST", path, body, idempotency_key=idempotency_key)
    def patch(self, path, body): return self.request("PATCH", path, body)


def absolute_empty_destination(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ControlPlaneError("--into must be an absolute path")
    if path.exists() and any(path.iterdir() if path.is_dir() else [path]):
        raise ControlPlaneError("Checkout destination already exists and is not empty")
    return path
