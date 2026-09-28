# Process — `/ci-sync` (World Model → HubSpot CRM egress)

Push the World Model to HubSpot — the ONLY stage that writes externally. **OFF / dry-run by default.** Read
`.dk/packs/ci/memory/principles.md` first.

## What it pushes (from the live snapshot)
- **Companies** — HubSpot company, unique key `ci_ticker`.
- **Drugs** — custom object `ci_drug`, unique key `ci_target_id`, associated to its company.
- **Contacts** — HubSpot contact, unique key `ci_person_key`, **named-only**, associated to company (+drug).

## Dry-run-first safety
By default it prints what it WOULD upsert (would-upsert counts) + writes an audit, with **NO external
write**. A real push requires **ALL THREE**: `--commit` **AND** `CI_HUBSPOT_ENABLE=1` **AND** a
`HUBSPOT_TOKEN`. A `--commit` missing the enable flag or the token stays a dry-run.

## Idempotency
Upserts are keyed on the unique idempotency properties (`ci_ticker` / `ci_target_id` / `ci_person_key`),
so a double-run leaves zero residual diff. Only `ci_*` managed properties are written — human-edited
fields merge, never clobber. Named-only people: GAP / unverifiable affiliations are dropped at the CRM
boundary, so no fabricated contact reaches the CRM.

## Steps
1. `python -m ci sync` — dry-run: prints the diff + writes the audit, no external write. Confirm the
   counts.
2. `python -m ci sync --commit` — the real upsert, ONLY with `CI_HUBSPOT_ENABLE=1` + a `HUBSPOT_TOKEN`
   set; otherwise it stays a dry-run.
3. Report the dry-run counts, or on `--commit` the upsert results.

## Prerequisites
- The live snapshot (`/ci-materialize` first) — it reads the materialized World Model.
- For a real push: `--commit` + `CI_HUBSPOT_ENABLE=1` + `HUBSPOT_TOKEN`. Egress is allow-listed to
  `api.hubapi.com`; the token comes from your secrets manager, never hard-coded.

## Failure handling
- **Dry-run is the safe default** — confirm the would-upsert counts before `--commit`; a `--commit`
  without the enable flag + token writes nothing.
- **Idempotent** — re-running upserts the same keys; a double-run residual-diff is zero.
- **Reads the live snapshot** — re-sync after `/ci-materialize` to push fresh data.
