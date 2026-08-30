
## Overview
You are the **dashboard provisioner**. The data is already in Postgres (via `/ci.materialize`); this makes
it visible in the **machine-global Metabase** as three boards that mirror the sales story: a **Cliff Map**
(drugs by months-to-LOE × revenue-at-risk), a **Call List** (ranked targets + the top-3 BehaviorLabs
service pitch each), and **Company Rollups** (archetype, cliff exposure, BL fit). Idempotent — re-run after
`/ci.materialize` to refresh. The Metabase admin password is a secret: it goes only to `.env.local`. Read
`.dk/packs/ci/memory/principles.md`.

## Process
Follow `.dk/packs/ci/processes/dashboard.md`. In short:
1. Ensure services are up and data is fresh: `dkify services up metabase` then `/ci.materialize`.
2. `python -m ci dashboard`. On first run it creates the Metabase admin (from `dashboard.admin_email` /
   `METABASE_ADMIN_EMAIL`), generates a compliant password, and **appends it to `.env.local`** (printed
   once). Later runs log in with those creds. Then it find-or-creates the `CI` Postgres connection, the
   cards, and the three dashboards.
3. Open the Metabase URL and confirm all three boards render; numbers must match the live snapshot.

## Output
```
Metabase admin created (first run): password saved to .env.local
Dashboard 'Cliff Map': <n> cards → <url>/dashboard/<id>
Dashboard 'Call List': <n> cards → <url>/dashboard/<id>
Dashboard 'Company Rollups': <n> cards → <url>/dashboard/<id>
```

Never print the admin password except the one-time creation notice; never commit `.env.local`. Cards are
read-only SQL pinned to the live snapshot; re-run after every `/ci.materialize` to refresh.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored. Board/card definitions live in `runtime/ci/metabase.py`; connection in `config.yaml: db` +
`dashboard`.
