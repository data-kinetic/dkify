"""Database adapter — delegates entirely to `dk_runtime.Database`.

This is NOT a reimplementation of the DB plumbing (that lives in `dk_runtime`,
which resolves the central shared Postgres from env / `~/.dk/services` / config
and falls back to SQLite). It is only a thin module-level facade so the business
modules can keep calling `db.write_table(...)`, `db.kind()`, `db.reachable()`
without each constructing a `Database` object.
"""
from __future__ import annotations

from functools import lru_cache

from dk_runtime import Database

from ._ctx import ctx


@lru_cache(maxsize=1)
def _db() -> Database:
    return Database(ctx())


def reachable() -> bool:
    return _db().reachable()


def kind() -> str:
    return _db().kind()


def get_engine():
    return _db().engine()


def write_table(name: str, df, run_date: str) -> int:
    return _db().write_table(name, df, run_date)
