# Tasks — 001-pack-harness-catalog

Implementation tasks for the **dkify** adaptation. This hydrogen repo
does not implement them. IDs are stable for a later `tasks.md` copy
into dkify `.dk/specs/`.

## Phase 0 — Vocabulary

- [ ] T000 Document Carbon `/harness/runs` as telemetry-only in
      controller/module comments
- [ ] T001 Add `docs/pack-harness-catalog.md` in dkify linking to this
      spec kit (or vendor a short pointer)

## Phase 1 — Addendum

- [ ] T010 Extend `COMMAND_KEYS` and `TOP_LEVEL` in `packs/validate.py`
- [ ] T011 Validate `kind`, `network`, `schedule`, `verb`, `read_model`
- [ ] T012 Enforce: shipped consumee must declare `read_model`
- [ ] T013 Reject `kind: agentic` + `network: none`
- [ ] T014 Update `pack_schema()` and committed `schemas/dk.pack.v1.json`
- [ ] T015 Fill addendum on `templates/packs/ci/pack.yaml`
- [ ] T016 Fill addendum on `templates/packs/cap/pack.yaml` +
      `consumes_required: false` on run/setup/scenarios
- [ ] T017 Fill addendum on `templates/packs/ops/pack.yaml` +
      `read_model` for `ops.facts`
- [ ] T018 `gtm` `consumes: [ci]`
- [ ] T019 Tests: namespaced commands, unknown addendum keys fail closed,
      consume-without-read_model fails on shipped templates

## Phase 2 — Catalog

- [ ] T020 `packs/catalog.py` `project(root) -> dk.catalog.v1`
- [ ] T021 Mark `inferred: true` when addendum defaulted
- [ ] T022 `runnable` false without `runtime.package` or when not installed
- [ ] T023 `dkify catalog` CLI (JSON, network-free)
- [ ] T024 Loopback `GET /v1/catalog` and `GET /v1/catalog/{slug}`
- [ ] T025 Tests: SC-001 fixture (`ci`+`cap`)

## Phase 3 — Runs

- [ ] T030 `POST /v1/runs` validation + ignored_fields
- [ ] T031 Dispatch `python -m <package> <verb>` via `.dk/.venv`
- [ ] T032 Write `dk.run.v1` ledger row
- [ ] T033 `GET /v1/runs/{id}` + event cursor
- [ ] T034 Cancel → SIGTERM process group; outcome `cancelled`
- [ ] T035 Artifact list; exclude secret paths
- [ ] T036 412 `consumes_missing` / `read_model_unready` /
      `requires_unsatisfied`
- [ ] T037 Idempotency-Key replay
- [ ] T038 Tests: SC-002 `cap.run`; cancel; ignored `env`/`mcp`
- [ ] T039 Integration: `ci.run` fixtures resume (SC-003) or a stub
      resumable pack if `ci` is too heavy

## Phase 4 — Plugin

- [ ] T040 Export tree Agent Plugins 1.0.0
- [ ] T041 `missing_secrets` from `requires.env`
- [ ] T042 Secret scan hard-fail
- [ ] T043 Skills from pack `commands/*.md` only
- [ ] T044 `GET /v1/packs/{slug}/plugin` + `dkify pack export-plugin`
- [ ] T045 Tests: SC-004

## Phase 5 — Schedule (P2)

- [ ] T050 `dk.schedule.v1` yaml store
- [ ] T051 Refuse `schedule: none` and agentic without `allow_agentic`
- [ ] T052 `dkify schedule tick` → same `POST /v1/runs` path
- [ ] T053 `capabilities.schedules: true`
- [ ] T054 Tests: SC-006 `ops.facts`

## Phase 6 — Verify existing surfaces

- [ ] T060 Carbon ingest tests unchanged (SC-007)
- [ ] T061 Telemetry projection of a pack run uses whitelist
- [ ] T062 `kw` listed not runnable
- [ ] T063 Resolve I-005 (`ci serve` ghost) — command or docs

## Phase 7 — Author experience

- [ ] T070 Bootstrap “Catalog / API” section on ci/cap/ops
- [ ] T071 Packs README or link to `examples/new-harness-checklist.md`
- [ ] T072 Doctor warnings for installed manifests missing addendum
      (DK020–DK028 as in `migration.md`)

## Phase 8 — Pack migration waves

One pack per PR. Rubric: `checklists/pack-ready.md`. Principles:
`principles.md`.

- [ ] T080 Wave 1 `cap` addendum + verb alignment
- [ ] T081 Wave 1 `ops` addendum + facts `read_model` + verify decision
- [ ] T082 Wave 1 `ci` addendum + live `read_model` + I-005 serve
- [ ] T083 Wave 2 `gtm` `consumes: [ci]` + facts `read_model`
- [ ] T084 Wave 2 `pitch` setup + enforce gtm readiness (SC-005)
- [ ] T085 Wave 2 `cf` addendum + read_model for cap
- [ ] T086 Wave 3 `connectors` setup-only catalog entry
- [ ] T087 Wave 3 `kw` skill-only **or** runtime module (pick in PR)
- [ ] T088 Wave 4 standalone `ci` export check (I-013)
- [ ] T089 Status table in `migration.md` updated as each wave lands

## Phase 9 — Plugin registry (visibility + store)

- [ ] T090 `dk.plugin.registration.v1` + local `~/.dk/registry` / `.dk/registry.json`
- [ ] T091 Auto-register shipped templates as `visibility=shared` `store=dkify`
- [ ] T092 `POST /v1/plugins` + catalog fields (visibility, store, trust, policy)
- [ ] T093 `dkify plugin publish|pull --store api`
- [ ] T094 Carbon `apps/api/src/plugins/` — org-scoped, RLS, not harness ingest
- [ ] T095 Community qualified slugs; default `skills_only`; reserved bare slugs
- [ ] T096 Promote + audit; `runtime_policy_denied` on execute
- [ ] T097 Secret scan on every register (both stores)
