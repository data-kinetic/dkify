"""Local Plaid Link server.

Serves a one-page localhost app that runs Plaid Link, then exchanges the resulting
public_token for a long-lived access_token and saves it to the token store. Modeled on
the official plaid/quickstart backend, trimmed to the link + exchange path.

Run:  python -m cf.link_server
Then open the printed URL, click "Connect a bank", and complete the flow.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from flask import Flask, jsonify, request, send_file

from plaid.model.country_code import CountryCode
from plaid.model.products import Products
from plaid.model.link_token_create_request import LinkTokenCreateRequest
from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser
from plaid.model.link_token_transactions import LinkTokenTransactions
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.accounts_get_request import AccountsGetRequest
from plaid.model.institutions_get_by_id_request import InstitutionsGetByIdRequest

from . import tokens
from .client import make_client
from .config import plaid_credentials
from ._ctx import config

app = Flask(__name__)
_INDEX = Path(__file__).resolve().parent.parent / "templates" / "index.html"


def _cfg():
    return config()["plaid"]


def _client_name() -> str:
    """Friendly client name shown in Plaid Link (from config, falls back to the pack)."""
    return str(config().get("name", "dk-cf"))


@app.get("/")
def index():
    return send_file(_INDEX)


@app.post("/api/create_link_token")
def create_link_token():
    creds = plaid_credentials()
    client = make_client(creds)
    cfg = _cfg()
    products = [Products(p) for p in cfg.get("products", ["transactions"])]
    countries = [CountryCode(c) for c in cfg.get("country_codes", ["US"])]
    kwargs = dict(
        client_name=_client_name(),
        language="en",
        country_codes=countries,
        user=LinkTokenCreateRequestUser(client_user_id="dk-cf-operator"),
        products=products,
    )
    # Request up to 730 days of history (Plaid defaults to only 90). Set at link time —
    # it cannot be changed on an existing Item.
    if "transactions" in cfg.get("products", []):
        days = int(cfg.get("transactions_days_requested", 730))
        kwargs["transactions"] = LinkTokenTransactions(days_requested=days)
    resp = client.link_token_create(LinkTokenCreateRequest(**kwargs))
    return jsonify({"link_token": resp["link_token"]})


@app.post("/api/exchange_public_token")
def exchange_public_token():
    public_token = (request.get_json(silent=True) or {}).get("public_token")
    if not public_token:
        return jsonify({"error": "missing public_token"}), 400

    creds = plaid_credentials()
    client = make_client(creds)

    exchanged = client.item_public_token_exchange(
        ItemPublicTokenExchangeRequest(public_token=public_token)
    )
    access_token = exchanged["access_token"]
    item_id = exchanged["item_id"]

    # Pull accounts + institution so we can show a friendly registry (no token leaves here).
    acct_resp = client.accounts_get(AccountsGetRequest(access_token=access_token))
    accounts = [
        {
            "account_id": a["account_id"],
            "name": a.get("name"),
            "mask": a.get("mask"),
            "type": str(a.get("type")),
            "subtype": str(a.get("subtype")),
        }
        for a in acct_resp["accounts"]
    ]
    institution_name = _institution_name(client, acct_resp["item"].get("institution_id"),
                                         creds)

    now = dt.datetime.now().isoformat(timespec="seconds")
    tokens.add_item(item_id, access_token, institution_name, now)
    tokens.set_accounts(item_id, accounts)

    return jsonify({
        "ok": True,
        "item_id": item_id,
        "institution": institution_name,
        "accounts": [{"name": a["name"], "mask": a["mask"], "subtype": a["subtype"]}
                     for a in accounts],
    })


def _institution_name(client, institution_id, creds) -> str:
    if not institution_id:
        return "Unknown institution"
    try:
        countries = [CountryCode(c) for c in _cfg().get("country_codes", ["US"])]
        resp = client.institutions_get_by_id(
            InstitutionsGetByIdRequest(institution_id=institution_id, country_codes=countries)
        )
        return resp["institution"]["name"]
    except Exception:
        return institution_id


def main():
    cfg = _cfg().get("link_server", {})
    host = cfg.get("host", "127.0.0.1")
    port = int(cfg.get("port", 4242))
    env = plaid_credentials().env
    print(f"\n  dk-cf Link server — PLAID_ENV={env}")
    print(f"  Open  http://{host}:{port}  and connect a bank.")
    print("  Press Ctrl-C when the account shows as linked.\n")
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
