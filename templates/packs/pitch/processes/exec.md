# Process: exec

**Skill:** `/pitch.exec` · **Goal:** Generate the executive summary — a 2-page investor summary (ask, why-now, traction, model, use of funds, round), every figure from the gtm ledger.

## Steps
1. Ensure the upstream feed is current: `/gtm.validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch exec` → `outputs/series-a/exec-summary.md`.
3. Reconcile: `/pitch.validate` (figures), `/pitch.validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm.validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
