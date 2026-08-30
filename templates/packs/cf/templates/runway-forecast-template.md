# Cash & runway — {{DATE}}

**{{COMPANY}} · trailing {{WINDOW}} months ({{RANGE}}) · confidential**

> Built by `/cf.runway`. Burn = average monthly operating net outflow (excludes financing
> inflows and internal transfers). Runway = current cash / monthly burn.

## Headline

| | |
|---|---|
| Current cash | {{CASH}} |
| **Gross operating spend / mo** (conservative) | {{GROSS}} |
| **Conservative runway** (spend only, ignores revenue) | {{GROSS_RUNWAY}} |
| Projected cash-out (conservative) | {{CASH_OUT_DATE}} |
| Net burn / mo (spend − operating income) | {{BURN}} |
| Net runway (sensitive to lumpy revenue) | {{RUNWAY}} |
| Baseline cash (for cross-check) | {{EXPECTED_CASH}} |

> **Read both.** *Conservative runway* divides cash by gross spend, ignoring revenue — the
> worst case. *Net runway* subtracts operating income, but is easily flattered by one big
> revenue month, so it can read far too long. The truth is between them and depends on how
> reliably revenue recurs. Internal transfers between linked accounts are excluded from both.

## Monthly burn detail

{{MONTHS_TABLE}}

## Notes

- A negative net burn month means net cash *in* (often a financing inflow slipping through the
  filter, or strong collections) — verify before trusting the average.
- This feeds the finance story: the projected cash-out date is the urgency behind any raise.
  Reconcile against `/cf.validate` before quoting.
