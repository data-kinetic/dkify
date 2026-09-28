# Process — `/ci-gaps` (gap / run-state brief)

A read-only one-screen GAP / run-state brief read from the on-disk artifacts under `.dk/packs/ci/data/run/` —
**DB-independent** (no materialize needed). It classifies each data gap as **fixable** (pullable from a
named free public source) vs **structural** (no free source), each with its named unlock + layer. There is
**no `--fill` flag**: filling a fixable gap means re-running the producer (`/ci-run` or live `/ci-acquire`)
then `/ci-materialize`. Cited-or-GAP: an honest GAP with its named unlock is a valid, intended outcome.
Read `.dk/packs/ci/memory/principles.md` + `.dk/packs/ci/templates/gaps-registry.md` + `data-dictionary.md` first.

## Prerequisites
- On-disk run artifacts to read (`/ci-run` has produced `.dk/packs/ci/data/run/`). No DB or materialize needed —
  this brief reads files, not Postgres.

## Steps
1. **Audit** — `python -m ci gaps`. For each gapped field, count the misses and classify with the
   gap-auditor against `.dk/packs/ci/templates/gaps-registry.md` — `fixable` / `structural` /
   `legitimately-null`, each with its unlock + layer. Report the table (field · missing · class · unlock ·
   layer).
2. **Fill (by re-running the producer, not a flag).** For each FIXABLE field, re-run the producer that
   owns it at the data-dictionary's layer, e.g.:
   - `epi.us_population` → the epi enrichment (PubMed), via `/ci-run` / live `/ci-acquire`.
   - `market_usd_m` (tail) → the drug-revenue enrichment (SEC); the tail is an honest GAP.
   - LOE pediatric / method-of-use → the Orange Book `exclusivity.txt` unlock via live `/ci-acquire`.
   Then `/ci-materialize` to publish.
3. Re-run `python -m ci gaps` and verify the gap count dropped; verify the dashboard on a live-sized
   snapshot.

Report: gap counts before/after, what was filled (cited), what remains structural + why.

## Config keys
- `.dk/packs/ci/templates/gaps-registry.md` — the fixable/structural registry + each field's unlock.
- `.dk/packs/ci/templates/data-dictionary.md` — field → stage → provenance → layer → where-to-fix.
- `CI_COWORK_CONCURRENCY` (default 2) — keep SEC fills at the central cap.

## Failure handling
- **There is no in-place fill.** `ci gaps` only reads + classifies; close a gap by re-running its producer
  (`/ci-run` or `/ci-acquire`) then `/ci-materialize`. Don't look for a `--fill` flag.
- **Never fabricate a stand-in.** Fill only from a named source; an unfilled gap with a named unlock is a
  valid outcome.
- **Structural-by-design GAPs.** Non-US epi and HTA reimbursement stay GAP (the contract refuses to assert
  what it can't cite); their unlock is retrieval-enabled / paid data, not "run the producer again".
- **Keep SEC fills at the cap.** Raising worker count makes EDGAR return 403/empty (a self-inflicted
  "structural" gap). The cap is central; don't add per-script parallelism.
- **A fixture-sized fill won't promote.** It materializes `is_live=false` and the dashboard never serves
  it; verify the drop on a live-sized snapshot.
