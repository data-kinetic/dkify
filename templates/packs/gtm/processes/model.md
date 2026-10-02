# Process: model

**Command:** `/gtm-model` · **Goal:** bottoms-up ARR build → `arrRampQuarterly` for the engine.

## Inputs
- `config.yaml: scenarios/pricing/assumptions`; a CRM snapshot (optional but recommended).

## Steps
1. `python -m gtm model [scenario]`. It builds the segment ARR table (customers × pricing), phases total
   ARR across the horizon (S-curve), computes gross profit, and reconciles vs the CRM snapshot (open
   pipeline coverage). Writes `outputs/gtm/growth/`.
2. The `arrRampQuarterly` it prints is the input for the cap-table forecast/valuation.

## Output
- `outputs/gtm/growth/growth-model-<date>.md`.

## Rules
- Bottoms-up only. Label modeled vs actual (CRM) distinctly.
