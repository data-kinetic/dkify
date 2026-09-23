# Tasks: sample

## Phase 1 — Setup

- [ ] T001 Create the package skeleton and pyproject — `pyproject.toml`

## Phase 2 — Foundational

- [ ] T002 Implement the config loader with schema validation — `src/app/config.py`
- [ ] T003 Add code review checklist to the contributor workflow — `src/app/checklist.py`
- [ ] T004 Update docker-compose to run Postgres for local development — `docker-compose.yml`
- [ ] T005 Implement the request parser, then write tests for it — `src/app/parser.py`

## Phase 3 — User Story 1 (P1)

- [ ] T006 [US1] Write unit tests for the config loader — `tests/test_config.py`
- [ ] T007 [US1] Refactor the loader into a reader and a validator — `src/app/config.py`
- [ ] T008 [US1] [kind:docs] Explain the review workflow for new contributors — `CONTRIBUTING.md`
- [ ] T009 [US1] [intent:verify] Verify the quickstart runs end to end on a clean checkout

## Phase 4 — Polish & Cross-Cutting

- [ ] T010 Document the CLI flags in the README — `README.md`
- [ ] T011 Tighten the error messages in the loader — `src/app/config.py`
