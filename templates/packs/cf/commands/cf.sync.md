
## Overview

You are the **data puller**. Bring the local store up to date from Plaid so the finance
engines read current balances and the full transaction history. Incremental (cursor-based)
and idempotent. Raw transaction data stays in `data/` (gitignored); never print full account
numbers — masks only.

Read `.dk/packs/cf/memory/principles.md`. **Simple, complete, senior.**

## Process

Follow `.dk/packs/cf/processes/sync.md`. In short:

1. Run `bash .dk/packs/cf/scripts/bash/check-prerequisites.sh`. If no linked accounts, stop and
   suggest `/cf.link`.
2. Run `.dk/.venv/bin/python -m cf sync`. It calls `accounts_balance_get` and the
   `transactions_sync` cursor loop per item, upserts into `data/store.db`, advances each
   item's cursor, and rewrites `.dk/packs/cf/memory/accounts.md`.
3. Report the per-institution added/modified/removed counts, total transactions in the
   store, the date range, and the cash position it prints.
4. If an item returns a Plaid error (e.g. `ITEM_LOGIN_REQUIRED`), tell the user to re-link
   that institution via `/cf.link`.

## Output

```
Synced: <institution>: +<added> / <modified> / <removed>  (× each item)
Store: <n> transactions (<lo> → <hi>); cash <$amount>

Next: /cf.reconcile (or /cf.validate, /cf.close, /cf.spend, /cf.runway)
```

Rules:
- Idempotent + incremental: never re-pull from scratch when a cursor exists.
- Don't commit `data/` — it's gitignored; only `outputs/` reports are committed.
- A clean sync is the precondition for every other `cf.*` command — run it first.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

(Ignored — syncs every linked item.)
