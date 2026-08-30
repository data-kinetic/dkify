
## Overview
One-time setup for the growth-model harness: build the Python runtime, bring up the **machine-global**
Metabase + Postgres services, and provision a `gtm` database for this project. Postgres + Metabase are
shared services managed by `dkify services` — there is no per-harness docker-compose. Run before `/gtm.crm`.

## Process
1. Install the runtime into the project's one interpreter (it imports the shared `dk_runtime` base):
   ```
   bash .dk/scripts/bash/setup-runtime.sh
   ```
   That script owns `.dk/.venv` — the interpreter `.dk/make/common.mk` names in `DK_VENV` and the
   one every suite runs under. It discovers each pack's `runtime/` from disk, so gtm needs no entry
   anywhere. Do NOT `python3 -m venv` under `runtime/`: a second venv means `make test` gates on a
   different interpreter than the one that produced the figures.
2. Bring up the shared dashboard services and provision this project's DB:
   ```
   dkify services up metabase
   dkify services provision <project> gtm
   ```
   This publishes the Postgres connection to `~/.dk/services/services.yaml`. Put `GTM_DB_PASSWORD` in the
   repo-root `.env.local`. If services aren't available, the runtime falls back to SQLite
   (`.dk/packs/gtm/data/gtm.db`) and the model still runs.
3. *(Optional, for `/gtm.crm` via CLI)* install + authenticate the CRM CLI (e.g. the HubSpot Agent CLI),
   or set `HUBSPOT_ACCESS_TOKEN` in `.env.local`. The CRM MCP is a no-install fallback.
4. Verify imports: `.dk/.venv/bin/python -c "import gtm, dk_runtime, pandas, sqlalchemy"`.

## Output
```
Setup: .dk/.venv ready, imports OK
Database: <postgres (provisioned) | sqlite fallback>
Metabase: <dashboard url>
Next: /gtm.crm
```

Idempotent — `setup-runtime.sh`, `dkify services up` and `provision` are all safe to re-run. Don't block on
services; SQLite is a valid fallback — just say which DB is active.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS
