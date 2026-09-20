# Context — 001-pack-harness-catalog

**Opened:** 2026-09-14  
**Repo:** hydrogen (research only)  
**Implementation target:** dkify (`templates/packs`, `src/dkify/packs`, `src/dkify/execution`, Carbon only as a later consumer)

## Why this exists

A product wants one catalog and one execution surface for domain systems
(customer intelligence, cap table, GTM, ops) the way HarnessRouter offers one
API for agent CLIs (Codex, Claude Code, Goose). The domain systems already
exist as `.dk` packs. The missing slice is a shared contract so they can be
called, scheduled, and consumed without each pack growing a private HTTP
server and a private plugin story.

## Verified local evidence (2026-09-14)

- dkify pack registry: `src/dkify/packs/__init__.py` `available_packs()` scans
  `templates/packs/*/pack.yaml` and fails closed (`dk.pack.v1`).
- Shipped packs: `ci`, `cap`, `gtm`, `ops`, `cf`, `kw`, `pitch`, `connectors`.
- Shared services: `src/dkify/services.py` — one Postgres + on-demand Metabase
  under `~/.dk/services/`; provision key is `<project>/<pack>`.
- Execution worker already exists: `src/dkify/execution/` (`dk.execution.v1`)
  but `COMMANDS` is only `dk.specify|clarify|plan|tasks|implement`.
- Carbon `POST /orgs/:orgId/harness/runs` is `dk.run.v1` **ingest + scorecards**,
  not pack execution.
- `dkify/harnesses.py` is IDE MCP-install targets (Cursor, VS Code, …), not
  domain packs.
- Pack commands already render per agent via `INTEGRATIONS.*.render_command`
  (`scaffold/artifacts.py`).
- `ci` bootstrap already calls itself a customer-intelligence **harness** and
  already uses machine-global Postgres/Metabase.
- `gtm.targets` already consumes CI through
  `dk_runtime.connectors.customer_intelligence` (HTTP then artifacts).
- `pitch` consumes `gtm` via `requires.consumes: [gtm]`.
- `cap` consumes `cf` the same way.

## External evidence

- UHP current version `2026-09-12` (draft). Task surface is OpenAI
  Responses-compatible. Optional Harness Plugins = Agent Plugins `1.0.0`
  (`plugin.json` + `mcp.json` + `skills/`).
- HarnessRouter CE latest observed release around `v0.17.1` (2026-09-13).
  Plugin capability on the running CE gateway was **not** verified Full-class
  at the 2026-09-12 protocol merge; do not claim 74/74.
- Independent SuperQode public measure: Core 40/40, not Full.

## Constraints carried from dkify

- No new runtime dependency without a stated trade (`jsonschema` stays
  dev-only; pack validation is hand-rolled).
- Secrets never under `.dk/`; plugin export omits credentials and records
  the omission.
- Command names are namespaced `<slug>.`.
- One interpreter: `.dk/.venv`. Packs must not grow a second venv.
- `additionalProperties: false` on manifests — a typo must be louder than
  silence.
