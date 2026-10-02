# Process: runway

**Command:** `/cf-runway` · **Goal:** forecast cash runway from actual burn.

## Inputs
- A current store (`/cf-sync`). Optional `--months N` (trailing window, default 6).

## Steps
1. `.dk/.venv/bin/python -m cf runway [--months N]`. It:
   - sums monthly outflows and operating inflows (excludes financing / transfers via
     `cf.categorize`) → monthly net burn;
   - averages burn over the window; runway = current cash / burn; projects a cash-out date;
   - writes `outputs/runway/runway-forecast-<date>.md` (+ `latest.md`).
2. Report cash, burn, runway months, cash-out date; cross-check cash vs the baseline.
3. Flag any negative-burn month (net cash in) — usually a financing inflow leaking through.

## Output
- `outputs/runway/runway-forecast-<date>.md`.

## Rules
- Burn is operating-only; never let a financing inflow flatter it.
- Reconcile against `/cf-validate` before quoting runway.
- Idempotent.
