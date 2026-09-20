# Feature: Pack Harness Catalog

A `.dk` pack is a domain harness. dkify exposes one catalog and one run
contract so packs can be discovered, executed, scheduled, and consumed as
a skill, an Agent Plugin, and an HTTP API — sharing machine-global
services and isolating per-pack data.

**Source:** this spec kit in `hydrogen`  
**Informs:** dkify adaptation (not implemented here)  
**Date:** 2026-09-14

---

## Summary

Today a pack is installed by `dkify pack add`, invoked as a slash command,
and observed (optionally) as telemetry. There is no machine-readable
catalog of **what can be run**, no job API for `ci.run`, no portable
plugin export, and no schedule that is the same executor as a manual run.

This feature makes `pack.yaml` the single source of truth and projects it
three ways. It does not add a second runner, a second manifest, or a
HarnessRouter dependency.

---

## User Scenarios & Testing

### US-1: Discover installed domain harnesses (P1)

**As a** product, agent, or operator,  
**I want** a catalog of packs and commands with their requirements,  
**so that** I do not guess slugs or read bootstrap markdown to know what
can run.

```gherkin
Given a project with packs ci and cap installed
When I GET /v1/catalog
Then the response lists ci and cap with namespaced commands
And each command carries kind, resumable, network, and description
And each pack lists requires.services, env, mcp, consumes
And a pack that is available but not installed is marked installed: false

Given a pack.yaml whose command is not namespaced
When the catalog is built
Then that pack is refused (or doctor-reported if already installed)
And it does not appear as runnable
```

### US-2: Run a pack command as a job (P1)

**As a** caller,  
**I want** to start `ci.run` (or `cap.run`) and get a `run_id` I can poll,  
**so that** a scheduler, an agent, and a human use the same path.

```gherkin
Given ci is installed and setup has succeeded
When I POST /v1/runs with pack=ci command=ci.run arguments="all"
Then I receive 201 with a run_id
And GET /v1/runs/{run_id} eventually reaches status finished
And a dk.run.v1 ledger row exists with command ci.run

Given I POST /v1/runs with command=dk.plan
When the request is a pack-run endpoint
Then the server either rejects it as not a pack command
  or documents that dk.* stays on the existing execution worker
And pack execution does not silently become pipeline execution
```

### US-3: Resume, cancel, artifacts (P1)

**As a** caller of a long DAG,  
**I want** resume, cancel, and artifact listing,  
**so that** `ci.run --resume` and a crashed enrich are jobs, not folklore.

```gherkin
Given a ci.run that stopped at a failed gate
When I POST /v1/runs with pack=ci command=ci.run arguments="--resume"
  and resume from the previous run_id
Then the runtime is invoked with --resume
And the new run records parent_run_id

Given a running ci.enrich
When I POST /v1/runs/{id}/cancel
Then the process group is signalled
And the run outcome is cancelled, not failed

Given a finished ci.deck
When I GET /v1/runs/{id}/artifacts
Then I receive paths under the pack outputs/ (or declared files)
And no file under .env.local or credentials is listed
```

### US-4: Consume as skill, plugin, and API from one source (P1)

**As an** agent host,  
**I want** an Agent Plugins package and slash skills that match the catalog,  
**so that** I do not maintain three command lists.

```gherkin
Given pack ci with commands listed in pack.yaml
When I GET /v1/packs/ci/plugin
Then the zip/tree is Agent Plugins 1.0.0
And plugin.json name is ci and version equals pack.yaml version
And skills/ contains one SKILL.md per command that has a commands/*.md
And mcp.json only names requires.mcp
And the package contains no secret values
And missing_secrets lists requires.env names

Given the same pack
When an agent is bootstrapped with dkify
Then existing per-agent slash/SKILL render still matches those command names
```

### US-5: Shared services, isolated data (P1)

**As an** operator,  
**I want** one Postgres and one Metabase, with a database per project/pack,  
**so that** `ci` and `gtm` share a process and never share a schema.

```gherkin
Given dkify services up postgres
When ci.setup runs via POST /v1/runs
Then it provisions or reuses <project>/ci
And it does not start a pack-local compose stack

Given gtm and ci both installed
When both publish
Then they write to different databases
And gtm reads ci only through ci's declared read_model
```

### US-6: Cross-pack consume is enforced (P1)

**As a** pack author,  
**I want** `requires.consumes` to be a precondition,  
**so that** `pitch.deck` cannot run against an empty air.

```gherkin
Given pitch installed and gtm not installed
When I POST /v1/runs pack=pitch command=pitch.deck
Then the run is rejected before start with error consumes_missing
And the message names gtm

Given gtm installed but no validated facts.json
When I POST /v1/runs pack=pitch command=pitch.deck
Then the run is rejected with error read_model_unready
And the message names the missing read_model path
```

### US-7: Schedule is the same executor (P2)

**As an** operator,  
**I want** to say “nightly `ci.run` then `ci.materialize`”,  
**so that** a cron and a button cannot disagree.

