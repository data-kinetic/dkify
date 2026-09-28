# Process: team

**Skill:** `/pitch-team` · **Goal:** Generate the team page — leadership + raise-funded hires + advisors. Unknown names are flagged `[NEEDS NAME]` (surfaced, not silently filled).

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch team` → `outputs/series-a/team/bios.md`.
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
