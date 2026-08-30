"""Local SQLite cache of accounts + transactions (data/store.db, gitignored).

Plaid-specific store — kept intact (NOT replaced by the shared dk_runtime Database, which
is a dashboard-oriented Postgres/SQLite layer). The only change from the original is that
the store path now comes from `_ctx` instead of a duplicated config module.

Plaid's amount sign convention (preserved here): a POSITIVE amount is money leaving the
account (a debit / spend); a NEGATIVE amount is money entering (a credit / deposit). The
helpers below expose `deposits()` and `outflows()` so callers don't have to remember that.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterable

from ._ctx import data_store_path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    account_id    TEXT PRIMARY KEY,
    item_id       TEXT,
    name          TEXT,
    official_name TEXT,
    mask          TEXT,
    type          TEXT,
    subtype       TEXT,
    available     REAL,
    current       REAL,
    currency      TEXT,
    updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id TEXT PRIMARY KEY,
    account_id     TEXT,
    item_id        TEXT,
    date           TEXT,
    name           TEXT,
    merchant_name  TEXT,
    amount         REAL,
    currency       TEXT,
    pending        INTEGER,
    pfc_primary    TEXT,
    pfc_detailed   TEXT,
    raw            TEXT
);
CREATE INDEX IF NOT EXISTS idx_txn_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_txn_account ON transactions(account_id);
"""


@contextmanager
def connect():
    path = data_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_accounts(conn: sqlite3.Connection, item_id: str, accounts: Iterable[dict[str, Any]],
                    updated_at: str) -> int:
    rows = []
    for a in accounts:
        bal = a.get("balances", {}) or {}
        rows.append((
            a["account_id"], item_id, a.get("name"), a.get("official_name"),
            a.get("mask"), str(a.get("type")), str(a.get("subtype")),
            bal.get("available"), bal.get("current"), bal.get("iso_currency_code"),
            updated_at,
        ))
    conn.executemany(
        """INSERT INTO accounts
             (account_id,item_id,name,official_name,mask,type,subtype,available,current,currency,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(account_id) DO UPDATE SET
             item_id=excluded.item_id, name=excluded.name, official_name=excluded.official_name,
             mask=excluded.mask, type=excluded.type, subtype=excluded.subtype,
             available=excluded.available, current=excluded.current,
             currency=excluded.currency, updated_at=excluded.updated_at""",
        rows,
    )
    return len(rows)


def _txn_row(item_id: str, t: dict[str, Any]) -> tuple:
    pfc = t.get("personal_finance_category") or {}
    return (
        t["transaction_id"], t.get("account_id"), item_id, str(t.get("date")),
        t.get("name"), t.get("merchant_name"), t.get("amount"),
        t.get("iso_currency_code"), 1 if t.get("pending") else 0,
        pfc.get("primary"), pfc.get("detailed"), json.dumps(t, default=str),
    )


def upsert_transactions(conn: sqlite3.Connection, item_id: str,
                        txns: Iterable[dict[str, Any]]) -> int:
    rows = [_txn_row(item_id, t) for t in txns]
    conn.executemany(
        """INSERT INTO transactions
             (transaction_id,account_id,item_id,date,name,merchant_name,amount,currency,pending,pfc_primary,pfc_detailed,raw)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(transaction_id) DO UPDATE SET
             account_id=excluded.account_id, date=excluded.date, name=excluded.name,
             merchant_name=excluded.merchant_name, amount=excluded.amount,
             currency=excluded.currency, pending=excluded.pending,
             pfc_primary=excluded.pfc_primary, pfc_detailed=excluded.pfc_detailed,
             raw=excluded.raw""",
        rows,
    )
    return len(rows)


def remove_transactions(conn: sqlite3.Connection, ids: Iterable[str]) -> int:
    ids = list(ids)
    conn.executemany("DELETE FROM transactions WHERE transaction_id = ?", [(i,) for i in ids])
    return len(ids)


def remove_item(conn: sqlite3.Connection, item_id: str) -> tuple[int, int]:
    """Purge all cached accounts + transactions for an item (used when unlinking)."""
    t = conn.execute("DELETE FROM transactions WHERE item_id = ?", (item_id,)).rowcount
    a = conn.execute("DELETE FROM accounts WHERE item_id = ?", (item_id,)).rowcount
    return a, t


# ─── Queries ──────────────────────────────────────────────────────────
def all_accounts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM accounts ORDER BY name").fetchall()


def total_cash(conn: sqlite3.Connection) -> float:
    """Sum of current balances across depository accounts (the cash position)."""
    row = conn.execute(
        "SELECT COALESCE(SUM(current),0) AS c FROM accounts WHERE type = 'depository'"
    ).fetchone()
    return float(row["c"] or 0.0)


def transactions_between(conn: sqlite3.Connection, start: str, end: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM transactions WHERE date >= ? AND date <= ? AND pending = 0 ORDER BY date",
        (start, end),
    ).fetchall()


def deposits(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Credits (money in): Plaid amount < 0."""
    return conn.execute(
        "SELECT * FROM transactions WHERE amount < 0 AND pending = 0 ORDER BY date"
    ).fetchall()


def outflows_between(conn: sqlite3.Connection, start: str, end: str) -> list[sqlite3.Row]:
    """Debits (money out): Plaid amount > 0."""
    return conn.execute(
        "SELECT * FROM transactions WHERE amount > 0 AND pending = 0 AND date >= ? AND date <= ? ORDER BY date",
        (start, end),
    ).fetchall()


def count_transactions(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"]


def date_range(conn: sqlite3.Connection) -> tuple[str | None, str | None]:
    row = conn.execute("SELECT MIN(date) AS lo, MAX(date) AS hi FROM transactions").fetchone()
    return row["lo"], row["hi"]
