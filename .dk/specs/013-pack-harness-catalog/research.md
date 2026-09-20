# Research — Pack Harness Catalog

**Date:** 2026-09-14  
**Question:** How should dkify expose a catalog of domain harnesses (`.dk` packs)
that can be discovered, run, scheduled, and consumed as skill / plugin / API,
without forking HarnessRouter or inventing a second pack format?

Each section ends in a **Decision**. Alternatives that were rejected are named
so a later implementer does not re-litigate them from a blank page.

---

## R1 — What HarnessRouter actually standardizes

### Evidence

[HarnessRouter Community Edition](https://github.com/HarnessRouter/harnessrouter)
is the Apache-2.0 reference implementation of the
[Unified Harness Protocol](https://unifiedharnessprotocol.org/) (UHP).

UHP’s unit of exchange is a **job**, not a model completion:

```
product ──▶ UHP server ──▶ Codex / Claude Code / Hermes / Goose / …
```

A model API returns tokens. A UHP server returns a running agent that keeps a
session, uses its own tools, and hands back files. The published protocol
version on 2026-09-14 is `2026-09-12` (draft).

| UHP chapter | What it defines | Steal? |
|---|---|---|
| Architecture | Roles, conformance class, object model | Shape only |
| Lifecycle | Version negotiation, capability discovery, task states | Yes |
| Harnesses | Discover / select / configure a harness object | Yes — bind to packs |
| Plugins | Agent Plugins 1.0.0 package installed into a harness | Yes — generate from pack |
| Tasks | Submit work, get a result (Responses-compatible) | Yes — `POST /v1/runs` |
| Streaming | SSE progress | Later (class Extended) |
| Sessions | Continue, cancel, delete | Yes — opaque resume |
| Files | Inputs in, artifacts out | Yes |
| Errors | Machine-readable envelope | Yes |
| Security | Plugin execution, no request-time authority widening | Yes |

Quick UHP shape:

```bash
GET  /v1/uhp                         # versions, class, capability booleans
GET  /v1/harnesses                   # catalog
POST /v1/responses                   # start work; metadata.harness_id selects
GET  /v1/sessions/{id}               # continue / inspect
DELETE /v1/sessions/{id}             # cancel in-flight, drop stored state
```

Task terminal states are distinct on purpose:

```
in_progress → completed | failed | incomplete | cancelled
```

`incomplete` is a budget/time/step limit, not a failure. Cancellation is not a
failure. Partial output is retained.

UHP 2026-09-12 adds optional **Harness Plugins**. A plugin is not a new UHP
format: it is an [Agent Plugins 1.0.0](https://unifiedharnessprotocol.dev/harness-plugins/)
package:

```
plugin.json          # required
mcp.json             # optional MCP servers
skills/<name>/SKILL.md
```

The server **derives** `manifest`, `mcpServers`, `skills`, `skipped` from the
package. Editing the derived fields must not rewrite the package. Two plugins
with the same name in one harness are refused. Export omits credentials and
**records the omission**.

UHP treats `tools` and `include` as reserved Responses fields: accepted, ignored,
named in `metadata.ignored_fields`. Tool authority lives on the harness object.
Narrowing is safe; widening a request with extra tools is escalation.

### What HarnessRouter CE actually runs

Observed around 2026-09-13 (`v0.17.1`): eleven **agent CLI backends**
(Claude Code, Codex, Hermes, Pi, DeepSeek Harness, OpenCode, Qwen Code, Cline,
Gemini CLI, Oh My Pi, Goose). One Docker container: Console :3000 → Gateway
:8080 → Runner :8081. Sessions use separate OS users and workspaces, not
separate containers. State lives on a volume.

That product is “drive many agent CLIs through one API.” It is **not** “drive
many domain pipelines through one API.”

Conformance package `2026.9.12` has 74 checks (Core 40 + Extended 8 + Full 26
including plugin P-01…P-10). The checked-in HarnessRouter Full report is still
the earlier 64/64 on suite `2026.8.11.post1`. SuperQode’s public measure is
Core 40/40, not Full. Protocol publication ≠ runtime support.

### Decision (D002)

Steal the **job contract** (discover, start, resume, cancel, artifacts,
capability flags, plugin package, no request-time widening).

Do **not**:

- implement the 74-check suite
- vendor HarnessRouter
- treat Codex/Claude/Goose as catalog entries — those are already
  `dkify.agents.INTEGRATIONS`
- copy Console/Gateway/Runner or per-session OS users

---

## R2 — Four meanings of “harness” already in this org

### Evidence

| Location | Meaning | Example |
|---|---|---|
| HarnessRouter / UHP | Agent **runtime** (CLI loop) | Claude Code, Codex, Goose |
| `dkify/src/dkify/harnesses.py` | IDE/agent **MCP install target** | Cursor, VS Code, Claude Desktop |
| `templates/packs/*/pack.yaml` + bootstrap copy | Domain **work system** | `ci` “customer-intelligence harness” |
| Carbon `POST /orgs/:orgId/harness/runs` | **Telemetry ingest** of `dk.run.v1` | Scorecards, not execution |

Carbon’s ingest contract (`dkify/.dk/specs/001-phase7-telemetry/contracts/harness-runs-api.md`)
is explicit: whitelist projection, `Idempotency-Key: run_id`, 409 on replay,
no raw URLs, no gate tails. That is observation. It must not become control.

`dk.execution.v1` (`src/dkify/execution/contract.py`) is already a job
dispatcher with durable sqlite, event cursor, and cancel — but
`COMMANDS = {dk.specify, dk.clarify, dk.plan, dk.tasks, dk.implement}`. A pack
verb is rejected as “Unsupported execution command.”

### Decision (D001, D011)

On the wire and in docs:

| Term | Meaning |
|---|---|
| **Runtime** | Agent CLI that executes (`claude`, `goose`, …) |
| **Pack** / **domain harness** | `ci`, `gtm`, `cap` — the catalog entry |
| **Command** | Namespaced verb `ci.run` |
| **Run** | One invocation; existing `dk.run.v1` ledger row |
| **Plugin** | Agent Plugins 1.0.0 export of a pack |
| **Scorecard ingest** | Carbon `/orgs/:orgId/harness/runs` — unchanged |

Catalog/execution HTTP lives at `/v1/catalog` and `/v1/runs`. Never on the
Carbon ingest path.

---

## R3 — Packs already are the catalog

### Evidence

`available_packs()` scans `templates/packs/*/pack.yaml`, validates with
`dk.pack.v1` (`additionalProperties: false`), and keys by name. A typo in
`require:` (instead of `requires:`) is a release defect, not a silent drop.

Shipped packs (2026-09-14):

| Slug | Summary | Services | Consumes | Runtime |
|---|---|---|---|---|
| `ci` | Pharma patent-cliff customer intelligence | postgres, metabase | — | `python -m ci` |
| `gtm` | ARR / unit economics / memo | postgres, metabase | CI via connector (not `consumes` yet) | `python -m gtm` |
| `cap` | Cap table arithmetic | none | `cf` | `python -m cap` |
| `cf` | Bank sync, close, runway | none (SQLite + Plaid) | — | `python -m cf` |
| `ops` | Entities, insurance, vendors | none | — | `python -m ops` |
| `kw` | Sources, design, documents | none | — (mcp: gmail, gdrive) | none |
| `pitch` | Investor materials | none | `gtm` | `python -m pitch` |
| `connectors` | Shared gog + HubSpot CLIs | none | — (consumed by others) | `python -m connectors` |

Manifest already carries: `slug`, `version`, `summary`, `commands[]` (must be
`<slug>.`), `requires.{services,env,mcp,mcp_servers,consumes}`, `runtime.package`,
`files.{seeded,generated,data}`.

What it does **not** carry, and a catalog/API cannot honestly derive:

- command `kind` (`setup` / `deterministic` / `agentic` / `export` / `serve`)
- `network`, `resumable`, `idempotent`
- `schedule` hint
- `read_model` (HTTP paths or artifact names others may consume)
- snapshot identity (live vs draft)

`ci/config.example.yaml` already has per-stage `kind` and `network` inside
the pack — that is the domain DAG, not the catalog. The catalog needs the
**command-level** kind so a scheduler can tell `ci.run` from `ci.enrich`.

Commands are already skills. `scaffold/artifacts.py` renders each
`templates/packs/<slug>/commands/<slug>.<verb>.md` through
`integration.render_command` into Claude slash commands, Codex `SKILL.md`,
Goose recipes, Gemini/Qwen toml, OpenCode md. The plugin export is a
**neutral packaging** of those same bodies, not a third authoring format.

### Decision (D003, D005)

Extend `dk.pack.v1` additively. Generate Agent Plugins 1.0.0 from the pack
tree. Do not add `dk.harness.v1`. Do not hand-author `plugin.json` beside
`pack.yaml` as a second source of truth.

---

## R4 — Shared resources are already designed

### Evidence

`src/dkify/services.py`:

> A single Postgres instance and an on-demand Metabase live under
> `~/.dk/services/`. Every project/pack gets its own database + role
> (one per project+pack) provisioned into the shared Postgres.

`ci/bootstrap.md`:

> Postgres and Metabase are **not** per-harness — they are shared services
> managed by `dkify`. There is no per-pack docker-compose for the DB.

Resolution order for CI: `CI_DB_*` → `DK_PG_*` → `~/.dk/services/services.yaml`
→ SQLite `.dk/packs/ci/data/ci.db`.

Runtimes install into the project’s one interpreter (`.dk/.venv`) via
`setup-runtime.sh`. A pack-local venv is a known defect (gates run on the
wrong interpreter).

`connectors` owns shared CLI transports. Packs consume; they must not
re-invent `subprocess` to HubSpot or Gmail.

Cross-pack data:

- `pitch` → `gtm` via `requires.consumes` and `.dk-gtm/facts.json`
- `cap` → `cf` via `requires.consumes` (reconcile only)
- `gtm` → `ci` via connector (`/companies`, `/targets`, `/buyers` or artifacts)
  — **not yet declared in `requires.consumes`** (see improvements)

### Decision (D006, D008)

Keep the service plane. Isolate databases, not processes. Formalize
`read_model` so `gtm`→`ci` is a declared consume, not a private connector
convention. Refuse `pitch.deck` if `gtm` has no validated ledger.

---

## R5 — Execution already exists; it is just too narrow

### Evidence

Three run paths today:

1. **Human / agent skill** — `/ci.run` → model follows `commands/ci.run.md` →
   `python -m ci run`.
2. **Headless invoke** — `runtime/invoke.py` `run_headless(agent, command, …)`
   writes a ledger `Run`, shells an agent CLI, parses envelope. Command body
   comes from `.dk/commands/<command>.md`.
3. **ARC worker** — `execution/server.py` accepts `dk.execution.v1`, persists
   jobs in sqlite, streams events, cancels process groups. Restricted to
   `internal`/`system` class and the five `dk.*` commands.

Carbon scorecards observe (1) and (2) after the fact, if telemetry is on.

None of these is “start `ci.materialize` as a job with a run id, poll,
cancel, fetch artifacts.” That is a thin wrapper: validate pack+command,
check `requires`, spawn `python -m <package> <verb>`, record `dk.run.v1`.

### Decision (D004, D009)

Reuse ledger + execution store. Widen the allowed command set to any
installed `<slug>.<verb>`. Schedule is a row that later calls the same
`POST /v1/runs`. Do not add Celery, a second sqlite schema, or a pack-local
HTTP server.

---

## R6 — Customer intelligence as the exemplar

### Evidence

`templates/packs/ci` is the in-tree form of
`data-kinetic-projects/dk-customer-intelligence` (private; reviewed via the
pack). `config.example.yaml` still names the project
`dk-customer-intelligence`.

It already has the properties a catalog must support:

| Need | How `ci` does it today |
|---|---|
| Callable | `/ci.*` skills + `python -m ci <verb>` |
| Resumable | `data/run/state.json`; `ci run --resume` |
| Deterministic vs agentic | DAG `network: none`; `enrich`/`deck` shell `claude` |
| Shared storage | provisioned `ci` DB + Metabase boards |
| Isolated state | gitignored `data/run/`; append-only snapshots |
| Egress | `ci.export`, `ci.sync`, decks, `/companies`… via connector |
| Domain gate | cited-or-GAP; `ci.verify`; `ci selftest` |
| Capabilities as data | `capabilities.yaml` |

`gtm.targets` already treats CI as a backend. That is the first
cross-harness call. The catalog must make that call **declared**.

A standalone GitHub repo is a useful upstream, not the install unit.
`dkify pack add ci` is the install. If the standalone repo diverges from
`templates/packs/ci`, the catalog will lie.

### Decision (D007, D012)

Prove catalog + run + plugin + consume on `ci`, then `cap` (no services,
consumes `cf`), then `ops` (CSV in, `facts.json` out). Do not wrap all
eight packs in the first change set. Standalone repos export a pack.

---

## R7 — Plugin / skill / API must be projections

### Evidence

UHP 2026-09-12’s composition:

```
Agent Skill (SKILL.md)
  → Agent Plugin (plugin.json + mcp.json + skills/)
    → hosted binding (catalog + run + export)
```

dkify already has the first layer (per-agent command render) and a project
MCP server (`src/dkify/mcp/`) that exposes **project-state** tools
(`dk_feature_context`, stage status) — not pack verbs.

If a human writes `plugin.json` by hand, it will drift from `pack.yaml`
the same way an unvalidated `require:` key used to drop services.

Agent Plugins 1.0.0 has no portable OAuth/credential fields. UHP export
therefore cannot treat headers or env values as a secret channel. Same rule
for dkify: the zip lists `requires.env`, it does not contain `.env.local`.

### Decision (D005, D010)

```
pack.yaml + commands/*.md + requires.*
        │
        ├── skill     (already: per-agent render)
        ├── plugin    (generate Agent Plugins 1.0.0)
        └── api       (catalog + runs projection)
```

A `POST /v1/runs` may pass `arguments` and `resume`. It must not attach
MCP servers or env the pack did not declare.

Export is not registration. See R9.

---

## R8 — What “lightweight and repeatable” actually means

A new harness is a directory that passes a checklist, not a new service.

Minimum tree (already the pack template):

```
templates/packs/<slug>/
  pack.yaml
  bootstrap.md
  config.example.yaml
  memory/{principles,decisions,sources,lessons}.md
  commands/<slug>.<verb>.md
  processes/<verb>.md
  runtime/<slug>/__main__.py
```

Five jobs every harness should expose, whatever the verb names:

| Job | `kind` | Examples |
|---|---|---|
| setup | `setup` | `ci.setup`, `cap.setup`, `ops.setup` |
| core | `deterministic` | `ci.run`, `cap.run`, `ops.entities` |
| gate | `deterministic` | `ci.verify`, `cap.reconcile`, `ops` (none yet — gap) |
| publish | `export` | `ci.materialize`, `gtm.publish`, `ops.facts` |
| egress | `export` / `serve` | `ci.export`, `ci.dashboard`, `gtm.dashboard` |

If a proposed harness needs its own HTTP framework, docker-compose, or
venv, the pattern failed.

### Decision

The conformance suite for **our** contract (not UHP): setup is idempotent;
run writes state; verify fails closed; publish is the only write to the
shared read model; plugin export has no secrets; commands are namespaced;
`consumes` is enforced.

---

## R9 — Shared / private / community, stored in dkify and the app API

### Gap in the first draft

The first catalog assumed every plugin was a first-party pack on disk.
That cannot express:

- org-wide **shared** harnesses in the hosted app without a git clone
- **private** customer overlays that must not leak across orgs
- **community** skill packs that must not become `python -m` by default

UHP already separates “package” from “installed into a harness.” We
need the same split plus **who may see it** and **where the blob
lives**.

### Decision (D015, D016)

Visibility is `shared | private | community`. Store is `dkify | api`.
Same `dk.plugin.registration.v1` in both homes. Carbon route is
`/orgs/:orgId/plugins`, never harness ingest.

Community: publisher-qualified slugs, digest pin, `skills_only` until
org promote. Bare slugs reserved for first-party shared/overlays.

`shared` does not mean shared database.

Normative: [contracts/plugin-registry.md](contracts/plugin-registry.md).

---

## Alternatives rejected

| Alternative | Why not |
|---|---|
| Self-host HarnessRouter and register packs as “custom harnesses” | Custom harnesses there are agent-instruction + MCP + skill overlays on Claude/Codex. A `ci` DAG is a Python runtime with gates and a snapshot. Wrong object. |
| New `dk.harness.v1` manifest | Second source of truth next to `pack.yaml`. The last time a key was misspelled, services vanished silently. |
| Each pack grows FastAPI | Eight servers, eight auth stories, no catalog. `gtm` already has a connector for exactly this reason. |
| Reuse Carbon `/harness/runs` for execution | Breaks the telemetry whitelist, idempotency-as-ingest, and scorecard meaning. |
| Per-pack Compose | Contradicts `services.py` and every pack bootstrap. |
| Full UHP server | Conformance cost; Responses compatibility we do not need for `python -m ci run`; plugin CE support itself is unverified. |
| Schedule as a separate product | Two executors will disagree about resume and secrets. |
| One global “plugin” bucket with no visibility | Private customer packs leak; community slugs collide with `ci`. |
| Community default-execute | In-process runtime; a zip is not a sandbox. |
| Different visibility words in Carbon vs dkify | Dual-home sync becomes a translation bug. |
| Register plugins on `/orgs/:orgId/harness/runs` | That route is telemetry ingest. |

---

## Open questions (do not block the spec)

| ID | Question | Default if unanswered |
|---|---|---|
| Q1 | Does Carbon host `/v1/catalog` and `/v1/runs`, or does `dkify serve`? | `dkify serve` on loopback first; Carbon later as an org-scoped proxy |
| Q2 | Is SSE required in v1? | No. Poll `GET /v1/runs/{id}` + event cursor. Stream is phase 3. |
| Q3 | Who may call a pack remotely? | Same Clerk/org token as mesh; local unauthenticated loopback for CE-like use |
| Q4 | Should `kw` (no runtime package) be in the first catalog? | Listed, not runnable via `/v1/runs` until it has `runtime.package` |
| Q5 | Live `dk-customer-intelligence` repo vs `templates/packs/ci` drift | Treat the pack as canonical; note drift as an improvement |
| Q6 | Global community index vs org-only pointers? | Org-only pointers in v1 |
| Q7 | Package signatures? | Digest pin only in v1 |
| Q8 | Carbon worker executes shared plugins? | Not in v1; pull + local `/v1/runs` |
| Q9 | May a project disable a shared first-party pack? | Yes, project pin `enabled: false` |
