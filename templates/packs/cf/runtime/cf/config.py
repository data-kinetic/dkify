"""Plaid credential resolution for the cf runtime.

All generic path/config/env plumbing now lives in `_ctx.py` (a thin wrapper over the
shared `dk_runtime.PackContext`). This module keeps only the Plaid-specific bit: loading
the API credentials. They are read through the pack context's env resolver (process env,
then repo-root `.env.local`) and handled in-memory only — never logged or written anywhere.
"""
from __future__ import annotations

from ._ctx import config, env


class PlaidCredentials:
    def __init__(self, client_id: str, secret: str, plaid_env: str):
        self.client_id = client_id
        self.secret = secret
        self.env = plaid_env.strip().lower()


def plaid_credentials() -> PlaidCredentials:
    """Load Plaid creds from the environment / `.env.local`.

    Never logged or returned in any report — handled in-memory only.
    """
    client_id = env("PLAID_CLIENT_ID")
    secret = env("PLAID_SECRET")
    plaid_env = env("PLAID_ENV", "sandbox")
    if not client_id or not secret:
        env_file = config()["plaid"].get("env_file", ".env.local")
        raise RuntimeError(
            f"Plaid credentials missing — set PLAID_CLIENT_ID and PLAID_SECRET "
            f"in {env_file} (or the process environment)"
        )
    return PlaidCredentials(client_id, secret, plaid_env)
