# Process — `/gtm.dashboard` (Metabase provisioning)

Turn the published Postgres tables into two Metabase dashboards — an investor board and an internal "GTM
Ops" board — programmatically and idempotently.

## Prerequisites
- Shared services up: `dkify services up metabase` (machine-global Postgres + Metabase) — there is no
  per-harness docker-compose.
- DB provisioned for this project: `dkify services provision <project> gtm`.
- Data published: `/gtm.publish` (writes the tables, stamped with `run_date`).

## How it works (`runtime/gtm/metabase.py`)
Stdlib-only Metabase REST client (find-or-create):
1. **Session** — `GET /api/session/properties`; if not set up, generate a complexity-compliant password,
   `POST /api/setup` to create the admin (`dashboard.admin_email` / `METABASE_ADMIN_EMAIL`), and append
   `METABASE_ADMIN_EMAIL` / `METABASE_ADMIN_PASSWORD` to `.env.local`. Otherwise `POST /api/session`.
2. **Database** — find-or-create the `GTM` Postgres connection (host/port from `config.yaml: db.metabase_*`;
   creds from `db.user` + the `db.password_env`).
3. **Cards** — find-or-create (update on re-run) one native-SQL question per metric. Every query pins to
   the newest run: `WHERE run_date = (SELECT max(run_date) FROM <table>)`.
4. **Dashboards** — find-or-create the two boards; `PUT /api/dashboard/:id` lays the cards on the 24-col grid.

## Steps
1. `python -m gtm dashboard`.
2. On first run, note the printed admin password (also in `.env.local`). Open the Metabase URL.
3. Confirm both boards render and the headline numbers match `/gtm.memo`.
4. Re-run any time after `/gtm.publish` — idempotent (reuses the DB connection, cards, and dashboards).

## The two boards
- **<site_name> — Investor**: scorecards (confirmed ARR, Base M24 ARR, win rate, blended GM, LTV:CAC,
  addressable accounts + revenue), ARR ramp, scenario ladder, motion mix, round options, unit econ.
- **GTM Ops**: target-account worklist, accounts by tier + archetype, ARR ramp by scenario, scenario
  headcount plan, use of funds, pipeline.

## Guardrails
- Admin password lives only in `.env.local` (gitignored); never logged or committed.
- Cards are read-only SQL; provisioning never mutates the GTM tables.
- To change a card/board, edit the specs in `metabase.py` and re-run — the PUT updates in place.
