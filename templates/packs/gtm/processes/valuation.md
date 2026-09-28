# Process: valuation

**Command:** `/gtm-valuation` · **Goal:** ARR × multiple reconciled to the round.

## Steps
1. `python -m gtm valuation`. M24 ARR (anchor scenario) × forward multiple = implied valuation; ±20% ARR
   sensitivity; reconcile vs the round post-money within a ±15% band (mirrors the engine `reconcile`).
2. Report implied vs round and the verdict. For exact cap-table impact, see your cap-table engine.

## Output
- `outputs/gtm/valuation/valuation-<date>.md`.

## Rules
- Outside ±15% → surface it (see `/gtm-round` for financing options); the engine is canonical for the cap table.
