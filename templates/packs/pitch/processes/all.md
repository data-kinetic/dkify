# Process: all

**Skill:** `/pitch-all` · **Goal:** Regenerate the entire Series A asset set — deck (HTML + PPTX) plus every supporting document — from the gtm ledger, in order. Run after /gtm-validate, then /pitch-validate.

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch all` writes the full set under `outputs/series-a/`. Follow with `/pitch-validate`.
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