```gherkin
Given a schedule {pack:ci, command:ci.run, cron:"0 2 * * *"}
When the trigger fires
Then it creates a run through the same POST /v1/runs path
And the run record marks source=schedule and schedule_id

Given that command is agentic (ci.enrich)
When I create a schedule without acknowledging network
Then the API refuses unless kind allows it or the body sets allow_agentic
```

### US-8: New harness by checklist (P1)

**As a** pack author,  
**I want** a new slug to appear in the catalog once it has a valid
`pack.yaml`,  
**so that** I do not register it in a second table.

```gherkin
Given a new templates/packs/foo/pack.yaml that validates
When available_packs() runs
Then foo is in GET /v1/catalog
And foo is not runnable until installed and setup has passed
And doctor reports any missing kind/read_model addendum fields as warnings
  until the addendum is required
```

### US-9: Authority cannot widen at request time (P1)

**As a** security reviewer,  
**I want** a run request to be unable to add MCP servers or env,  
**so that** any caller is limited to the pack’s declared requires.

```gherkin
Given a POST body that includes mcp or env extras
When the server accepts the run
Then those fields are listed in ignored_fields
And the subprocess environment only contains declared keys
  (plus the process environment the operator already set)
```

### US-10: Telemetry stays observation (P1)

**As a** Carbon consumer,  
**I want** existing scorecard ingest unchanged,  
**so that** enabling pack runs does not change `dk.run.v1` privacy rules.

```gherkin
Given a pack run that finishes
When telemetry is enabled
Then the existing scrubbed projection is posted to
  POST /orgs/:orgId/harness/runs
And that route still rejects raw URLs and unknown fields
And it does not start, cancel, or resume the pack
```

---

## Requirements

| ID | Requirement | Stories |
|---|---|---|
| FR-001 | Catalog is a projection of `available_packs()` + installed slugs + addendum fields | US-1, US-8 |
| FR-002 | `dk.pack.v1` remains the manifest; addendum fields are additive and fail closed | US-1, US-8 |
| FR-003 | `POST /v1/runs` executes `python -m <runtime.package> <verb>` (or documented equivalent) and writes `dk.run.v1` | US-2 |
| FR-004 | Resume, cancel, artifact list for a run | US-3 |
| FR-005 | Agent Plugins 1.0.0 export derived from pack; no secrets in the package | US-4 |
| FR-006 | Skills remain generated from `commands/*.md`; names match catalog | US-4 |
| FR-007 | Services stay machine-global; DB is `<project>/<pack>` | US-5 |
| FR-008 | `requires.consumes` + `read_model` readiness checked before start | US-6 |
| FR-009 | Schedules create runs through the same path | US-7 |
| FR-010 | Extra `mcp`/`env` on a run request are ignored and named | US-9 |
| FR-011 | Carbon ingest path is unchanged and not an execution alias | US-10 |
| FR-012 | Execution `COMMANDS` allow-list includes installed pack verbs (or a parallel allow-list) | US-2 |
| FR-013 | A pack without `runtime.package` is listed but not runnable via `/v1/runs` | US-8 |
| FR-014 | Plugin export records omitted secrets as `missing_secrets` | US-4 |
| FR-015 | First-wave packs: `ci`, `cap`, `ops` have addendum fields filled | US-8 |
| FR-016 | `gtm` declares `consumes: [ci]` once CI `read_model` is specified | US-6 |

### Non-functional

| ID | Requirement |
|---|---|
| NFR-001 | No new runtime dependency without a stated trade. Catalog validation stays hand-rolled beside `packs/validate.py`. |
| NFR-002 | No second Python venv. No per-pack Compose. |
| NFR-003 | Loopback server first. Remote auth copies mesh/Clerk patterns; not invented here. |
| NFR-004 | Hung pack process is cancellable; a finished command does not block the HTTP thread without a job record. |
| NFR-005 | Catalog build is filesystem-only and network-free. |

### Out of scope

- UHP conformance suite / Responses-compatible `/v1/responses`
- Hosting HarnessRouter
- Rewriting `ci`’s DAG or cited-or-GAP contract
- Multi-tenant hosted sandboxes
- A marketplace for third-party packs
- Changing Carbon scorecard math

---

## Success criteria

| ID | Criterion |
|---|---|
| SC-001 | `GET /v1/catalog` on a fixture project with `ci`+`cap` matches their `pack.yaml` command lists exactly |
| SC-002 | `POST /v1/runs` `cap.run baseline` finishes `done` without Postgres |
| SC-003 | `POST /v1/runs` `ci.run all` against fixtures is resumable after a forced cancel |
| SC-004 | Plugin zip for `ci` has zero matches for `sk-` / `Bearer` / password-shaped strings; `missing_secrets` is non-empty |
| SC-005 | `pitch.deck` without `gtm` returns `consumes_missing` and creates no ledger success row |
| SC-006 | A scheduled `ops.facts` and a manual `ops.facts` produce equivalent artifact identity (same command, same pack) |
| SC-007 | Existing Carbon ingest tests still pass unchanged |
