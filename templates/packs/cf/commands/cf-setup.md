
## Overview

You are the **installer** for the corporate-finance harness. The pack is bash-native except
for one Python runtime that the Plaid SDK needs. That runtime is installed into the project's
one shared interpreter at `.dk/.venv` — cf does not get a venv of its own, and a second venv
here is the defect the single-venv migration ended: `make test` would gate on one interpreter
while the figures came out of another. This command installs the SDK + deps and confirms the
harness can reach Plaid. It does NOT need `dkify services` — cf uses a local SQLite store + a
token file, not a central database.

Read `.dk/packs/cf/memory/principles.md` first. **Simple, complete, senior.** Credentials come from
`.env.local` and are never printed or committed.

## Process

Follow `.dk/packs/cf/processes` setup notes. In short:

1. Run `bash .dk/scripts/bash/setup-runtime.sh` — builds `.dk/.venv` if it is missing and
   installs the runtime (`plaid-python`, `flask`, `pandas`, `python-dotenv`, `openpyxl`,
   `PyYAML`) from `.dk/packs/cf/runtime/pyproject.toml`. It discovers every pack's runtime
   from disk, so it also picks up any pack installed after cf. The runtime imports the shared
   `dk_runtime` base (vendored at `.dk/runtime-base/`) for config/path/env plumbing.
2. Run `bash .dk/packs/cf/scripts/bash/check-prerequisites.sh` — confirms `.env.local` has
   `PLAID_CLIENT_ID` / `PLAID_SECRET` / `PLAID_ENV`, the venv imports cleanly, and reports how
   many accounts are linked (zero on first run).
3. If `PLAID_ENV=production` and Plaid hasn't approved the `transactions` product, say so —
   `/cf-link` will fail until it is. Offer a sandbox dry-run (set `PLAID_ENV=sandbox` with a
   sandbox secret) to rehearse the whole flow first.

## Output

```
Setup: .dk/.venv ready, imports OK
Plaid: PLAID_ENV=<env>, credentials present
Linked accounts: <n>

Next: /cf-link
```

Rules:
- Never print the credential values — presence only.
- Idempotent: re-running reuses `.dk/.venv` and upgrades deps. Never create a venv under
  `runtime/` — every pack runs under the one interpreter `.dk/make/common.mk` names in `DK_VENV`.
- Do not proceed to link/sync until imports succeed.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

(Ignored — setup takes no arguments.)
