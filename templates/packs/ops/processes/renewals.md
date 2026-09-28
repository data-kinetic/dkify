# Process — `/ops-renewals` (what falls due)

One list of everything expiring across all three ledgers, soonest first: vendor contract
terms, insurance expiry dates, annual reports and franchise tax. Run it monthly.

Three separate reports is how the one in the middle gets skipped, which is the whole reason
this command merges them.

## Steps

1. `PYTHONPATH=.dk/packs/ops/runtime:.dk/runtime-base:.dk/shared \`
   `  .dk/.venv/bin/python -m ops renewals`
2. Work the list top down. Anything marked `OVERDUE` is a date that has already passed on a
   record still marked active — that is either a lapse or a stale ledger row, and both need
   an edit today.
3. For a vendor row, the `Nd notice` and `auto-renews` annotations are the decision date, not
   the term end: a 60-day notice period on an auto-renewing contract means the choice has to
   be made two months before the date printed beside it. `0d notice` and no annotation at all
   are different answers — the first is a contract cancellable up to the day it renews, the
   second is a `renewal_notice_days` nobody has looked up. Look it up.
4. Edit the ledger to reflect what you did (renewed, cancelled, re-quoted), then `/ops-facts`.

## The window

90 days, set by `windows.expiring_days` in `config.yaml`. It is deliberately longer than the
longest renewal-notice period in the vendor book — a window shorter than the notice period
would surface a renewal only after the chance to cancel it had passed. If a contract with a
longer notice period is added, widen the window in the same commit.

## Guardrails

- A policy with no `expiry_date` can never appear in this list. `ops facts` warns about
  exactly that; do not let the warning stand — cover that lapses silently is the failure the
  insurance ledger exists to prevent.
- `--today` exists for reproducing a dated review, not for looking further ahead. To look
  further ahead, change the window.
