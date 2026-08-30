# Process: unitecon

**Command:** `/gtm.unitecon` · **Goal:** gross margin, LTV, CAC, payback.

## Steps
1. `python -m gtm unitecon [scenario]`. Margins from `config.yaml: pricing`; LTV from the gross-retention
   assumption; CAC from the configured spend store (trailing spend ÷ modeled customers, rough) or
   `[ASSUMPTION]`.
2. Report blended GM, LTV:CAC, payback; flag which inputs are assumptions.

## Output
- `outputs/gtm/unit-economics/unit-economics-<date>.md`.

## Rules
- CAC must cite its basis. Tighten it by tagging real sales+marketing spend in your spend store.
