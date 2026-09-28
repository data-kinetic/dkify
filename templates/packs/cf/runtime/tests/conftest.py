"""Shared pytest fixtures for the cf runtime.

Tests run against a **temporary** SQLite store, never the pack's real `data/store.db`.
`store.connect()` resolves its path through `data_store_path()`, so that is the single
monkeypatch point; the full schema is applied on every connect, so a tmp file is a
complete, empty store.

**Nothing here reads the pack's own secrets.** `tmp_store` redirects the token store as well
as the data store. Pointing a suite at `secrets/tokens.json` leaks live bearer credentials
into test output, and — the quieter cost — real state silently overrides fixture state, so a
sync test starts passing or failing depending on when the operator last ran `/cf-sync`.

**Layout.** A pack resolves from either `.dk/packs/cf/` or `.dk-<slug>/`, so nothing here may
count directory levels or name a layout. The repo root is found by walking up for a marker;
the runtime is found relative to this file. Both answers are the same on either layout.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
_RUNTIME = _TESTS.parent


# The repo root, found by walking up for `.dk/config.yaml` rather than counting levels. It was
# `_REPO = _RUNTIME.parent.parent` in the deployment this was ported from — the repo root while
# the pack sat at `.dk-<slug>/runtime/tests/`, and one level short the moment it moved to
# `.dk/packs/<slug>/`. Every path built on it then resolved inside the tree it was meant to be
# above (`.dk/packs/.dk/packs/cf/...`).
def _find_repo_root(start: Path) -> Path:
    for parent in [start, *start.parents]:
        if (parent / ".dk" / "config.yaml").exists():
            return parent
    raise RuntimeError(
        f"no .dk/config.yaml above {start} — this suite runs inside a scaffolded dkify "
        f"project, where the pack has a config.yaml and the shared base is vendored at "
        f".dk/runtime-base/"
    )


_REPO = _find_repo_root(_TESTS)
# `.dk/shared` is joined too: nothing installs it — it sits outside runtime-base precisely so
# re-vendoring cannot delete it — and a pack that reads the cross-pack facts ledger imports
# from there.
for _p in (_TESTS, _RUNTIME, _REPO / ".dk" / "runtime-base", _REPO / ".dk" / "shared"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

REPO = _REPO


@pytest.fixture
def tmp_store(tmp_path, monkeypatch):
    """An empty cf store at a temp path. Yields the resolved Path.

    Patches `data_store_path` **where `store` imported it** — `store` does
    `from ._ctx import data_store_path`, so patching `_ctx` would rebind a name nothing reads.
    """
    from cf import store, tokens

    db = tmp_path / "store.db"
    monkeypatch.setattr(store, "data_store_path", lambda: db)

    plaid_tokens = tmp_path / "tokens.json"
    plaid_tokens.write_text('{"items": {}}')
    monkeypatch.setattr(tokens, "token_store_path", lambda: plaid_tokens)
    return db


@pytest.fixture
def store_conn(tmp_store):
    """An open connection to the temp store, with the schema applied."""
    from cf import store

    with store.connect() as conn:
        yield conn


def insert_txns(conn: sqlite3.Connection, rows: list[dict]) -> None:
    """Insert transactions with Plaid's sign convention: amount > 0 is money OUT.

    Pass `in_amt` for a deposit and it is negated for you, so tests read in plain English and
    cannot accidentally encode an outflow as revenue — which reads as a passing test about a
    number with the wrong sign.

    Commits, because code under test opens its own connection and would not otherwise see
    these rows.
    """
    for r in rows:
        amount = -abs(r["in_amt"]) if "in_amt" in r else r["amount"]
        conn.execute(
            "INSERT OR REPLACE INTO transactions "
            "(transaction_id, account_id, item_id, date, name, merchant_name, amount, "
            " currency, pending, pfc_primary, pfc_detailed, raw) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["transaction_id"], r.get("account_id", "acct-1"),
             r.get("item_id", "item-1"), r["date"], r.get("name", ""),
             r.get("merchant_name"), amount, r.get("currency", "USD"),
             r.get("pending", 0), r.get("pfc_primary"), r.get("pfc_detailed"),
             r.get("raw", "{}")),
        )
    conn.commit()


def insert_account(conn: sqlite3.Connection, account_id: str, name: str, mask: str,
                   current: float, *, type_: str = "depository") -> None:
    """A depository account with a balance. Cash, close and runway all read `accounts`, and
    with no row there every balance is zero — which several reports render without complaint.
    """
    conn.execute(
        "INSERT OR REPLACE INTO accounts "
        "(account_id, item_id, name, mask, type, subtype, current, available, currency) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (account_id, "item-1", name, mask, type_, "checking", current, current, "USD"),
    )
    conn.commit()
