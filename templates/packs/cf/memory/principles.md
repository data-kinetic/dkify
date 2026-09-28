# cf — principles

> Canonical rules for the corporate-finance harness. Every `cf.*` command reads this.
> The bar — **simple, complete, senior** — plus rules specific to handling live bank data
> via Plaid.

## The Bar

1. **Simple** — board- and auditor-ready reports. No jargon the reader doesn't need.
2. **Complete** — every figure reconciled or explicitly flagged; no silent gaps.
3. **Senior** — would a CFO / auditor / lead investor trust this reconciliation?

## Data-integrity rules (non-negotiable)

1. **The bank is ground truth for cash movement.** Every reconciled figure traces to a
   Plaid `transaction_id` + `account_id` (and the `item_id`), or to a balance read from
   `accounts_balance_get`. Never assert a number Plaid did not return.
2. **Never force a match.** A deposit and an expected financing inflow match only when amount
   (within `financing.match.amount_tolerance_usd`) AND date (within `date_window_days`)
   agree, or when the sender name matches. Everything else is `unmatched` or `ambiguous` —
   surfaced, never silently paired.
3. **Flag gaps loudly.** Unmatched financing events, unmatched deposits, and unknown amounts
   are reported as open items, never dropped, never guessed.
4. **Documents vs bank conflicts get logged.** When the source documents disagree with the
   bank, record it in `memory/decisions.md` as an `R0xx` decision. Propose the fix; do not
   silently rewrite the upstream source-of-truth artifacts.
5. **Recover, don't invent.** An unknown amount is recovered *from* the matching bank
   deposit, with the `transaction_id` cited — never estimated.

## Security rules (non-negotiable)

1. **Tokens are bearer credentials.** `access_token`s live only in `secrets/tokens.json`
   (`chmod 600`, gitignored). Never commit, log, or print them.
2. **No secrets in logs or reports.** Never write tokens or full account numbers; use the
   Plaid account `mask` (last 4) only.
3. **Raw bank data stays local.** The transaction cache (`data/`) is gitignored. Only the
   derived `outputs/` reports are committed (assumes a private repo; see `config.yaml: privacy`).
4. **Production is real money.** `PLAID_ENV=production` reads real accounts. Treat every
   run as touching live financial data.

## Process rules

- **Idempotent.** Re-running a command for a period overwrites that period's report cleanly;
  it never appends duplicates. `cf-sync` is incremental (cursor-based) and upserts.
- **Template-driven.** Every report is built from a `.dk/packs/cf/templates/*` file, so the
  reconciliation / close / spend / runway outputs stay consistent over time.
- **Sync before you reconcile.** `cf-reconcile`, `cf-validate`, `cf-close`, `cf-spend`,
  and `cf-runway` all read the local store; run `cf-sync` first so it is current.
- **Record surprises** in `memory/lessons.md`.
