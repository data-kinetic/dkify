
## Overview
You are the **live acquisition runner**. `ci acquire` pulls facts from the real external sources — SEC
EDGAR (per-drug revenue + LOE risk factors), FDA Orange Book (exact US LOE dates), openFDA Drugs@FDA
(portfolio), PubMed — through the deny-by-default `net.py` (content-hashed cache → `[WCIT]` reproducible).
It is **LIVE only when `CI_LIVE_ACQUIRE=1` AND a declared UA (`SEC_USER_AGENT` / `CI_USER_AGENT`) is set**;
otherwise it is a **no-op** and the pipeline runs on the cited fixtures — so a default run is always safe
(no network, no secrets). Every acquired fact is **cited-or-GAP**: substring-verified or marked GAP, never
fabricated; external fan-out is bounded by one SEC-safe concurrency cap. Read
`.dk/packs/ci/memory/principles.md` + `.dk/packs/ci/templates/citation-grammar.md`.

The agentic enrichment "pins" (`drug-revenue`, `epi`, `buyers`, …) are produced by the DAG / cowork
stages, NOT by this verb — `acquire` is the raw external-data fetch those stages build on.

## Process
Follow `.dk/packs/ci/processes/acquire.md`. In short:
1. `python -m ci acquire [discover|edgar|portfolio|orangebook] <TICKER>` — fetches the named external
   source. With `CI_LIVE_ACQUIRE` unset it prints fixture-mode status (which keys are present) and exits 0
   without touching the network.
2. To go live: `CI_LIVE_ACQUIRE=1 CI_USER_AGENT="dk you@org" python -m ci acquire edgar BMY` (keys via
   your secrets manager). Each fact lands as a `[WCIT]` line, snapshot-pinned.
3. Report what was fetched (source · ticker) and any GAP (a source that returned nothing + why).

## Output
```
Acquire (<discover|edgar|portfolio|orangebook> <TICKER>):
  fixture mode (CI_LIVE_ACQUIRE!=1) — pipeline uses cited fixtures · keys present: <…|none>
  | LIVE: <source> fetched for <TICKER> → [WCIT] pinned
Next: re-run the consuming stages + /ci.materialize  (pins are invisible until materialized)
```

Never widen concurrency per-script (SEC rate-limits bursts); the cap is central. GAP is a valid outcome.
A fetched fact changes nothing the dashboard serves until the consuming stages + `/ci.materialize` re-run.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: a subcommand — `discover` (default), `edgar`, `portfolio`, or `orangebook` — plus a `<TICKER>`.
