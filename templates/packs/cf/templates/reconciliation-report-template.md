# Reconciliation — financing inflows vs bank

**{{COMPANY}} · generated {{DATE}} · financing as-of {{AS_OF}} · confidential**

> Built by `/cf-reconcile`. Every match cites a Plaid `transaction_id`. The bank is ground
> truth for cash movement; nothing here is forced — see `.dk/packs/cf/memory/principles.md`.

## Summary

| | |
|---|---|
| Transactions in store | {{N_TXN}} |
| Deposits (credits) considered | {{N_DEPOSITS}} |
| Cash position (depository balances) | {{CASH}} |
| Inflow tranches matched | {{N_MATCHED}} |
| Expected inflows unmatched | {{N_UNMATCHED_SAFES}} |
| Unexplained deposits (material) | {{N_UNMATCHED_DEPOSITS}} |

## Key findings

{{DISCREPANCY}}

## Matched financing deposits

{{MATCHED_TABLE}}

## Recovered amounts (unknown-amount inflows)

{{RECOVERED_TABLE}}

## Unmatched expected inflows

> Money the docs say should have arrived, not found in the synced feed. Either it pre-dates
> available history, landed in an unlinked account, or never arrived — investigate each.

{{UNMATCHED_SAFES}}

## Unexplained deposits

> Material credits not tied to a known financing event. Could be revenue, a loan, or an
> unrecorded investment — classify each before close.

{{UNMATCHED_DEPOSITS}}

## Next

- Log conflicts as `R0xx` in `.dk/packs/cf/memory/decisions.md`.
- Propose (don't silently apply) the resulting updates to the upstream source-of-truth.
- Re-run after the next `/cf-sync` to pick up newly settled deposits.
