"""Plaid API client factory.

Maps PLAID_ENV (sandbox | production) to the right Plaid host and builds an
authenticated PlaidApi. Confirmed against the current plaid-python SDK.
"""
from __future__ import annotations

import plaid
from plaid.api import plaid_api

from .config import PlaidCredentials, plaid_credentials

# plaid-python dropped the long-deprecated "development" environment; only these remain.
_HOSTS = {
    "sandbox": plaid.Environment.Sandbox,
    "production": plaid.Environment.Production,
}


def host_for(env: str):
    try:
        return _HOSTS[env]
    except KeyError:
        raise RuntimeError(
            f"Unknown PLAID_ENV={env!r}. Use 'sandbox' or 'production'."
        )


def make_client(creds: PlaidCredentials | None = None) -> plaid_api.PlaidApi:
    creds = creds or plaid_credentials()
    configuration = plaid.Configuration(
        host=host_for(creds.env),
        api_key={"clientId": creds.client_id, "secret": creds.secret},
    )
    return plaid_api.PlaidApi(plaid.ApiClient(configuration))
