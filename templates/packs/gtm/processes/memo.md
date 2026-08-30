# Process: memo

**Command:** `/gtm.memo` · **Goal:** the investment-case memo.

## Inputs
- The outputs of `/gtm.forecast`, `/gtm.model`, `/gtm.unitecon`, `/gtm.valuation`, `/gtm.usefunds`,
  `/gtm.round`; `config.yaml: market`; optionally the target universe.

## Steps
1. `python -m gtm memo [scenario]` assembles a data-rich draft (premise · opportunity · traction ·
   growth model · unit economics · valuation · ask/use of funds), every figure sourced.
2. **Sharpen the narrative** in the written file: the premise (fill the `TODO`), TAM/why-now, the
   efficiency thesis (with evidence), the moat, and the GTM. Mark unverified traction `[verify]`.
3. Run `/gtm.validate` before sharing.

## Output
- `outputs/gtm/investment-memo/investment-memo-<date>.md`.

## Rules
- No number the model didn't produce. Confirmed vs projected kept separate. One canonical raise.
