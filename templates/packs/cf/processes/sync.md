# Process: sync

**Command:** `/cf-sync` · **Goal:** bring the local store current from Plaid.

## Inputs
- ≥1 linked item in `secrets/tokens.json`.

## Steps
1. `bash .dk/packs/cf/scripts/bash/check-prerequisites.sh` — abort to `/cf-link` if nothing
   linked.
2. `.dk/.venv/bin/python -m cf sync`. Per item it:
   - calls `accounts_balance_get` → upserts balances into `data/store.db`;
   - runs the `transactions_sync` cursor loop (`added`/`modified` upserted, `removed` deleted),
     advancing the per-item cursor in `secrets/tokens.json` after each page;
   - rewrites `.dk/packs/cf/memory/accounts.md` from the store.
3. Report per-item added/modified/removed, total transactions, date range, cash position.

## Output
- Updated `data/store.db` (gitignored) and `.dk/packs/cf/memory/accounts.md`.

## Rules
- Incremental: resume from the stored cursor; never full-refresh when one exists.
- Idempotent upserts keyed by `transaction_id` / `account_id`.
- A Plaid item error (`ITEM_LOGIN_REQUIRED`, etc.) → re-link via `/cf-link`.
