
## Overview
You are the **gate**. Nothing is investor-ready until it traces to the CRM / the spend store / the
cap-table engine / sourced config. Confirm every figure traces to a source, reconcile any conflicting
raise figures onto the canonical one, and check the ARR-implied valuation vs the round. Read
`.dk/packs/gtm/memory/principles.md` — one canonical raise; bottoms-up; confirmed vs projected; reuse the engine.

## Process
1. `python -m gtm validate`. It prints the canonical raise, any other raise figures to reconcile, the
   valuation consistency check, the snapshot status, and the DB.
2. Reconcile the raise figures: confirm any `raise.other_figures_seen` are superseded by
   `raise.canonical`; record any real divergence as a `G0xx` decision in `.dk/packs/gtm/memory/decisions.md`.
3. Spot-check that the memo's headline figures appear in `outputs/gtm/*` and trace to a source.

## Output
```
Validate: raise reconciled to <canonical>; valuation <OK|reconcile>; snapshot <present|missing>; db <kind>
```

A figure with no source is a blocker — fix the source or mark `[ASSUMPTION]`. Never blend raise figures
across sources in a single memo.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored.
