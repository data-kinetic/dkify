# Process: termsheet

**Skill:** `/pitch.termsheet` · **Goal:** Generate the term-sheet skeleton — economic terms reconciled to the ledger; legal terms bracketed for negotiation.

## Steps
1. Ensure the upstream feed is current: `/gtm.validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch termsheet` → `outputs/series-a/term-sheet/term-sheet.md`.
3. Reconcile: `/pitch.validate` (figures), `/pitch.validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm.validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
