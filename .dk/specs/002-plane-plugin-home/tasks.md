# Tasks: 002-plane-plugin-home

<!--
Row grammar: see `dkify path templates/tasks.md`. One stage, one PR: Phase 1 = US1, Phase 2 = US2,
Phase 3 = US3. Each task's test is in its own row and fails on origin/main (d7a6205b).
-->

## Phase 1 — US1: the living pointers name dk-harnesses

- [x] T001 [US1] [kind:docs] [model:mid] Name `data-kinetic/dk-harnesses` (`plugins/plane`) as the plane plugin's home in the living pointers: the README beside the captured documents (their path there, and where they were first captured), the notes of the ledger's stage-evidence and plane-stage-view rows (link-only exits 3 there), the stage contract test's description (the module is `dk_plugin_plane/stage/view.py`) and feature 001's CLI contract. Add the test that holds them and name it in the ledger (FR-001, FR-002, FR-003, SC-001) — `tests/fixtures/stage-status/plane-plugin/README.md`, `capabilities.toml`, `tests/unit/test_stage_contract.py`, `.dk/specs/001-dkv3-port/contracts/cli.md`, `tests/unit/test_plane_plugin_home.py`

## Phase 2 — US2: feature 001's records

- [x] T002 [US2] [kind:docs] [model:fast] Record feature 001's blocker T006-B001 as resolved (delivered 2026-10-07 as dk-harnesses `plugins/plane`, PR #14, `plane--v0.1.0`), point 001's context at it, and add decision D006, which supersedes what D005 says about the plugin's home; D005 stays as written. Test the blocker through `report.blockers` and the decision log by reading it (FR-004, FR-005, FR-007) — `.dk/specs/001-dkv3-port/memory/blockers.md`, `.dk/specs/001-dkv3-port/memory/context.md`, `.dk/memory/decisions.md`, `tests/unit/test_plane_plugin_home.py`

## Phase 3 — US3: the leak rule knows both private marketplaces

- [ ] T003 [US3] [kind:code] [model:mid] Add `data-kinetic/dk-harnesses` to the leak rule's known private sources, keeping `data-kinetic/dkify-marketplace-private`, on the constant's one line (the core line budget is not raised). Test MK013 for a public entry naming each, with a public name as the control, and name the test in the ledger (FR-006, SC-003) — `src/dkify/marketplace.py`, `tests/unit/test_marketplace_leak.py`, `capabilities.toml`
