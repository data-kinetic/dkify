
## Overview
One-time setup for the customer-intelligence harness: build the Python runtime, provision a `ci` database
on the **machine-global** shared Postgres, apply the harness schema, and check the agentic prerequisites
(the `claude` CLI + the source API keys). Postgres + Metabase are shared services managed by
`dkify services` — there is no per-harness docker-compose. Run before `/ci-run`.

## Process
1. Install the runtime into the project's one interpreter (it imports the shared `dk_runtime` base):
   ```
   bash .dk/scripts/bash/setup-runtime.sh
   ```
   That script owns `.dk/.venv` — the interpreter `.dk/make/common.mk` names in `DK_VENV` and the one
   every suite runs under. It discovers each pack's `runtime/` from disk, so ci needs no entry anywhere.
   Do NOT `python3 -m venv` under `runtime/`: a second venv means `make test` gates on a different
   interpreter than the one that produced the figures.
2. Bring up shared Postgres and provision this project's DB:
   ```
   dkify services up postgres
   dkify services provision <project> ci
   ```
   This publishes the Postgres connection to `~/.dk/services/services.yaml`. Put `CI_DB_PASSWORD` in the
   repo-root `.env.local`. If Postgres isn't available, the runtime falls back to SQLite
   (`.dk/packs/ci/data/ci.db`) and the deterministic DAG still runs.
3. Apply the schema + check prerequisites: `python -m ci setup`. It applies `db/init` to the provisioned
   DB, confirms the `claude` CLI is on PATH (the agentic `acquire`/`deck` stages shell out to it; falls
   back to `ANTHROPIC_API_KEY` if absent), and verifies `SEC_USER_AGENT` / `NCBI_API_KEY` /
   `OPENFDA_API_KEY` are set for the acquire stages. The agentic stages need Claude Code 2.1.221 or
   newer. Each call runs isolated from your personal Claude config: no user settings, plugins, hooks,
   MCP servers, `CLAUDE.md` or auto-memory, and no tools. Below that version, setup reports it as
   refused and those stages GAP until `claude update`.

## Output
```
Setup: .dk/.venv ready, schema applied
Database: <postgres (provisioned) | sqlite fallback>
Agentic: claude CLI <on PATH, Claude Code ≥ 2.1.221 | refused: older than 2.1.221 | missing — using ANTHROPIC_API_KEY>; source keys <ok | missing: …>
Next: /ci-run
```

Idempotent — `setup-runtime.sh`, `dkify services up`/`provision` and `ci setup` are all safe to re-run.
Don't block on services; SQLite is a valid fallback for the deterministic DAG — just say which DB is
active and which agentic prerequisites are missing.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored.
