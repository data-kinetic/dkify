"""Credential resolution + auth-header injection.

Supports two modes (discovery doc 03/04):
  - API key   -> header `X-API-Key: <token>`
  - Bot Token -> OAuth client-credentials exchange -> `Authorization: Bearer <token>`

Secrets are read from the environment by Config.resolve_secret(); this module never
reads disk and never logs token material.

NOTE (gating): the OAuth client-credentials token endpoint + scopes are an open
question (see .dk/memory/plane-schema-mapping.md). The token URL is centralised in
endpoints.py so it can be corrected in one place once confirmed. Until then, bot_token
mode raises a clear, actionable error rather than guessing.
"""

from __future__ import annotations

import json
import time
import urllib.request

from .errors import AuthError
from . import endpoints


class Authenticator:
    def __init__(self, config):
        self.config = config
        self._bearer = None
        self._bearer_expiry = 0.0

    def headers(self):
        """Return the auth headers for a request (refreshing a bot token if needed)."""
        cfg = self.config
        if cfg.auth_mode == "api_key":
            return {"X-API-Key": cfg._api_key}
        if cfg.auth_mode == "bot_token":
            return {"Authorization": f"Bearer {self._ensure_bearer()}"}
        raise AuthError(f"unsupported auth_mode: {cfg.auth_mode}")

    def invalidate(self):
        """Drop a cached bearer (e.g. after a 401) so the next call re-exchanges."""
        self._bearer = None
        self._bearer_expiry = 0.0

    def _ensure_bearer(self):
        if self._bearer and time.time() < self._bearer_expiry - 30:
            return self._bearer
        token_url = endpoints.OAUTH_TOKEN_URL
        if not token_url:
            raise AuthError(
                "bot_token (OAuth client-credentials) is not yet wired: the Plane "
                "token endpoint/scopes are unconfirmed. Set endpoints.OAUTH_TOKEN_URL "
                "once confirmed, or use api_key auth (PLANE_API_KEY)."
            )
        data = json.dumps({
            "grant_type": "client_credentials",
            "client_id": self.config._oauth_client_id,
            "client_secret": self.config._oauth_client_secret,
        }).encode()
        req = urllib.request.Request(
            token_url, data=data,
            headers={"Content-Type": "application/json",
                     "User-Agent": "dkplane (+dk-orchestrate Plane client)"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode())
        except Exception as exc:  # noqa: BLE001 — surface as auth failure, no token in msg
            raise AuthError(f"OAuth token exchange failed: {type(exc).__name__}")
        self._bearer = body.get("access_token")
        if not self._bearer:
            raise AuthError("OAuth token exchange returned no access_token")
        self._bearer_expiry = time.time() + float(body.get("expires_in", 3600))
        return self._bearer
