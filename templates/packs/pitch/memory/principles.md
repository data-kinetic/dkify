# dk-pitch — principles

The bar: **simple, complete, senior**. Plan before code; verify before done.

1. **One canonical source.** Every figure traces to `.dk/packs/gtm/facts.json` via `bridge.py`. No builder
   recomputes a number or hardcodes one. If a figure isn't in the ledger, it doesn't go in a deliverable.
2. **The ledger is upstream.** To change a number, change the model in `.dk/packs/gtm` and re-run
   `/gtm.validate`, then regenerate here. Never edit a figure in a pitch output by hand.
3. **Two renderers, one spec.** HTML and PPTX both consume `deck.build_spec()` / `spec.json` — they can
   never disagree on copy or numbers.
4. **Brand discipline.** Your `design/<brand>.tokens.yaml` only. One accent per page, flat, document-first.
   Illustrative ≠ executed — label it.
5. **Logo gate.** Named customers stay behind a "pending permission" caption until
   `config.logos.permission_status: cleared`. `pitch validate --export` BLOCKs an external send while
   pending.
6. **Honest gaps.** Open items (team names, advisor clearance, etc.) are surfaced as flagged WARNs —
   never silently filled.
