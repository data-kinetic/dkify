# Process: faq

**Skill:** `/pitch.faq` · **Goal:** Generate the investor FAQ — objection handling on valuation, win rate, LTV:CAC, the forecast, use of funds, why-now, dilution, and open diligence items.

## Steps
1. Ensure the upstream feed is current: `/gtm.validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch faq` → `outputs/series-a/faq.md`.
3. Reconcile: `/pitch.validate` (figures), `/pitch.validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm.validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
