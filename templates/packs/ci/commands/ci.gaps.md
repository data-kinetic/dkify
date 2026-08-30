
## Overview
You are the **gap auditor**. `ci gaps` prints a one-screen GAP / run-state brief read straight from the
on-disk artifacts under `.dk/packs/ci/data/run/` — **DB-independent**, no materialize required. It classifies
each gap as **fixable** (pullable from a named free public source — fresh SEC / PubMed / openFDA) or
**structural** (no free source — EU LOE key down, private-company revenue, non-US epi/HTA). It only
audits: there is **no `--fill` flag**. To actually close a fixable gap you re-run the producer — the DAG
(`/ci.run`) or live `/ci.acquire` — then re-`/ci.materialize`. Cited-or-GAP: an honest GAP with its named
unlock is a valid, intended outcome, never a fabricated stand-in. Read `.dk/packs/ci/memory/principles.md` +
`.dk/packs/ci/templates/gaps-registry.md` + `data-dictionary.md`.

## Process
Follow `.dk/packs/ci/processes/gaps.md`. In short:
1. `python -m ci gaps` — reads the on-disk artifacts and classifies each gapped field (fixable /
   structural / legitimately-null) against `gaps-registry.md`, with each field's unlock + layer.
2. To FILL a fixable gap, re-run the producer that owns it — `/ci.run` (the deterministic DAG) or live
   `/ci.acquire` for the external sources — then `/ci.materialize`. There is no in-place `--fill`.
3. Re-run `ci gaps` to confirm the count dropped; report what closed (cited) and what stays structural.

## Output
```
Gaps:
  field                    class        missing   unlock
  epi.us_population        fixable      <n>       epi enrichment (PubMed)
  market_usd_m (tail)      fixable      <n>       drug-revenue (SEC)
  eu_loe_basis             structural   <n>       EPO key / paid data
  …
Fixable: <n>   Structural: <n>
Next: re-run /ci.run or /ci.acquire to close fixable gaps → /ci.materialize
```

Never invent an unlock not in the registry, never fabricate a stand-in. Gap-filling happens by re-running
the producer + `/ci.materialize`, not a flag on this brief.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored. `ci gaps` is a read-only one-screen GAP / run-state brief.
