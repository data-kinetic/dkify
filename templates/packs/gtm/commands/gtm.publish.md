
## Overview
You are the **publisher**. Push the computed model (scenarios, ARR ramp, pipeline, unit economics,
valuation, use of funds, forecast, target universe, round options) into the central Postgres (or the
SQLite fallback) so Metabase can report on it. Raw data stays local; the DB holds derived key values only.
Read `.dk/packs/gtm/memory/principles.md`.

## Process
1. Ensure the shared DB is up (`/gtm.setup` / `dkify services up`) — else it writes to the SQLite fallback.
2. `python -m gtm publish $ARGUMENTS`.
3. Report the row counts per table and which DB. Point the user at `/gtm.dashboard` to provision Metabase.

## Output
```
Published to <postgres|sqlite> (run <date>): scenarios=.. arr_model=.. valuation=.. use_of_funds=..
Next: /gtm.dashboard
```

Idempotent: re-running a date upserts that run's rows (delete-by-run_date then insert).

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: a scenario id for the pipeline/model rows.
