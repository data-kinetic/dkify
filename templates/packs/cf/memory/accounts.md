# Linked Accounts

> Registry of the Plaid Items linked to this harness. Written by `/cf.link` and refreshed
> by `/cf.sync`. **Identifiers only — never tokens.** Access tokens live in
> `secrets/tokens.json` (gitignored). Accounts are identified by institution + `mask`.

| Item | Institution | Account | Type / Subtype | Mask | Linked | Current |
|---|---|---|---|---|---|---|
| _none yet_ | | | | | | |

## Notes

- One row per Plaid **account** (an Item can expose several accounts).
- A Plaid item error (e.g. `ITEM_LOGIN_REQUIRED`) means re-link via `/cf.link`.
