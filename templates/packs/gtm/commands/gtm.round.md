
## Overview
You are the **round modeller**. A bottoms-up Base case can be a full ~10× NTM-ARR price at the current
post-money but only ~4× the M24 build — so capital sizing and pricing are a real choice. Turn that into a
clear comparison: each financing structure → what it funds (which scenario), its dilution, founder
retention, and entry multiple on NTM and M24 ARR. Read `.dk/packs/gtm/memory/principles.md`. Do not invent round
terms — model the options in `config.yaml: round`; the pricing decision stays the founder's.

## Process
Follow `.dk/packs/gtm/processes/round.md`. In short:
1. Make sure the ladder is current: `/gtm.forecast` (the round model reads `forecast.scenarios()`).
2. `python -m gtm round` → `outputs/gtm/valuation/round-options-<date>.md`. It computes, per scenario, the
   24-mo GTM capital need (key-account hires + partner managers + platform/G&A) and, per option, the
   dilution / founder % / NTM+M24 multiple / whether the raise covers the scenario it funds.
3. Sanity-check: the "Hold" option should reproduce the canonical raise/post; founder-after should match
   the pro-forma. Flag any option whose raise is **short** of the scenario cost.

## Output
```
<n> options modeled (NTM <$>, M24 <$>)
Report: outputs/gtm/valuation/round-options-<date>.md
Next: /gtm.memo
```

Round terms are the founder's call — model, recommend, don't decide. Keep `round.founder_pct_pre` in sync
with the cap-table pro-forma. Entry multiples are on the Base case's NTM (M12) and M24 ARR.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored. Options + cost assumptions live in `config.yaml: round`.
