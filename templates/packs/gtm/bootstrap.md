# .dk/packs/gtm — bootstrap

Read once before running any `gtm.*` command.

## What this is

A growth-model / GTM / investment-case harness. It builds the **investment case**: a bottoms-up
growth/ARR model, unit economics, use of funds, scenarios, and a valuation-backed memo — sourced from
your CRM (pipeline), an optional bank/spend store (burn → CAC), the native pricing & scenario models in
`config.yaml`, and an optional cap-table engine (forecast + valuation). It persists key values to a
**database** with a **Metabase dashboard**.

## Layout

```
.dk/packs/gtm/
├── config.yaml     # CANONICAL business model: pricing matrix, scenarios, assumptions, use of funds, raise
├── memory/         # principles, decisions (G0xx), sources, lessons
├── processes/      # one .md per command
├── templates/      # report shapes
├── runtime/        # PYTHON (gtm/*) — model math + DB writes (imports the shared dk_runtime base)
├── data/           # CRM + target-universe snapshots + model cache — GITIGNORED
└── outputs/gtm/    # derived reports (committed in a private repo)
```

Copy `config.example.yaml` → `config.yaml` and fill in the placeholders before your first run.

## Services are machine-global

Postgres and Metabase are **not** per-harness any more — they are shared services managed by `dkify`:

```
dkify services up metabase          # bring up the shared Postgres + Metabase
dkify services provision <project> gtm   # provision a `gtm` database + role for this project
```

The runtime resolves the DB connection from env (`GTM_DB_*`) → `DK_PG_*` → `~/.dk/services/services.yaml`
→ the `db:` block in config, and falls back to a local SQLite file (`.dk/packs/gtm/data/gtm.db`) if Postgres is
unreachable. There is no `dashboard/docker-compose.yml` in this pack.

## First run

1. `/gtm-setup` — install the runtime into the shared `.dk/.venv` + bring up the shared Metabase +
   provision the `gtm` DB.
2. `/gtm-crm` — pull the CRM pipeline (read-only) → `data/hubspot-<date>.json`.
3. `/gtm-targets` *(optional)* — pull the named target universe to ground the key-account motion.
4. `/gtm-forecast` → `/gtm-model` → `/gtm-unitecon` → `/gtm-usefunds` → `/gtm-scenarios` → `/gtm-valuation` → `/gtm-round`.
5. `/gtm-memo` — synthesize the investment memo.
6. `/gtm-publish` — push key values to Postgres; `/gtm-dashboard` — open Metabase.
7. `/gtm-validate` — gate: every figure traces to a source; raise figures reconciled.

## The bar

Read [`memory/principles.md`](./memory/principles.md): every figure traces to a source; bottoms-up not
top-down; one canonical raise; reuse the cap-table engine; read-only CRM; raw data stays local.
