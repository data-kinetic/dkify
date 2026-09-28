# Process: reconcile

**Command:** `/cf-reconcile` · **Goal:** match bank deposits to expected financing inflows and
resolve the open items.

## Inputs
- A current store (`/cf-sync`).
- Expected inflows in `config.yaml: financing.safes`.

## Steps
1. `.dk/.venv/bin/python -m cf reconcile`. The matcher:
   - considers credits (Plaid amount < 0) in the store;
   - matches a known-amount inflow to a deposit by sender name first, then by amount within
     `financing.match.amount_tolerance_usd` AND date within `date_window_days`
     (largest amounts first; each deposit used once);
   - for unknown-amount inflows picks the deposit whose **sender name** matches and
     **recovers** the amount from it (never by date alone);
   - lists unmatched expected inflows and material unexplained deposits;
   - writes `outputs/reconciliation/reconciliation-<date>.md` (+ `latest.md`).
2. Read the **Key findings**: confirmed deposits, recovered amounts, documented-but-not-
   received tranches, and gaps.
3. Append an `R0xx` entry to `memory/decisions.md` and a cited row to `memory/sources.md`
   for each resolved item / conflict.
4. **Propose** updates to the upstream source-of-truth (e.g. close an open item, fix a
   total) — do not apply them silently.

## Output
- `outputs/reconciliation/reconciliation-<date>.md`; updated `memory/decisions.md`,
  `memory/sources.md`.

## Rules
- Match by sender name, or amount AND date both within tolerance — otherwise it's not a match.
- Recover amounts from deposits; never estimate.
- Cite `transaction_id` for every bank-derived figure.
