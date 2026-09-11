"""Tenant/destination-scoped observations in the authoritative local SQLite store."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from dkify.store.db import db_path, open_store


def record(root: Path, *, org_id: str, endpoint: str, status: int, ready: bool,
           detail: str = "", at: datetime | None = None) -> None:
    with open_store(root) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS telemetry_probes (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL,
            endpoint TEXT NOT NULL, observed_at TEXT NOT NULL, status INTEGER NOT NULL,
            ready INTEGER NOT NULL, detail TEXT NOT NULL)""")
        con.execute("INSERT INTO telemetry_probes(org_id,endpoint,observed_at,status,ready,detail) VALUES(?,?,?,?,?,?)",
                    (org_id, endpoint, (at or datetime.now(UTC)).isoformat(), status, int(ready), detail))


def latest(root: Path, *, org_id: str, endpoint: str) -> dict | None:
    path = db_path(root)
    if not path.exists():
        return None
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT name FROM sqlite_master WHERE name='telemetry_probes'").fetchone():
            return None
        row = con.execute("SELECT * FROM telemetry_probes WHERE org_id=? AND endpoint=? ORDER BY seq DESC LIMIT 1",
                          (org_id, endpoint)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()
