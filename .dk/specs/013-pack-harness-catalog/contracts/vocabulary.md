# Contract: Vocabulary

The word “harness” is already overloaded. This file is normative for every
other document in `001-pack-harness-catalog`. A PR that uses these words
differently is a spec bug.

## Terms

| Term | Definition | Not |
|---|---|---|
| **Pack** | A `dk.pack.v1` directory. The catalog entry. Also called a **domain harness** in pack bootstrap copy. | An agent CLI. An IDE. A telemetry row. |
| **Slug** | `pack.yaml:slug`. Directory name. `[a-z][a-z0-9-]{1,31}`. | Display name. |
| **Command** | A namespaced verb `<slug>.<verb>` listed on the pack. | A `dk.*` pipeline command unless it is actually one. |
| **Verb** | The part after the first dot (`run`, `setup`). Passed to `python -m <package>`. | |
| **Runtime (agent)** | A CLI integration in `dkify.agents.INTEGRATIONS`. | A pack. |
| **Runtime (pack)** | `pack.yaml:runtime.package` — the Python module. | An agent. |
| **Run** | One invocation. Ledger `dk.run.v1`. | A scheduled definition. A pack. |
| **Session** | Opaque resume identity for a pack (`state.json`, snapshot id, agent session). | A UHP chat transcript unless the pack says so. |
| **Plugin** | An Agent Plugins `1.0.0` package **derived** from a pack. | A second manifest a human edits. |
| **Registration** | Catalog binding of a package to visibility, store, trust, and runtime policy. | The pack. The zip alone. |
| **Visibility** | `shared` \| `private` \| `community` — who may list/install. | Shared Postgres (that is D006). |
| **Store** | `dkify` \| `api` — where the registration and blob live. | The run executor. |
| **Skill** | One command body (`commands/<slug>.<verb>.md` or generated `SKILL.md`). | The pack. |
| **Catalog** | The list of available + installed packs and their commands. | The agent-runtime list in HarnessRouter. |
| **Read model** | The only surface another pack may consume. | Internal DAG tables. |
| **Scorecard ingest** | Carbon `POST /orgs/:orgId/harness/runs`. Observation. | Execution. |
| **Schedule** | A trigger that later creates a Run. | An executor. |

## Identifiers

| Kind | Form | Example |
|---|---|---|
| Pack id | `dk.pack.<slug>` | `dk.pack.ci` |
| Command | `<slug>.<verb>` | `ci.materialize` |
| Run | existing ledger `run_id` | `2026-09-14T07-00-00Z-ci-run-…` |
| Database | `<project>/<pack>` | `hydrogen/ci` |
| Plugin name | pack slug (bare) or `publisher.slug` | `ci` / `acme.loe-watch` |
| Plugin id | opaque `plg_…` | survives promote |
| Visibility | `shared` `private` `community` | |
| Store | `dkify` `api` | dual-home via `mirrors` |
| Consume | pack slug | `gtm` consumes `ci` |

## HTTP paths (this spec)

| Path | Owns |
|---|---|
| `/v1/catalog` | Pack discovery |
| `/v1/catalog/{slug}` | One pack projection |
| `/v1/runs` | Start a pack command |
| `/v1/runs/{run_id}` | Status, events, result |
| `/v1/runs/{run_id}/cancel` | Cancel |
| `/v1/runs/{run_id}/artifacts` | Outputs |
| `/v1/packs/{slug}/plugin` | Agent Plugins export (does not register) |
| `/v1/plugins` | Register / list (visibility + store) |
| `/v1/plugins/{id}` | One registration; promote |
| `/v1/schedules` | Trigger definitions |

Carbon remains:

| Path | Owns |
|---|---|
| `POST /orgs/:orgId/harness/runs` | Telemetry ingest only |
| `GET /orgs/:orgId/harness/scorecards` | Aggregates of ingest |
| `* /orgs/:orgId/plugins` | Org plugin registry (not ingest, not runs) |

## Forbidden substitutions

- Do not rename packs to “UHP harnesses.”
- Do not call `dkify/harnesses.py` entries “catalog entries.”
- Do not say a pack “is a plugin.” A pack **exports** a plugin; a publisher **registers** it.
- Do not say Carbon “runs a harness.” Carbon **records** a run. Carbon **may store** plugin registrations at `/orgs/:orgId/plugins`.
- Do not say `shared` visibility means shared database. Visibility is who can see the plugin.
