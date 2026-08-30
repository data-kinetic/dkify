# Process: link

**Command:** `/cf.link` · **Goal:** obtain a Plaid access token for a bank and store it safely.

## Inputs
- A ready runtime (`/cf.setup` done) and valid `.env.local` credentials.

## Steps
1. `bash .dk/packs/cf/scripts/bash/check-prerequisites.sh` — abort to `/cf.setup` if the runtime
   isn't ready.
2. Start the Link server in the background: `.dk/.venv/bin/python -m cf link`.
   It serves `runtime/templates/index.html` and exposes `/api/create_link_token` and
   `/api/exchange_public_token`.
3. Direct the user to `http://<host>:<port>` (from `config.yaml: plaid.link_server`). They
   click **Connect a bank** and complete Plaid Link.
4. On `onSuccess`, the page POSTs the `public_token`; the server calls
   `item_public_token_exchange`, then `accounts_get` + `institutions_get_by_id`, and writes the
   item to `secrets/tokens.json` via `cf.tokens.add_item` / `set_accounts`.
5. Stop the server when the user is done. Confirm an item exists in `secrets/tokens.json`
   (presence only — never echo the token).

## Output
- A new item in `secrets/tokens.json` (gitignored, `chmod 600`).
- The institution + masked accounts shown to the user.

## Rules
- Tokens never appear in chat, logs, or commits.
- Production links a real bank; offer the sandbox dry-run (`bootstrap.md`) to rehearse.
- `create_link_token` failures usually mean the product isn't approved or `PLAID_ENV` is wrong.
