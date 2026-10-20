# Tasks: `792-app-contract-checks`

**Coordination Issue**: [data-kinetic/dkify#792](https://github.com/data-kinetic/dkify/issues/792)

## Phase 1 — app.toml checks (US1, US2)

- [x] T001 [US1] [kind:code] [model:mid] Add `dkify app check`: the keyword-subset evaluator with RFC 6901 pointers and dkav3's five stages (secret values deferred to secret-names-only, never echoed), the vendored ratified schema behind `app.SCHEMA_SHA256`, committed `.dk/platform/` assets or `--releases` as the index, and the dkav3 conformance corpus as tests; raise CORE_LINES to 15,350 with the owner ruling (FR-001, FR-002, SC-001) — `src/dkify/app.py`, `src/dkify/cli.py`, `src/dkify/share/contracts/dkav3.app.v1.schema.json`, `tests/fixtures/dkav3-conformance/`, `tests/unit/test_app_check.py`, `tests/acceptance/test_budgets.py`, `.dk/memory/decisions.md`
- [ ] T002 [US2] [needs:T001] [kind:code] [model:fast] Add the packaged `PLATFORM-PIN` tag (`dkify app check --only pin`) with control and violation fixtures for `tag check --self-test` (FR-003, SC-002) — `src/dkify/share/data/tags.toml`, `src/dkify/share/data/tag-tests/PLATFORM-PIN/`, `tests/unit/test_tags.py`

## Phase 2 — CI jobs (US3, US4; wait for the published platform.json)

- [ ] T003 [US3] [needs:T002] [kind:code] [model:mid] `platform-compat` CI template job and `dkify app compat-plan` (FR-004, SC-003) — `src/dkify/share/templates/platform-compat.yml`, `src/dkify/app.py`, `tests/unit/test_app_check.py`
- [ ] T004 [US4] [needs:T002] [kind:code] [model:mid] Pin-updater CI template job (dkify-updater App token; commits the verified `.dk/platform/` assets) and `dkify app pin` (FR-005) — `src/dkify/share/templates/platform-pin-update.yml`, `src/dkify/app.py`, `tests/unit/test_app_check.py`
