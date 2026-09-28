# Spend — {{PERIOD}}

**{{COMPANY}} · {{RANGE}} · confidential**

> Built by `/cf-spend`. Outflows categorized by rules (`templates/rules.yaml`) then Plaid's
> personal-finance category. Budgets from `config.yaml: spend.budgets_usd`.

## Summary

| | |
|---|---|
| Total spend | {{TOTAL}} |
| Outflow transactions | {{N_TXN}} |

## By category (vs budget)

{{CAT_TABLE}}

## Top vendors

{{VENDOR_TABLE}}

## Possible duplicate charges

> Same amount + vendor within 3 days. Confirm or dispute each.

{{DUPES}}

## Notes

- Full breakdowns are in `by-category.csv` and `by-vendor.csv` alongside this report.
- To fix a miscategorization, add a rule to `.dk/packs/cf/templates/rules.yaml` and re-run.
