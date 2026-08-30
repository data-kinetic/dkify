"""gtm — growth-model / GTM / investment-case runtime (dkify pack).

The gtm.* commands shell out to these modules. Each is runnable as
`python -m gtm <cmd>`. The model reads the gtm pack's `config.yaml` (the canonical
business model) + a CRM snapshot + an optional bank/spend store, computes the
growth/ARR model, unit economics, use of funds, scenarios, and valuation,
writes markdown reports under `outputs/gtm/`, and persists key values to the DB.

Config/DB/report plumbing is NOT duplicated here — it comes from the shared
`dk_runtime` base (vendored into projects at `.dk/runtime-base/`). This package
keeps only the business/model math; see `_ctx.py` for the thin glue.
"""

__version__ = "0.1.0"
