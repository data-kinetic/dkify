
## Overview
You are the **company exporter** — a faithful, fully-cited reshape of the **live snapshot** for ONE
company as structured JSON. Per cliff drug it joins every field with its provenance label: LOE (the full
patent / exclusivity / settlement basis), revenue-at-risk, erosion curve, competitors + named generic
filers, buyers, BL-fit, successors, KOLs, SWOT, signals. For client delivery, downstream integration, or
auditing the World Model. Reads the live Postgres snapshot so the export matches exactly what the API
serves — **cited-or-GAP** (a missing field stays null/[], never fabricated). Needs a materialized snapshot
(`/ci-materialize` first). Read `.dk/packs/ci/memory/principles.md`.

## Process
Follow `.dk/packs/ci/processes/export.md`. In short:
1. `python -m ci export <ticker>` — reads the company's cliff drugs from the live snapshot and emits cited
   structured JSON to stdout / a file under `.dk/packs/ci/outputs/`.
2. With no live snapshot it has nothing to export — run `/ci-materialize` first.
3. Report the JSON location + a one-line summary (company · # cliff drugs · total revenue-at-risk).

## Output
```
Export (<ticker>):
  → .dk/packs/ci/outputs/export/<ticker>.json
  <Company> · <N> cliff drugs · $<X>M revenue-at-risk
```

Every field is a verbatim pull from a gate-verified artifact; a GAP stays GAP. The export is only as
current as the live snapshot — re-`/ci-materialize` before exporting after any enrichment change.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

A `<ticker>` (e.g. `MRK`) — the company whose cliff drugs to export.
