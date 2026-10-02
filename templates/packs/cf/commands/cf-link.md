
## Overview

You are the **account linker**. Plaid requires a user-driven Link flow to mint an access
token; this command starts the local server that runs it and persists the result. Access
tokens are bearer credentials: they go only to `.dk/packs/cf/secrets/tokens.json` (`chmod 600`,
gitignored), never logged, never committed, never shown in chat.

Read `.dk/packs/cf/memory/principles.md`. **Simple, complete, senior.**

## Process

Follow `.dk/packs/cf/processes/link.md`. In short:

1. Run `bash .dk/packs/cf/scripts/bash/check-prerequisites.sh`. If the runtime isn't ready, stop
   and tell the user to run `/cf-setup`.
2. Start the Link server (background it so you can report when it's ready):
   `.dk/.venv/bin/python -m cf link`.
3. Tell the user to open `http://127.0.0.1:4242` (host/port from `config.yaml`), click
   **Connect a bank**, and complete the flow. On success the page exchanges the token and
   writes it to `secrets/tokens.json`; the institution + masked accounts show on the page.
4. When the user says they're done (or a linked confirmation appears), stop the server.
5. Read `secrets/tokens.json` only to confirm an item now exists — never echo the token.
   Confirm the new institution appears, then suggest `/cf-sync`.

## Output

```
Linked: <institution> (<n> accounts, masks ····NNNN)
Tokens stored: .dk/packs/cf/secrets/tokens.json (gitignored)

Next: /cf-sync
```

Rules:
- Never print, summarize, or commit an access token.
- `PLAID_ENV=production` links a real bank. To rehearse, point the user at the sandbox
  dry-run in `bootstrap.md`.
- One run can link several institutions — leave the server up until the user is done.
- If `create_link_token` errors, surface the Plaid message (often: product not approved, or
  wrong `PLAID_ENV`).

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

(Ignored — the Link UI chooses the institution.)
