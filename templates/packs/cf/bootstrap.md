# .dk/packs/cf — bootstrap

Read this once before running any `cf.*` command.

## What this is

A spec-driven harness that connects your company's **real bank accounts via Plaid** and turns
the feed into reconciliations and finance reports. It follows the dkify pack conventions: a
`config.yaml`, a `memory/` log, bash helpers, a `principles.md` bar, and slash commands
(`/cf-setup`, `/cf-link`, ...).

The one difference from a pure-bash pack: `.dk/packs/cf` has a **Python runtime** (`runtime/`)
because Plaid ships an SDK, not a CLI. The commands are still the orchestration layer; they
shell out to the runtime (`python -m cf <subcommand>`).

## Layout

```
.dk/packs/cf/
├── config.yaml        # accounts, Plaid settings, expected financing inflows, spend budgets
├── memory/            # principles, linked accounts, sources, decisions, lessons
├── processes/         # one .md per command: the steps it follows
├── templates/         # one .md per report shape + rules.yaml (spend categories)
├── runtime/           # PYTHON Plaid integration (cf/* modules + Link page)
├── secrets/           # access tokens + cursors — GITIGNORED
├── data/              # SQLite cache of accounts + transactions — GITIGNORED
└── scripts/bash/      # common.sh, setup-runtime.sh, check-prerequisites.sh, verify-folder.sh
```

Reports are written to the repo-root `outputs/` folder.

## First run

1. **`/cf-setup`** — installs the Plaid SDK into the project's one interpreter (`.dk/.venv`,
   built by `.dk/scripts/bash/setup-runtime.sh`). One-time; there is no per-pack venv.
2. **`/cf-link`** — opens a local page (`http://127.0.0.1:4242`) running Plaid Link. Connect
   the operating account; the access token is exchanged and saved to `secrets/tokens.json`.
3. **`/cf-sync`** — pulls balances + transactions into `data/store.db`.
4. **`/cf-reconcile`** — matches deposits to the expected financing inflows in
   `config.yaml: financing.safes`; writes a report and resolves open items (documented-but-
   unconfirmed tranches, unknown amounts) from actual deposits.
5. Then any of **`/cf-validate`**, **`/cf-close`**, **`/cf-spend`**, **`/cf-runway`**.

## Testing safely first

`PLAID_ENV=production` in `.env.local` reads **real** accounts. To rehearse the full flow
without a real bank, temporarily set `PLAID_ENV=sandbox` (with a Plaid **sandbox** secret) and
link a Plaid test institution in `/cf-link` — the Link page, token exchange, sync, and
reconcile all work identically against sandbox data. Switch back to production when ready.

## The bar

Read [`memory/principles.md`](./memory/principles.md). In short: the bank is ground truth for
cash movement; never force a match; flag every gap; never print or commit tokens or raw data;
every reconciled figure cites a Plaid `transaction_id`.
