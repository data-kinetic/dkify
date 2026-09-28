# Process: close

**Command:** `/cf-close` · **Goal:** month-end close for a period.

## Inputs
- A current store (`/cf-sync`). Optional period `YYYY-MM` (default: latest month in store).

## Steps
1. `.dk/.venv/bin/python -m cf close [YYYY-MM]`. It:
   - reconstructs opening/closing cash from current depository balances rolled backward over
     transaction movements (`balance_effect = -amount`);
   - sums inflows/outflows, categorizes outflows (`cf.categorize`);
   - checks the tie-out `opening + net == closing`;
   - writes `outputs/month-end/<period>/{close.md, close-checklist.md, balances.csv}`.
2. Confirm the tie-out passed. If not, investigate (unlinked account, unsettled pending) before
   declaring the period closed.
3. Walk the checklist; mark items needing the bank statement.

## Output
- `outputs/month-end/<period>/close.md`, `close-checklist.md`, `balances.csv`.

## Rules
- A failed tie-out blocks the close.
- Closing covers linked depository accounts only — flag missing accounts.
- Idempotent per period.
