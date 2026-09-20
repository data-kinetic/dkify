# Data Model — Pack Harness Catalog

**Spec:** `spec.md` · **Contracts:** `contracts/` · **Decisions:** `memory/decisions.md`

This model is additive. Existing `dk.pack.v1`, `dk.run.v1`, and
`dk.execution.v1` objects stay. New objects are projections or thin
wrappers.

---

## 1. Pack (existing + addendum)

Source: `templates/packs/<slug>/pack.yaml` or installed
`.dk/packs/<slug>/pack.yaml`.

| Field | Already exists | Addendum |
|---|---|---|
| `schema` | `dk.pack.v1` | unchanged |
| `slug`, `name`, `version`, `summary`, `dkify` | yes | |
| `description` | yes | |
| `commands[]` | `name`, `description`, `profiles` | `kind`, `network`, `resumable`, `idempotent`, `schedule`, `verb` |
| `requires.services` | yes | |
| `requires.env` | yes | |
| `requires.mcp` / `mcp_servers` | yes | |
| `requires.consumes` | yes | enforced at run start |
| `runtime.package` | yes | required to be runnable |
| `runtime.tests` | yes | |
| `files.{seeded,generated,data}` | yes | |
| `read_model` | **no** | see below |
| `domain` | **no** | optional short label (`intelligence`, `finance`, `records`) |

### Command addendum

| Field | Type | Allowed | Default if omitted |
|---|---|---|---|
| `kind` | enum | `setup` `deterministic` `agentic` `export` `serve` | `deterministic` (warning until FR-015 packs fill it) |
| `network` | enum | `none` `allowlist` `open` | `none` if kind ≠ `agentic`; `allowlist` if agentic |
| `resumable` | bool | | `false` |
| `idempotent` | bool | | `true` for `setup`/`export`; `false` otherwise |
| `schedule` | enum | `none` `manual` `cron` | `none` |
| `verb` | string | | substring after first `.` in `name` |

`verb` is what `python -m <package>` receives. `ci.run` → `run`.
`ci.target` → `target` (argv after that is still `arguments`).

### `read_model`

The only surface another pack may consume.

```yaml
read_model:
  kind: facts | http | artifacts | tables
  readiness: <command that must have succeeded>   # e.g. gtm.validate, ci.materialize
  paths:                                          # repo-relative or pack-relative
    - .dk-gtm/facts.json
  http:                                           # only if kind includes http
    - { path: /companies, description: "cited company universe" }
    - { path: /targets, description: "cliff drugs" }
    - { path: /buyers, description: "named buyers" }
  snapshot: live | any                            # ci: only live snapshot is consumable
```

---

## 2. Catalog (new projection)

Not stored. Built on each read from the filesystem.

```
Catalog
  protocol: dk.catalog.v1
  generated_at
  capabilities: { runs, plugins, schedules, stream, registry }
  packs: [CatalogPack]
```

```
CatalogPack
  id: dk.pack.<slug>
  plugin_id
  slug
  visibility: shared | private | community
  store: dkify | api
  mirrors: [store]
  trust: first_party | org | community
  runtime_policy: execute | skills_only | deny
  version
  summary
  description
  installed: bool
  runnable: bool          # installed AND runtime.package AND policy=execute AND setup
  setup_state: unknown | needed | passed
  requires: { services, env, mcp, consumes }
  read_model
  commands: [CatalogCommand]
  plugin: { available: bool }
```

`runnable` is also false when `runtime_policy` is not `execute`.

Registration object: [contracts/plugin-registry.md](contracts/plugin-registry.md).

`runnable` is false when:

- not installed
- no `runtime.package` (`kw` today)
- `kind: setup` has never succeeded and the requested command is not `setup`

---

## 3. Run (existing ledger + pack envelope)

The ledger `Run` (`src/dkify/ledger/schema.py`) remains the durable record.

HTTP envelope (`dk.pack.run.v1`) wraps it:

| Field | Source |
|---|---|
| `schema` | `dk.pack.run.v1` |
| `run_id` | ledger |
| `pack` | slug |
| `command` | `<slug>.<verb>` |
| `arguments` | string |
| `parent_run_id` | ledger / resume |
| `session` | `{ resume: <opaque> }` |
| `source` | `api` `skill` `schedule` `cli` |
| `schedule_id` | optional |
| `status` | `queued` `running` `finished` |
| `outcome` | ledger outcome |
| `ignored_fields` | extras the client sent |
| `artifacts[]` | `{ path, sha256?, byte_length? }` |
| `error` | scrubbed message |

