"""Pull balances + transactions from Plaid into the local store.

- accounts_balance_get        -> upsert live balances
- transactions_sync (cursor)  -> upsert added/modified, delete removed, advance cursor

Incremental: each item resumes from its stored cursor, so re-running only fetches changes.
Idempotent: every write is an upsert keyed by id.

Run:  python -m cf.sync
"""
from __future__ import annotations

import datetime as dt

from plaid.model.accounts_balance_get_request import AccountsBalanceGetRequest
from plaid.model.transactions_sync_request import TransactionsSyncRequest

from . import store, tokens
from .client import make_client
from ._ctx import cf_root


def _sync_item(client, conn, item_id: str, access_token: str) -> dict:
    now = dt.datetime.now().isoformat(timespec="seconds")

    # 1. Live balances.
    bal = client.accounts_balance_get(AccountsBalanceGetRequest(access_token=access_token))
    accounts = [a.to_dict() for a in bal["accounts"]]
    store.upsert_accounts(conn, item_id, accounts, now)
    # Keep the token-store registry (name/mask/subtype) current too.
    tokens.set_accounts(item_id, [
        {"account_id": a["account_id"], "name": a.get("name"), "mask": a.get("mask"),
         "type": str(a.get("type")), "subtype": str(a.get("subtype"))}
        for a in accounts
    ])

    # 2. Transactions (cursor loop).
    cursor = tokens.get_cursor(item_id)
    added = modified = removed = 0
    while True:
        kwargs = {"access_token": access_token}
        if cursor:
            kwargs["cursor"] = cursor
        resp = client.transactions_sync(TransactionsSyncRequest(**kwargs))
        added += store.upsert_transactions(conn, item_id, [t.to_dict() for t in resp["added"]])
        modified += store.upsert_transactions(conn, item_id, [t.to_dict() for t in resp["modified"]])
        removed += store.remove_transactions(conn, [t["transaction_id"] for t in resp["removed"]])
        cursor = resp["next_cursor"]
        tokens.set_cursor(item_id, cursor)   # commit progress per page
        if not resp["has_more"]:
            break

    return {"accounts": len(accounts), "added": added, "modified": modified, "removed": removed}


def _render_accounts_md(conn) -> None:
    """Rewrite memory/accounts.md from the store (deterministic, idempotent)."""
    rows = store.all_accounts(conn)
    item_meta = tokens.items()
    inst_by_item = {iid: m.get("institution_name", iid) for iid, m in item_meta.items()}
    linked_by_item = {iid: m.get("linked_at", "") for iid, m in item_meta.items()}

    lines = [
        "# Linked Accounts",
        "",
        "> Registry of the Plaid Items linked to this harness. Written by `/cf.link` and refreshed",
        "> by `/cf.sync`. **Identifiers only — never tokens.** Access tokens live in",
        "> `secrets/tokens.json` (gitignored). Accounts are identified by institution + `mask`.",
        "",
        f"**Last sync:** {dt.datetime.now().isoformat(timespec='seconds')}",
        "",
        "| Item | Institution | Account | Type / Subtype | Mask | Linked | Current |",
        "|---|---|---|---|---|---|---|",
    ]
    if not rows:
        lines.append("| _none yet_ | | | | | | |")
    for r in rows:
        iid = r["item_id"]
        cur = f"${r['current']:,.2f}" if r["current"] is not None else "—"
        lines.append(
            f"| `{iid[:8]}…` | {inst_by_item.get(iid, iid)} | {r['name']} | "
            f"{r['type']}/{r['subtype']} | ····{r['mask'] or '—'} | "
            f"{linked_by_item.get(iid, '')} | {cur} |"
        )
    lines += ["", "## Notes", "",
              "- One row per Plaid **account** (an Item can expose several accounts).",
              "- A Plaid item error (e.g. `ITEM_LOGIN_REQUIRED`) means re-link via `/cf.link`.",
              ""]
    (cf_root() / "memory" / "accounts.md").write_text("\n".join(lines))


def main():
    items = tokens.items()
    if not items:
        print("No linked accounts. Run /cf.link first.")
        return 1

    client = make_client()
    totals = {"accounts": 0, "added": 0, "modified": 0, "removed": 0}
    with store.connect() as conn:
        for item_id, meta in items.items():
            inst = meta.get("institution_name", item_id)
            res = _sync_item(client, conn, item_id, meta["access_token"])
            print(f"  {inst}: +{res['added']} added, {res['modified']} modified, "
                  f"{res['removed']} removed across {res['accounts']} accounts")
            for k in totals:
                totals[k] += res[k]
        _render_accounts_md(conn)
        cash = store.total_cash(conn)
        n = store.count_transactions(conn)
        lo, hi = store.date_range(conn)

    print(f"\n  Synced {totals['added']} new / {totals['modified']} modified transactions.")
    print(f"  Store: {n} transactions ({lo} → {hi}); cash position ${cash:,.2f}.")
    print("\n  Next: /cf.reconcile")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
