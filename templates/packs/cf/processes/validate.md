# Process: validate

**Command:** `/cf-validate` · **Goal:** check finance figures against bank actuals.

## Inputs
- A current store (`/cf-sync`).
- Claimed figures in `config.yaml: financing` (cash_expected_usd, monthly_burn_usd, executed
  inflow totals).

## Steps
1. `.dk/.venv/bin/python -m cf validate`. It:
   - sums depository balances → actual cash; reuses `cf-runway` for actual burn; reuses
     `cf-reconcile` for bank-matched financing inflows;
   - assigns each check a severity (OK ≤2%, LOW ≤10%, MEDIUM ≤25%, HIGH >25%);
   - writes `outputs/validation/fundraising-validation-<date>.md` (+ `latest.md`).
2. Walk through any check above OK with claimed vs actual.
3. For material drift, log an `R0xx` decision and propose the upstream correction.

## Output
- `outputs/validation/fundraising-validation-<date>.md`.

## Rules
- Reports drift; never rewrites the upstream source-of-truth docs.
- The inflow check depends on the matcher — run `/cf-reconcile` alongside.
