# Process: teaser

**Skill:** `/pitch-teaser` · **Goal:** Generate the one-page investor teaser — a short, forwardable summary of the ask, traction, and universe.

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch teaser` → `outputs/series-a/one-pager/teaser.md`.
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
