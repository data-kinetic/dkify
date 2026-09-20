# Tasks — 009-config-state-authority

Dependency-ordered. `[P]` = safe to run in parallel with its siblings.
Paths are dkify repo paths.

## Phase 0 — Reproduce

- [x] T001 Fixture project with `.dk/pipelines/auto.yaml` naming dotted commands — `tests/fixtures/dotted_auto/`
- [x] T002 Failing test: the brief reaches specify through `run_pipeline` — `tests/test_auto_pipeline.py`
- [x] T003 Failing test: `dkify doctor` reports an unresolvable command id — `tests/test_doctor_config.py`

## Phase 1 — Registry and resolver

- [x] T010 `src/dkify/config/types.py` — field types per data-model Part A
- [x] T011 `src/dkify/config/registry.py` — one `ConfigFile` per `.dk` config file
- [x] T012 `src/dkify/config/resolve.py` — four-layer precedence + `Resolved` provenance
- [x] T013 `command-id` resolver: `normalize_command()`, dotted-legacy warning, closest-match error
- [x] T014 Keep `read_config()` as a compatibility shim over the registry
- [x] T015 [P] Unit tests for each field type — `tests/test_config_types.py`
- [x] T016 [P] Precedence tests incl. `DK_*` env derivation — `tests/test_config_resolve.py`
- [x] T017 T002 goes green

## Phase 2 — Migrate ad-hoc loaders

- [x] T020 `pipeline/auto.py:149` reads phases through the registry (**priority — this is the 2026-09-19 break**)
- [x] T021 [P] `pipeline/gates.py` — `.dk/gates.yaml`
- [x] T022 [P] `routing.py` — `.dk/routing.yaml`
- [x] T023 [P] `distributor.py` — `.dk/distributor.yaml`, `.dk/prices.yaml`
- [x] T024 [P] `tags/model.py` — `.dk/tags.yaml`
- [x] T025 [P] `agents/models.py` — `.dk/models.yaml`
- [x] T026 [P] `secrets.py` — `.dk/secrets.yaml`
- [x] T027 [P] remaining registered-path loaders
- [x] T028 Tree test: no direct `yaml.safe_load` of a registered `.dk` path outside `config/` — `tests/test_no_adhoc_config_reads.py`

## Phase 3 — CLI and doctor

- [x] T030 `dkify config get|set|validate`
- [x] T031 `dkify config explain` — value, layer, file, line
- [x] T032 `doctor` check generated from the registry: every typed field resolves
- [x] T033 `check.py:190` stops asserting bare existence of `extensions.yml`
- [x] T034 T003 goes green
- [x] T035 `doctor`: a `model-alias` whose resolved provider needs a credential must report when that credential is absent. Today nothing validates this — `OPENROUTER_API_KEY` is known only to `distributor.py:92` and `store/models_review.py:50`, and the goose agent path (`agents/goose.py`) checks no provider credential at all. Became load-bearing when the shipped goose default moved from `anthropic` to `openrouter`.

## Phase 4 — Dead config

- [x] T040 Decided: REMOVED. `extensions.yml` deleted from the scaffold, the registry and the template tree; `RETIRED_SEEDED` retires the copies already installed
- [x] T041 Decided: ENFORCED — in `TagFile.budget()`, not `tags/check.py`. `applies_to` is a `Budget` field and `check.py` only runs `Tag.enforce`, so it could never have been enforced there
- [x] T042 CI check: a registry key with no reader fails the build — `tests/test_no_orphan_config_keys.py` (found two on its first run: `distributor.gates_path`, `distributor.last_bootstrapped`)

## Phase 5 — State authority

- [x] T050 Migration: `work_items` += `actor`, `source`, `line_sha`; new `task_files` table — `src/dkify/store/schema.sql` (and the additive-column mechanism `migrate()` lacked)
- [x] T051 `store/work.py` — `render_mark`, spliced by span rather than reassembled from `_TASK_LINE`'s groups; plus `line_sha`/`file_sha` for T055
- [x] T052 [P] Byte-preservation test on a fixture with irregular spacing — `tests/test_tasks_render.py`
- [x] T053 Write-through in `pipeline/implement.py`: `store/work.py:record_transition`, reached through `mark_done`/`mark_pending`
- [x] T054 Write-through in `pipeline/swarm.py` — already routed, because its merge calls `mark_done`
- [x] T055 Hand-edit detection: `store/work.py:detect_drift` — file sha for "did anything move", per-task comparison for "which"
- [x] T056 Operator verdict path: `reconcile_task`, following `reconcile_phase` — named actor, timestamp, mandatory reason, `source=reconcile`
- [x] T057 `dkify store status` — drift report, both sides, remedy, non-zero exit; plus `dkify store reconcile`
- [x] T058 `ingest_work()` re-scoped: non-destructive by default, `--overwrite` for the real repair, and removed from `status`
- [x] T059 Test: after an implement run, `implement status` is correct with no intervening `store ingest`
- [x] T060 Test: hand tick + ledger run never disagree silently

## Phase 6 — Migration and docs

- [x] T070 `dkify upgrade` normalizes dotted `command-id` fields in project-owned config and reports each rewrite — `config/migrate.py`, editing the line rather than rewriting the file
- [x] T071 [P] `docs/tech/config.md` — registry, precedence, field types, both reading modes, what the build enforces
- [x] T072 [P] `docs/unified-runtime.md` — D106 split by kind, plus D026 per-record-type store
- [x] T073 Upgrade test: a 2.4-era fixture project has its `auto.yaml` rewritten, and says so

## Fix-forward (found during research, small, independent)

- [x] T080 [P] `pipeline/auto.py` — `("dk-auto", "dk-auto")` was the same string twice; now `("dk-auto", "dk.auto")`, with a tree test that catches the shape
- [x] T081 [P] Done in 010 as T123 — manifest-track `scaffold_extras` outputs (`.goose/slash-commands.yaml`, `.goose/env.sh`, the status recipe). Untracked today, which is why orphan recipes become live slash commands, `upgrade` cannot prune them, and every no-op `dkify upgrade` reports `added: 3` *(= 010 T123)*
- [x] T082 [P] `agents/goose.py` + emitted header — `/dk.*` -> `/dk-*` (3 sites; the recipe stems were already dashed, only the prose lied)
