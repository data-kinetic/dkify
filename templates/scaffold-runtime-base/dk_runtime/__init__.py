"""dk_runtime — shared base for dkify domain packs.

Generalizes the config/db/report utilities that were previously duplicated in
every harness runtime (`.dk-cf/runtime`, `.dk-gtm/runtime`, ...). A pack runtime
constructs a `PackContext(slug)` and uses the helpers hung off it:

    from dk_runtime import PackContext, Database

    ctx = PackContext("gtm", start=__file__)
    cfg = ctx.config()
    db = Database(ctx)
    db.write_table("arr_by_quarter", df, run_date="2026-06-24")

`Database` (and the `render`/`write_output` report helpers) are imported lazily
so DB-free packs (e.g. cf, which uses its own SQLite store) don't pay the
SQLAlchemy/pandas import cost just to use `PackContext`.
"""

from .config import PackContext, find_pack_root
from .paths import RepoRootNotFound, repo_root
from .services import read_services_state

__all__ = [
    # context + paths
    "PackContext",
    "find_pack_root",
    "repo_root",
    "RepoRootNotFound",
    "read_services_state",
    # the cross-pack facts ledger (reader; the markdown writer is verify.facts_ledger_md)
    "Ledger",
    "LedgerSpec",
    "Ledgers",
    "LedgerError",
    "LedgerMissing",
    "LedgerMalformed",
    "LedgerKeyMissing",
    "load_ledger",
    # reporting
    "money",
    "pct",
    "table",
    "render_text",
    "render_file",
    "write_report",
    # deprecated aliases, pinned to their original semantics
    "render",
    "write_output",
    # heavy
    "Database",
]

#: Names served lazily from `report`. Stdlib-only, but kept out of import time so a pack that
#: only wants `PackContext` does not pay for the regex module table.
_REPORT_NAMES = frozenset(
    {"money", "pct", "table", "render_text", "render_file", "write_report", "render", "write_output"}
)
_FACTS_NAMES = frozenset(
    {
        "Ledger",
        "LedgerSpec",
        "Ledgers",
        "LedgerError",
        "LedgerMissing",
        "LedgerMalformed",
        "LedgerKeyMissing",
        "load_ledger",
    }
)


def __getattr__(name):
    # Lazy re-exports — only import the heavy modules when actually referenced. `Database`
    # pulls in SQLAlchemy and pandas, which DB-free packs (cf keeps its own SQLite store)
    # should not pay for just to construct a PackContext.
    if name == "Database":
        from .db import Database

        return Database
    if name in _REPORT_NAMES:
        from . import report

        return getattr(report, name)
    if name in _FACTS_NAMES:
        from . import facts

        return getattr(facts, "load" if name == "load_ledger" else name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
