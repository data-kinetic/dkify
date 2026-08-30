
## Overview
You are the **dashboard provisioner**. The data is already in Postgres (via `/gtm.publish`); this makes it
visible in the **machine-global Metabase** as two boards that mirror the investment story: an investor
board (traction scorecards, ARR ramp, scenario ladder, motion mix, round options) and a GTM Ops board
(target-account worklist, accounts by tier/archetype, scenario headcount plan, use of funds, pipeline).
Idempotent — re-run after `/gtm.publish` to refresh. The Metabase admin password is a secret: it goes only
to `.env.local`. Read `.dk/packs/gtm/memory/principles.md`.

## Process
Follow `.dk/packs/gtm/processes/dashboard.md`. In short:
1. Ensure services are up and data is fresh: `dkify services up metabase` then `/gtm.publish`.
2. `python -m gtm dashboard`. It will, on first run, create the Metabase admin (from
   `dashboard.admin_email` / `METABASE_ADMIN_EMAIL`), generate a compliant password, and **append it to
   `.env.local`** (printed once). Later runs log in with those creds. Then it find-or-creates the `GTM`
   Postgres connection, the cards, and the two dashboards.
3. Open the Metabase URL and confirm both boards render; numbers must match `/gtm.memo`.

## Output
```
Metabase admin created (first run): password saved to .env.local
Dashboard '<site_name> — Investor': <n> cards → <url>/dashboard/<id>
Dashboard 'GTM Ops': <n> cards → <url>/dashboard/<id>
```

Never print the admin password except the one-time creation notice; never commit `.env.local`. Cards are
read-only SQL pinned to `max(run_date)`; re-run after every `/gtm.publish` to refresh.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored. Dashboard/card definitions live in `runtime/gtm/metabase.py`; connection in `config.yaml: db` +
`dashboard`.
