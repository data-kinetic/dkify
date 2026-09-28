# Process: validate

**Skill:** `/pitch-validate` · **Goal:** Reconcile every pitch output to the gtm ledger — BLOCK on a superseded figure, a missing canonical headline, or the wrong raise entity; WARN on placeholders and a stale feed. Plus the logo export gate: `--export` BLOCKs an external send while customer permission is pending.

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch validate` (add `--export` to check external-send readiness).
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
