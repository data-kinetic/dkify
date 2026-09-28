# Process: dataroom

**Skill:** `/pitch-dataroom` · **Goal:** Generate the data-room index — a diligence map of every model + investor artifact, headline terms, and open items.

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch dataroom` → `outputs/series-a/data-room/INDEX.md`.
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
