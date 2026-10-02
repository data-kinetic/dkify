# Process — `/ci-export` (cited company JSON export)

Export ONE company's cliff drugs as cited, structured JSON — a faithful reshape of the live snapshot for
client hand-off, downstream integration, or auditing the World Model. Read `.dk/packs/ci/memory/principles.md`
first.

## What it reads
The **live Postgres snapshot** (`ci.artifact`), so the export matches exactly what the API serves. Per
cliff drug it joins identity, loss-of-exclusivity (the full patent / exclusivity / settlement basis —
the centerpiece), revenue + concentration, market sizing, competition + named generic filers, erosion
curve, franchise, successors / pipeline, lifecycle, BL fit, scoring, SWOT, signals, triggers, buyers,
KOLs, pitch, epidemiology, risk. Every field carries its provenance label.

## Cited-or-GAP
Every value is a verbatim pull from a gate-verified artifact; a missing field stays `null` / `[]` (GAP,
never fabricated). The export is only as current as the live snapshot.

## Steps
1. Ensure a live snapshot exists — `/ci-materialize` first (with no live snapshot there is nothing to
   export).
2. `python -m ci export <ticker>` — reads the company's cliff drugs from the live snapshot and emits cited
   structured JSON to stdout / a file under `.dk/packs/ci/outputs/export/<ticker>.json`.
3. Report the JSON location + a one-line summary (company · # cliff drugs · total revenue-at-risk).

## Prerequisites
- A materialized live snapshot (`/ci-materialize`). Reads the provisioned `ci` DB (Postgres; SQLite
  fallback).

## Failure handling
- **No live snapshot ⇒ nothing to export.** Run `/ci-run` → `/ci-materialize` first.
- **A GAP stays a GAP** — a null/empty field is correct, never a fabricated stand-in.
- **The export reflects the last materialize** — re-`/ci-materialize` after any enrichment change, then
  re-export.
