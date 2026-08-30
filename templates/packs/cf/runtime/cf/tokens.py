"""Access-token store.

Plaid-specific — kept intact. Persists Plaid access tokens + per-item sync cursors to
secrets/tokens.json with 0600 permissions. These are bearer credentials: never logged, never
committed (secrets/ is gitignored). Account identifiers (institution, mask) are kept for
display; tokens are kept only here. The only change from the original is that the store path
comes from `_ctx` instead of a duplicated config module.

Schema (secrets/tokens.json):
{
  "items": {
    "<item_id>": {
      "access_token": "...",
      "institution_name": "Acme Bank",
      "linked_at": "2026-06-22T17:00:00",
      "cursor": "...",          # transactions_sync cursor (null until first sync)
      "accounts": [ {"account_id": "...", "name": "...", "mask": "1234",
                      "type": "depository", "subtype": "checking"} ]
    }
  }
}
"""
from __future__ import annotations

import json
import os
from typing import Any

from ._ctx import token_store_path


def _load() -> dict[str, Any]:
    path = token_store_path()
    if not path.exists():
        return {"items": {}}
    with open(path) as fh:
        return json.load(fh)


def _save(data: dict[str, Any]) -> None:
    path = token_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write then tighten perms so the token file is never group/world readable.
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)
    os.chmod(path, 0o600)


def add_item(item_id: str, access_token: str, institution_name: str, linked_at: str) -> None:
    data = _load()
    item = data["items"].get(item_id, {})
    item.update(
        {
            "access_token": access_token,
            "institution_name": institution_name,
            "linked_at": item.get("linked_at", linked_at),
            "cursor": item.get("cursor"),
            "accounts": item.get("accounts", []),
        }
    )
    data["items"][item_id] = item
    _save(data)


def set_accounts(item_id: str, accounts: list[dict[str, Any]]) -> None:
    data = _load()
    if item_id in data["items"]:
        data["items"][item_id]["accounts"] = accounts
        _save(data)


def set_cursor(item_id: str, cursor: str | None) -> None:
    data = _load()
    if item_id in data["items"]:
        data["items"][item_id]["cursor"] = cursor
        _save(data)


def get_cursor(item_id: str) -> str | None:
    return _load()["items"].get(item_id, {}).get("cursor")


def items() -> dict[str, Any]:
    """All linked items, keyed by item_id (includes access_token — handle in-memory only)."""
    return _load()["items"]


def access_token(item_id: str) -> str:
    return _load()["items"][item_id]["access_token"]


def has_any() -> bool:
    return bool(_load()["items"])


def remove_item(item_id: str) -> None:
    data = _load()
    if item_id in data["items"]:
        del data["items"][item_id]
        _save(data)
