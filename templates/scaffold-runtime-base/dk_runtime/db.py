"""Database layer — central shared Postgres with a SQLite fallback.

Connection is resolved from (in order): per-pack env vars (`<PREFIX>_DB_*`),
generic `DK_PG_*` env vars, the published services state
(`~/.dk/services/services.yaml`), then the pack `config.yaml` `db:` block.
If Postgres is unreachable, falls back to a local SQLite file so the runtime
still works offline.

Tables are dashboard-friendly: one row per metric/segment per run, stamped with
`run_date`. The runtime writes; Metabase reads directly.
"""
from __future__ import annotations

from functools import lru_cache
import yaml
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from .config import PackContext
from .services import read_services_state


class Database:
    def __init__(self, ctx: PackContext, env_prefix: Optional[str] = None):
        self.ctx = ctx
        self.prefix = (env_prefix or ctx.slug).upper()
        self._engine: Optional[Engine] = None

    # ---- connection resolution ----

    def _db_cfg(self) -> dict:
        return self.ctx.config().get("db", {}) or {}

    def _project_name(self) -> str:
        """The project's name from `.dk/config.yaml` — what `dkify services` keys on.

        Falls back to the pack's own `name:` when there is no project config, so a pack used
        outside a project resolves the way it always did.
        """
        cfg = self.ctx.repo_root / ".dk" / "config.yaml"
        if cfg.exists():
            try:
                loaded = yaml.safe_load(cfg.read_text()) or {}
                if loaded.get("name"):
                    return str(loaded["name"])
            except Exception:
                pass                       # a malformed project config is not this reader's to report
        return str(self.ctx.config().get("name", ""))

    def _pg_params(self) -> Optional[dict]:
        cfg = self._db_cfg()
        if cfg.get("engine") not in ("postgres", "postgresql", None):
            return None
        svc = read_services_state()
        p = self.prefix

        host = self.ctx.env(f"{p}_DB_HOST") or self.ctx.env("DK_PG_HOST") or svc.get("host") or cfg.get("host", "127.0.0.1")
        port = self.ctx.env(f"{p}_DB_PORT") or self.ctx.env("DK_PG_PORT") or str(svc.get("pg_port") or cfg.get("port", 5544))
        name = self.ctx.env(f"{p}_DB_NAME") or cfg.get("name")
        user = self.ctx.env(f"{p}_DB_USER") or cfg.get("user")
        password = self.ctx.env(f"{p}_DB_PASSWORD") or self.ctx.env(cfg.get("password_env", "")) or None

        # Fill anything config did not supply from the provisioned entry — including the
        # PASSWORD, which is the field config can never legitimately carry.
        #
        # This used to be gated on `(not name or not user)`, so a pack whose config names its
        # database — which is every pack that has been through `dkify services provision`,
        # because provisioning is what tells you those names — skipped the branch entirely and
        # got `password = None`. The URL went out with an empty password, Postgres refused it,
        # and `kind()` answered `sqlite`: the fallback, reported as though it were the
        # configured engine.
        #
        # It is a per-machine failure by construction. Credentials are provisioned per machine,
        # so a value in a project's `.env.local` is only ever right for the machine it was
        # written on — and copying that file is the ordinary way to set a second box up.
        if svc.get("provisioned"):
            # Keyed on the PROJECT, which is what `dkify services provision <project> <pack>`
            # writes. This read `self.ctx.config()["name"]` — the PACK's display name — which is
            # the same string only when a pack happens to be named after its project. a real deployment
            # names its packs `<project>-gtm`, `<project>-cf` and so on, precisely to avoid colliding
            # with the repo name, so every lookup missed and the password fell back to empty.
            prov = (svc.get("provisioned") or {}).get(f"{self._project_name()}/{self.ctx.slug}")
            if prov:
                name = name or prov.get("db")
                user = user or prov.get("role")
                password = password or prov.get("password")

        if not (name and user):
            return None
        return {"host": host, "port": port, "name": name, "user": user, "password": password or ""}

    def _pg_url(self) -> Optional[str]:
        p = self._pg_params()
        if not p:
            return None
        return f"postgresql+psycopg2://{p['user']}:{p['password']}@{p['host']}:{p['port']}/{p['name']}"

    def _sqlite_url(self) -> str:
        cfg = self._db_cfg()
        rel = cfg.get("sqlite_fallback", f".dk-{self.ctx.slug}/data/{self.ctx.slug}.db")
        path = self.ctx.resolve(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path}"

    def reachable(self) -> bool:
        url = self._pg_url()
        if not url:
            return False
        try:
            eng = create_engine(url, connect_args={"connect_timeout": 2})
            with eng.connect() as c:
                c.execute(text("select 1"))
            return True
        except Exception:
            return False

    def kind(self) -> str:
        return "postgres" if self.reachable() else "sqlite"

    def engine(self) -> Engine:
        if self._engine is None:
            url = self._pg_url() if self.reachable() else self._sqlite_url()
            self._engine = create_engine(url)
        return self._engine

    # ---- writes ----

    def write_table(self, name: str, df, run_date: str) -> int:
        """Replace this run's rows for `name` (delete by run_date, then append). Idempotent."""
        if df is None or getattr(df, "empty", True):
            return 0
        df = df.copy()
        df.insert(0, "run_date", run_date)
        eng = self.engine()
        with eng.begin() as conn:
            df.head(0).to_sql(name, conn, if_exists="append", index=False)
            conn.execute(text(f'DELETE FROM "{name}" WHERE run_date = :d'), {"d": run_date})
            df.to_sql(name, conn, if_exists="append", index=False)
        return len(df)
