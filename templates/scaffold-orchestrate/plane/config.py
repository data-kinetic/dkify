"""Runtime configuration for the Plane client.

Config is NON-SECRET and config-driven. The skill resolves YAML config + the binding
registry and passes the resolved values as CLI flags; this module assembles them into
a Config object and reads ONLY secret *values* from the process environment (never
from disk). Routes are always built from base_url + workspace_slug + project_id —
never hardcoded (per discovery doc 03).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

from .errors import ConfigError, AuthError

DEFAULT_BASE_URL = "https://api.plane.so/"
DEFAULT_PER_PAGE = 100
DEFAULT_RATE_LIMIT = 60


@dataclass
class Config:
    base_url: str = DEFAULT_BASE_URL
    workspace_slug: Optional[str] = None
    project_id: Optional[str] = None
    feature: Optional[str] = None
    map_path: str = ".dk/integrations/plane/map.yaml"
    auth_mode: str = "api_key"          # api_key | bot_token
    api_key_env: str = "PLANE_API_KEY"
    oauth_client_id_env: str = "PLANE_OAUTH_CLIENT_ID"
    oauth_client_secret_env: str = "PLANE_OAUTH_CLIENT_SECRET"
    per_page: int = DEFAULT_PER_PAGE
    rate_limit_per_min: int = DEFAULT_RATE_LIMIT
    dry_run: bool = False
    # resolved secret material (populated by resolve_secret(), never logged)
    _api_key: Optional[str] = field(default=None, repr=False)
    _oauth_client_id: Optional[str] = field(default=None, repr=False)
    _oauth_client_secret: Optional[str] = field(default=None, repr=False)

    def api_base(self) -> str:
        return self.base_url.rstrip("/") + "/"

    def workspace_path(self) -> str:
        if not self.workspace_slug:
            raise ConfigError("workspace_slug is required but was not provided")
        return f"api/v1/workspaces/{self.workspace_slug}/"

    def project_path(self) -> str:
        if not self.project_id:
            raise ConfigError("project_id is required for project-scoped calls")
        return self.workspace_path() + f"projects/{self.project_id}/"

    def resolve_secret(self) -> None:
        """Read secret material from env. Fail closed if nothing resolvable.

        Auto mode: prefer Bot Token when OAuth env present, else API key.
        """
        if self.auth_mode == "bot_token" or (
            self.auth_mode == "auto"
            and os.environ.get(self.oauth_client_id_env)
        ):
            cid = os.environ.get(self.oauth_client_id_env)
            csec = os.environ.get(self.oauth_client_secret_env)
            if not cid or not csec:
                raise AuthError(
                    f"bot_token auth needs ${self.oauth_client_id_env} and "
                    f"${self.oauth_client_secret_env} in the environment"
                )
            self.auth_mode = "bot_token"
            self._oauth_client_id = cid
            self._oauth_client_secret = csec
            return

        key = os.environ.get(self.api_key_env)
        if not key:
            raise AuthError(
                f"no credentials resolvable: set ${self.api_key_env} (api_key) or "
                f"${self.oauth_client_id_env}/${self.oauth_client_secret_env} (bot_token)"
            )
        self.auth_mode = "api_key"
        self._api_key = key

    def has_secret(self) -> bool:
        return bool(self._api_key or (self._oauth_client_id and self._oauth_client_secret))
