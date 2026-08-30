"""db.py — the bridge between the ci harness's psycopg-based materialize/api path and
the shared `dk_runtime.Database` connection resolution.

`dk_runtime.Database` resolves the central shared Postgres from (in order) CI_DB_* env
vars, generic DK_PG_* env vars, the published services state (`~/.dk/services`, the
provisioned `<project>/ci` DB), then the pack `config.yaml` `db:` block. This module
re-exposes that resolution as a libpq DSN string (`dsn()`) so the existing psycopg code
(materialize.py, api/) keeps working unchanged against the provisioned DB, and provides
idempotent schema application (`apply_schema()`).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Optional
from urllib.parse import quote_plus

from dk_runtime import Database

from . import context as _ctx


@lru_cache(maxsize=1)
def database() -> Database:
    """The shared Database, keyed to the ci env prefix (resolves CI_DB_* / DK_PG_* /
    services.yaml provisioned `<project>/ci` / config `db:`)."""
    return Database(_ctx.ctx(), env_prefix="CI")


def reachable() -> bool:
    """True if the resolved Postgres DSN actually accepts a psycopg connection — the same
    path materialize/api use. Deliberately NOT delegated to dk_runtime.Database, whose
    SQLAlchemy engine wants psycopg2; this runtime ships psycopg (v3), so the engine would
    report unreachable even when raw psycopg connects fine."""
    conn = connect()
    if conn is None:
        return False
    conn.close()
    return True


def kind() -> str:
    return "postgres" if reachable() else "sqlite"


def engine():
    return database().engine()


def dsn(host: Optional[str] = None, port: Optional[str] = None) -> Optional[str]:
    """A libpq URL `postgresql://user:password@host:port/name` from the resolved Postgres
    params, or None when Postgres params don't resolve. `host`/`port` overrides let the
    container view (host.docker.internal) reuse the same credentials (see metabase.py)."""
    p = database()._pg_params()
    if not p:
        return None
    h = host or p["host"]
    pt = port or p["port"]
    user = quote_plus(str(p["user"]))
    pw = quote_plus(str(p.get("password") or ""))
    auth = f"{user}:{pw}" if pw else user
    return f"postgresql://{auth}@{h}:{pt}/{p['name']}"


def pg_params() -> Optional[dict]:
    """Raw {host,port,name,user,password} (or None) — for callers that need parts."""
    return database()._pg_params()


def connect():
    """A psycopg connection to `dsn()`, or None if no DSN / psycopg absent / DB down."""
    d = dsn()
    if not d:
        return None
    try:
        import psycopg
    except Exception:
        return None
    try:
        return psycopg.connect(d)
    except Exception:
        return None


# ── schema application ───────────────────────────────────────────────────────
_SCHEMA_FILES = ("01_schema.sql", "02_intel.sql", "03_snapshot.sql")


def apply_schema() -> int:
    """Idempotently execute the bundled SQL (sql/{01_schema,02_intel,03_snapshot}.sql)
    against the resolved Postgres. No-op (clear message, rc 0) if Postgres is unreachable
    or psycopg is absent. Returns 0 on success/skip, 1 on a hard SQL error.

    The `02_intel.sql` `grant ... to ci` statements are wrapped here in a per-statement
    DO block that swallows a missing-role error, so they don't fail against a provisioned
    `<project>_ci` role that isn't literally named `ci`."""
    d = dsn()
    if not d:
        print("apply_schema: no Postgres DSN resolved (CI_DB_* / DK_PG_* / services.yaml / "
              "config db:) — skipping schema apply.")
        return 0
    try:
        import psycopg
    except Exception:
        print("apply_schema: psycopg not installed — skipping schema apply.")
        return 0
    sqldir = _ctx.pkg_dir() / "sql"
    try:
        with psycopg.connect(d, connect_timeout=3) as conn:
            conn.autocommit = True
            for name in _SCHEMA_FILES:
                f = sqldir / name
                if not f.exists():
                    continue
                stmt = _guard_role_grants(f.read_text())
                with conn.cursor() as cur:
                    cur.execute(stmt)
                print(f"apply_schema: applied {name}")
        return 0
    except Exception as e:
        print(f"apply_schema: FAILED ({str(e)[:200]})")
        return 1


_ROLE_GRANT_RE = __import__("re").compile(
    r"(?im)^\s*(?:grant|revoke)\b.*\bto\s+ci\b|^\s*alter\b.*\bowner\s+to\s+ci\b")


def _guard_role_grants(sql: str) -> str:
    """Make role grants against a literal `ci` role tolerant of a provisioned role that
    isn't named `ci`. The bundled init files (audited) contain NO `... TO ci` grants —
    every `ci` token is the schema qualifier (`ci.<table>`) or a column name — so this is a
    no-op pass-through for them, and we execute the file whole (preserving the `$$`-quoted
    plpgsql trigger body in 01_schema.sql, which a naive `;`-split would corrupt).

    If a future SQL file DOES add a top-level `GRANT/REVOKE ... TO ci` or `ALTER ... OWNER
    TO ci`, we line-rewrite only those statements into a DO block that ignores a missing
    role / insufficient privilege, and leave the rest of the file intact."""
    if not _ROLE_GRANT_RE.search(sql):
        return sql                                   # common case: nothing to guard, run whole
    import re

    out = []
    for line in sql.splitlines(keepends=True):
        if _ROLE_GRANT_RE.match(line) and line.rstrip().endswith(";"):
            esc = line.strip().rstrip(";").replace("'", "''")
            out.append(
                "DO $guard$ BEGIN\n"
                f"  EXECUTE '{esc}';\n"
                "EXCEPTION WHEN undefined_object OR insufficient_privilege THEN\n"
                "  RAISE NOTICE 'ci.apply_schema: skipped role grant (role ci absent / not owner)';\n"
                "END $guard$;\n"
            )
        else:
            out.append(line)
    return "".join(out)
