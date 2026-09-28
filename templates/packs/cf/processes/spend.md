# Process: spend

**Command:** `/cf-spend` · **Goal:** categorize and analyze a period's spend.

## Inputs
- A current store (`/cf-sync`). Optional period `YYYY-MM` (default: latest month in store).
- Categorization rules (`templates/rules.yaml`) and budgets (`config.yaml: spend.budgets_usd`).

## Steps
1. `.dk/.venv/bin/python -m cf spend [YYYY-MM]`. It:
   - categorizes outflows rules-first, then Plaid `personal_finance_category`;
   - rolls up by category (vs budget) and by vendor;
   - flags possible duplicates (same amount + vendor within 3 days);
   - writes `outputs/spend/<period>/{spend-report.md, by-category.csv, by-vendor.csv}`.
2. Report total spend, categories over budget, top vendors, duplicates.
3. To fix a miscategorization, add a rule to `templates/rules.yaml` and re-run.

## Output
- `outputs/spend/<period>/spend-report.md` + CSVs.

## Rules
- Rules win over Plaid's category; first match in file order wins.
- Confirm duplicates before treating them as errors.
- Idempotent per period.
