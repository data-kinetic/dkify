"""Remove a linked Item.

Needed when you must re-link to change `days_requested` (Plaid can't change transaction
history depth on an existing Item — the Item must be removed and recreated). Calls
`/item/remove` at Plaid, then purges the token-store entry and the cached accounts/transactions.

Run:  python -m cf.unlink <item_id | all>
"""
from __future__ import annotations

from plaid.model.item_remove_request import ItemRemoveRequest

from . import store, tokens
from .client import make_client


def unlink(target: str) -> int:
    items = tokens.items()
    if not items:
        print("Nothing linked.")
        return 0
    ids = list(items) if target == "all" else [target]
    client = make_client()
    with store.connect() as conn:
        for item_id in ids:
            meta = items.get(item_id)
            if not meta:
                print(f"  unknown item: {item_id}")
                continue
            inst = meta.get("institution_name", item_id)
            try:
                client.item_remove(ItemRemoveRequest(access_token=meta["access_token"]))
                removed = "removed at Plaid"
            except Exception as e:
                removed = f"Plaid remove failed ({type(e).__name__}) — purging locally anyway"
            a, t = store.remove_item(conn, item_id)
            tokens.remove_item(item_id)
            print(f"  {inst}: {removed}; purged {a} accounts, {t} transactions")
    return 0


def main(argv=None):
    if not argv:
        print("usage: python -m cf.unlink <item_id | all>")
        return 2
    return unlink(argv[0])


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
