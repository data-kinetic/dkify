"""cf — Plaid-powered corporate-finance runtime (dkify pack).

The cf.* commands shell out to these modules. Each module is also runnable as
`python -m cf.<module>` for direct use / debugging.

Generic config/path/env plumbing is NOT duplicated here — it comes from the shared
`dk_runtime` base (vendored into projects at `.dk/runtime-base/`). See `_ctx.py` for the
thin glue. Only the Plaid integration, the local SQLite store, the token store, and the
finance report math live in this package.
"""

__version__ = "0.1.0"
