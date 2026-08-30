# Process — `/ci.dashboard` (Metabase provisioning)

Turn the materialized Postgres read model into three Metabase boards — a Cliff Map, a Call List, and
Company Rollups — programmatically and idempotently. Read `.dk/packs/ci/memory/principles.md`.

## Prerequisites
- Shared services up: `dkify services up metabase` (machine-global Postgres + Metabase) — there is no
  per-harness docker-compose.
- DB provisioned for this project: `dkify services provision <project> ci`.
- Data materialized: `/ci.materialize` (a live `is_live=true` snapshot).

## How it works (`runtime/ci/metabase.py`)
Stdlib-only Metabase REST client (find-or-create):
1. **Session** — `GET /api/session/properties`; if not set up, generate a complexity-compliant password,
   `POST /api/setup` to create the admin (`dashboard.admin_email` / `METABASE_ADMIN_EMAIL`), and append
   `METABASE_ADMIN_EMAIL` / `METABASE_ADMIN_PASSWORD` to `.env.local`. Otherwise `POST /api/session`.
2. **Database** — find-or-create the `CI` Postgres connection (host/port from `config.yaml: db.metabase_*`;
   creds from `db.user` + the `db.password_env`, i.e. `CI_DB_PASSWORD`).
3. **Cards** — find-or-create (update on re-run) one native-SQL question per metric, each pinned to the
   live snapshot.
4. **Dashboards** — find-or-create the three boards; `PUT /api/dashboard/:id` lays the cards on the grid.

## Steps
1. `python -m ci dashboard`.
2. On first run, note the printed admin password (also appended to `.env.local`). Open the Metabase URL.
3. Confirm all three boards render and the headline numbers match the live snapshot.
4. Re-run any time after `/ci.materialize` — idempotent (reuses the DB connection, cards, and dashboards).

## The three boards
- **Cliff Map** — drugs by months-to-LOE × revenue-at-risk (the at-risk universe at a glance).
- **Call List** — ranked targets (composite) + the top-3 fitting BehaviorLabs service pitch each.
- **Company Rollups** — per-company archetype, cliff exposure, and BL fit score.

## Guardrails
- Admin password lives only in `.env.local` (gitignored); never logged or committed (except the one-time
  creation notice).
- Cards are read-only SQL pinned to the live snapshot; provisioning never mutates the `ci` tables.
- To change a card/board, edit the specs in `metabase.py` and re-run — the PUT updates in place.
- Needs a materialized live snapshot first (`/ci.materialize`); re-run after each materialize to refresh.
