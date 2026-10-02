# Process: board

**Skill:** `/pitch-board` · **Goal:** Generate the board pack + the two-scenario one-pager — the board pre-read (recommendation, scenarios, use of funds, hires, open items) and the Base-vs-Aggressive comparison.

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch board` → `outputs/series-a/board/{board-pack.md, two-scenario-one-pager.md}`.
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