### Run state machine

```
queued ──▶ running ──▶ finished
                │
                └── cancel ──▶ finished (outcome=cancelled)
```

A worker restart of a `queued`/`running` pack job follows the existing
execution-store rule: do not replay paid/agentic work; mark interrupted
and require a new attempt. Deterministic `kind` may document a safe
replay; v1 still requires a new `run_id` and `--resume` in `arguments`
or `session.resume`.

---

## 4. Session (pack-defined)

Not a global chat log.

| Pack | Resume token meaning |
|---|---|
| `ci` | `data/run/state.json` + snapshot id (`vN` / run_id) |
| `cap` | scenario name |
| `ops` | none (ledgers are the state) |
| `gtm` | published facts generation / date |
| `cf` | Plaid cursor / last sync |

The API stores the token as an opaque string on the run. It does not
interpret it.

---

## 5. Plugin (derived)

Never authored by hand as the source of truth.

```
PluginPackage
  schema: agent.plugin.v1.0.0
  name: <slug>
  version: <pack.version>
  missing_secrets: [env names]
  skills: [command names]
  mcp: [requires.mcp]
```

On-disk layout of the export (see `contracts/plugin-export.md`).

---

## 6. Schedule (new, thin)

| Field | Type |
|---|---|
| `schedule_id` | string |
| `pack` | slug |
| `command` | namespaced |
| `arguments` | string |
| `cron` | 5-field cron, local tz default `America/Chicago` |
| `allow_agentic` | bool |
| `enabled` | bool |
| `last_run_id` | optional |
| `next_due_at` | computed |

Storage: project-local `.dk/schedules/<id>.yaml` (human-readable) plus
the run it creates. No separate job broker in v1. A `dkify schedule
tick` (or cron calling it) posts due items to `/v1/runs`.

---

## 7. Shared vs isolated resources

| Resource | Shared? | Identity |
|---|---|---|
| Postgres process | yes | `~/.dk/services/` |
| Metabase process | yes | same |
| Database + role | no | `<project>/<pack>` |
| `.dk/.venv` | yes | project |
| `dk_runtime` | yes | vendored |
| `connectors` binaries | yes | pack `connectors` |
| Pack `data/` | no | `.dk/packs/<slug>/data` |
| Pack `outputs/` | no | `.dk/packs/<slug>/outputs` |
| Live snapshot | no | one live per pack |
| Credentials | machine/org store | never in plugin |
| MCP tokens | `~/.dk/credentials.json` | injected at run |

### Write rules

- Only `kind: export` (and `setup` schema apply) may write the **shared
  read model** (provisioned DB live snapshot, `facts.json`).
- Deterministic/agentic commands write pack-local `data/` first.
- Fixture/draft runs never clobber live (`ci` already: append-only
  snapshots). The catalog must surface `read_model.snapshot: live` so
  consumers cannot bind a draft.

---

## 8. Error codes

Machine-readable; HTTP mapping in `contracts/runs-api.md`.

| Code | Meaning |
|---|---|
| `pack_not_found` | unknown slug |
| `pack_not_installed` | available but not in project |
| `pack_not_runnable` | no `runtime.package` or setup required |
| `command_not_found` | slug ok, verb missing |
| `command_not_namespaced` | rejected at validate |
| `consumes_missing` | required pack not installed |
| `read_model_unready` | consume target has no ready read model |
| `requires_unsatisfied` | service/env/mcp missing |
| `ignored_fields` | not an error; listed on the run |
| `authority_widen_refused` | if a future mode treats extras as error |
| `plugin_export_refused` | package would contain a secret-shaped file |
| `schedule_agentic_refused` | cron on agentic without `allow_agentic` |
| `run_not_found` | unknown run_id |
| `run_not_cancellable` | already finished |

These are **not** UHP plugin error codes. Do not reuse
`plugin_invalid` / `unsupported_plugin_schema` unless we later claim
UHP plugins capability.

---

## 9. Relationships

```
Pack 1──* Command
Pack 1──0..1 ReadModel
Pack 1──* consumes Pack
Pack 1──0..1 Plugin (derived)
Pack 1──* Run
Schedule *──1 Command
Schedule 1──* Run
Run *──0..1 Run (parent / resume)
Run 1──* Artifact
Carbon HarnessRun 0..1──1 Run   (telemetry projection only)
```
