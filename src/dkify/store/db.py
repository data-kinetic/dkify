"""Per-repo SQLite store — source of truth for runs, mesh, work, and model scores.

Path: `.dk/dkify.sqlite` (gitignored). Schema ships in this package and is copied
to `.dk/store/schema.sql` so humans can read it. No binary DB in the wheel.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

SCHEMA_REL = Path(__file__).with_name("schema.sql")
DB_REL = Path(".dk") / "dkify.sqlite"
SCHEMA_COPY_REL = Path(".dk") / "store" / "schema.sql"
SCHEMA_VERSION = 1

DEFAULT_STORE_BLOCK: dict[str, Any] = {
    "path": ".dk/dkify.sqlite",
    "serve": {"port": 7420, "tailscale": False},
    "models": {"review": {"budget_usd": 2.0, "max_new_models": 3}},
}


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def db_path(project_root: Path, config: dict | None = None) -> Path:
    rel = DB_REL
    if config:
        store = config.get("store") or {}
        if isinstance(store, dict) and store.get("path"):
            rel = Path(str(store["path"]))
    return Path(project_root) / rel


def schema_sql() -> str:
    return SCHEMA_REL.read_text(encoding="utf-8")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 5000")
    return con


def migrate(con: sqlite3.Connection) -> int:
    """Apply schema.sql. Idempotent. Returns the schema version recorded."""
    con.executescript(schema_sql())
    row = con.execute("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1").fetchone()
    if row is None or int(row["version"]) < SCHEMA_VERSION:
        con.execute(
            "INSERT OR REPLACE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, utc_now_iso()),
        )
        con.commit()
    return SCHEMA_VERSION


def current_version(con: sqlite3.Connection) -> int | None:
    try:
        row = con.execute(
            "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    return int(row["version"]) if row else None


@contextmanager
def open_store(project_root: Path, config: dict | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path(project_root, config)
    con = connect(path)
    try:
        migrate(con)
        yield con
        con.commit()
    finally:
        con.close()


def init_store(project_root: Path, config: dict | None = None) -> Path:
    """Create the DB, apply schema, copy schema.sql into `.dk/store/` for humans."""
    path = db_path(project_root, config)
    with open_store(project_root, config) as con:
        migrate(con)
    dest = Path(project_root) / SCHEMA_COPY_REL
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Idempotent copy: an unchanged schema must not touch the file, or `dkify upgrade`
    # would rewrite `.dk/store/schema.sql` on every run (mtime churn, no diff) and
    # `test_a_second_upgrade_writes_nothing` would fail.
    content = schema_sql()
    if not dest.exists() or dest.read_text(encoding="utf-8") != content:
        dest.write_text(content, encoding="utf-8")
    return path


def dumps(value: Any) -> str:
    return json.dumps(value, default=str)


def loads(text: str | None, default: Any = None) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default
