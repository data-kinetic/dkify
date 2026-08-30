"""Ingest manually-sourced transactions (e.g. from bank statements Plaid can't reach).

Plaid only returns up to ~24 months and only for linked Items. For older history — like
pre-link wires confirmed from PDF statements — we load a curated CSV into the same store so
/cf.reconcile and /cf.validate see the full picture.

CSV columns (header required):  date,amount,name,transaction_id
  - date:           YYYY-MM-DD
  - amount:         POSITIVE = money in (a deposit). Stored in Plaid's convention (credit < 0).
  - name:           description; include the sender so name-matching works (e.g. "Example Ventures")
  - transaction_id: stable unique id (e.g. "stmt-2025-06-01-example-ventures")

Ingested rows use a synthetic item/account ("manual-statements"); no balance is added, so cash
and month-end close (which sum linked depository accounts) are unaffected. Idempotent (upsert by id).

Run:  python -m cf.ingest <path-to-csv>
"""
from __future__ import annotations

import csv
import sys

from . import store

_ITEM = "manual-statements"
_ACCOUNT = "stmt-manual"


def ingest(csv_path: str) -> int:
    rows = []
    with open(csv_path, newline="") as fh:
        for r in csv.DictReader(fh):
            if not r.get("date") or not r.get("amount"):
                continue
            amt = float(r["amount"])
            rows.append({
                "transaction_id": r["transaction_id"],
                "account_id": _ACCOUNT,
                "date": r["date"].strip(),
                "name": r["name"].strip(),
                "merchant_name": None,
                "amount": -amt,                 # CSV positive = money in → store credit (negative)
                "iso_currency_code": "USD",
                "pending": False,
                "personal_finance_category": None,
            })
    with store.connect() as conn:
        n = store.upsert_transactions(conn, _ITEM, rows)
    print(f"  Ingested {n} statement transactions from {csv_path}")
    print("  Re-run /cf.reconcile to fold them into the reconciliation.")
    return 0


def main(argv=None):
    if not argv:
        print("usage: python -m cf.ingest <path-to-csv>")
        return 2
    return ingest(argv[0])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
