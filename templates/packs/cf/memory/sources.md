# Reconciliation Sources

> Where each reconciled figure comes from. This file records the **bank-side** provenance:
> which Plaid item/account/transaction each reconciliation conclusion rests on.
> Written/updated by `/cf-reconcile`.

## Source systems

| Source | Via | Status | Notes |
|---|---|---|---|
| Bank accounts + transactions | Plaid (`PLAID_ENV=production`) | _not yet linked_ | Link with `/cf-link`, pull with `/cf-sync`. |
| Financing facts (expected inflows) | `config.yaml: financing.safes` | LOCAL | Expected financing inflows; the roster reconcile checks the bank against. |
| Baseline figures (cash / burn) | `config.yaml: financing` | LOCAL | Cash + burn baseline — checked vs actuals by `/cf-validate`. |

## Reconciled findings

> One row per resolved item, written by `/cf-reconcile`. Each cites the Plaid `transaction_id`.

| Item | Expected | Bank match | Status |
|---|---|---|---|
| _none yet_ | | | |
