# Tasks: 821-guided-upgrade

All production additions depend on recording T004. Nick approved local stage closure and a 17,350-line cap (+2,000) on 2026-10-21; T004 applied that ruling; Nick subsequently approved18,350 (+1,000), verified atT022. Startup/dependency limits remain. Experiments are maintainer-only, never a hidden production updater. Tests use isolated machine/project state.

## Phase 1 — Setup

- [x] T001 [P] [kind:setup] [model:mid] Measure the current core footprint and document concrete allocation/reclaim options without changing the cap (FR-001, FR-004) — `scripts/upgrade_footprint.py`, `tests/unit/test_upgrade_footprint.py`, `.dk/specs/821-guided-upgrade/verification/core-allocation.md`
- [x] T002 [P] [kind:test] [model:premium] Prove actual isolated uv replacement and offline recovery across declared interruption boundaries (FR-004, SC-004) — `scripts/upgrade_recovery_spike.py`, `tests/unit/test_upgrade_spikes.py`, `.dk/specs/821-guided-upgrade/verification/recovery.md`

## Phase 2 — Foundational

- [x] T003 [kind:setup] [model:mid] Define data-only plan/run/install contracts with fixture controls and typed diagnostic codes (FR-002, FR-003, FR-004, FR-009, FR-013) — `schemas/dk.upgrade.plan.v1.json`, `schemas/dk.upgrade.run.v1.json`, `schemas/dk.upgrade.install.v1.json`, `tests/fixtures/upgrade/`, `tests/unit/test_upgrade_contracts.py`, `.dk/specs/821-guided-upgrade/contracts/diagnostics.md`

## Phase 3 — Operator allocation

- [x] T004 [kind:setup] [model:premium] Record Nick's approved 17,350-line allocation and bounded recovery support before production additions (FR-004) — `.dk/specs/821-guided-upgrade/verification/T004.md`, `.dk/memory/decisions.md`, `tests/acceptance/test_budgets.py`

## Phase 4 — US1 read-only discovery and preview

- [x] T005 [US1] [kind:refactor] [model:premium] Extract typed doctor collection with stable codes while preserving current output and exit behavior (FR-009) — `src/dkify/doctor.py`, `tests/unit/test_doctor_hygiene.py`, `tests/unit/test_upgrade_doctor.py`, `.dk/specs/821-guided-upgrade/contracts/diagnostics.md`
- [x] T006 [P] [US1] [kind:code] [model:premium] Resolve trusted immutable upstream commits and installed provenance without touching the installation (FR-001, FR-003) — `src/dkify/upgrade.py`, `tests/unit/test_upgrade.py`
- [x] T021 [US1] [needs:T006] [kind:code] [model:premium] Isolate trusted discovery from caller Git configuration, reject external launchers and validate staged sources without executable Git metadata (FR-001, FR-003) — `src/dkify/upgrade.py`, `tests/unit/test_upgrade.py`
- [x] T007 [US1] [needs:T005,T006,T021] [kind:code] [model:premium] Assess registered worktrees and configuration/ownership changes through a pure target-owned preview path (FR-002, FR-005, FR-007, FR-008) — `src/dkify/upgrade.py`, `src/dkify/scaffold.py`, `src/dkify/config.py`, `src/dkify/render.py`, `tests/unit/test_upgrade_inventory.py`, `tests/unit/test_sync_check.py`, `schemas/dk.upgrade.plan.v1.json`, `schemas/dk.upgrade.run.v1.json`, `tests/unit/test_upgrade_contracts.py`
- [x] T008 [US1] [needs:T007] [kind:code] [model:mid] Register nonmutating check/plan modes with canonical fingerprints and structured outcomes (FR-001, FR-002, FR-003, FR-010, FR-013, SC-002, SC-005) — `src/dkify/upgrade.py`, `src/dkify/cli.py`, `tests/acceptance/test_upgrade_cli.py`

## Phase 5 — US2 recoverable shared activation

- [x] T009 [P] [US2] [kind:code] [model:premium] Publish additive source/share receipts with same-version commit validation and preserved caches (FR-001, FR-004, FR-006) — `src/dkify/__init__.py`, `src/dkify/paths.py`, `src/dkify/scaffold.py`, `src/dkify/upgrade.py`, `install.sh`, `tests/unit/test_upgrade_receipts.py`, `tests/unit/test_paths_layers.py`, `tests/acceptance/test_override.py`
- [x] T010 [US2] [needs:T009] [kind:code] [model:premium] Implement private durable journal and conflict-aware file restoration with machine/project locks (FR-003, FR-004, FR-006, SC-004) — `src/dkify/upgrade.py`, `src/dkify/upgrade_bootstrap.py`, `src/dkify/share/data/dk.upgrade.plan.v1.json`, `src/dkify/share/data/dk.upgrade.run.v1.json`, `src/dkify/share/data/dk.upgrade.install.v1.json`, `tests/unit/test_upgrade_journal.py`
- [x] T023 [US2] [needs:T011] [kind:test] [model:premium] Make live installer observation tolerate atomic journal replacement while retaining strict recovery checks (FR-004, SC-004) — `tests/acceptance/test_upgrade_recovery.py`
- [x] T022 [US2] [needs:T010,T023] [kind:setup] [model:premium] Record/apply Nick's approved additional 1,000-line allocation to 18,350 (FR-004) — `tests/acceptance/test_budgets.py`, `.dk/memory/decisions.md`, `.dk/specs/821-guided-upgrade/verification/T022.md`
- [x] T011 [US2] [needs:T009,T010] [kind:code] [model:premium] Implement stable external uv handoff and offline reconstruction using the proven support boundary (FR-004) — `src/dkify/upgrade_bootstrap.py`, `tests/unit/test_upgrade_bootstrap.py`, `tests/acceptance/test_upgrade_recovery.py`
- [x] T012 [US2] [needs:T011,T022] [kind:code] [model:premium] Wire apply/resume/rollback with exact-plan consent and fresh activity/input validation (FR-003, FR-004, FR-005, FR-010, FR-013) — `src/dkify/upgrade.py`, `tests/acceptance/test_upgrade_cli.py`, `tests/acceptance/test_upgrade_recovery.py`

- [x] T024 [US2] [needs:T012] [kind:code] [model:premium] Correct operation-specific restoration/remaining-scope consent and existing-run precondition diagnostics/change accounting (FR-003, FR-004, FR-010, FR-013) — `src/dkify/upgrade.py`, `tests/acceptance/test_upgrade_cli.py`, `tests/acceptance/test_upgrade_recovery.py`

## Phase 6 — US3 selected repository alignment

- [x] T013 [US3] [kind:code] [model:premium] Apply declared modern-format ownership migrations with reversible file actions and legacy refusal (FR-006, FR-014, SC-003, SC-005) — `src/dkify/upgrade.py`, `src/dkify/scaffold.py`, `tests/unit/test_upgrade_migrations.py`
- [x] T025 [US2] [needs:T013] [kind:code] [model:mid] Refuse forward retries of restored upgrade runs without changing recovery state or artifacts (FR-003, FR-004, FR-010, FR-013) — `src/dkify/upgrade.py`, `tests/acceptance/test_upgrade_cli.py`

- [x] T026 [US2] [needs:T025] [kind:test] [model:premium] Observe a proven live installer interruption boundary and prove unrecognized partial-file refusal without weakening recovery checks (FR-004, SC-004) — `tests/acceptance/test_upgrade_recovery.py`

- [x] T014 [US3] [needs:T013,T025,T026] [kind:code] [model:premium] Align reviewed layered settings and agent surfaces while preserving inheritance and server locks (FR-007, FR-008) — `src/dkify/upgrade.py`, `src/dkify/config.py`, `tests/unit/test_upgrade_settings.py`, `tests/acceptance/test_upgrade_cli.py`
- [x] T015 [US3] [needs:T014] [kind:code] [model:mid] Validate selected roots and report verified/manual/trust/partial outcomes with next actions (FR-009, FR-013, SC-001, SC-003) — `src/dkify/upgrade.py`, `tests/acceptance/test_upgrade_fleet.py`

## Phase 7 — US4 terminal experience

- [x] T016 [US4] [kind:code] [model:mid] Add selectable terminal review with resize/cancel and numbered-prompt fallback over the common plan engine (FR-010, SC-006) — `src/dkify/upgrade_ui.py`, `src/dkify/upgrade.py`, `tests/acceptance/test_upgrade_tui.py`

## Phase 8 — US5 alignment and memory skills

- [x] T027 [US5] [needs:T016] [kind:test] [model:mid] Keep doctor missing-skill count assertions exact as the canonical catalog grows (FR-009, FR-011, FR-012) — `tests/acceptance/test_context_truth.py`

- [x] T017 [US5] [needs:T027] [kind:docs] [model:premium] Ship the current-session alignment skill with scoped approval and doctor verification guidance (FR-011) — `src/dkify/share/commands/dk-upgrade.md`, `tests/unit/test_skill_lint.py`, `tests/unit/test_upgrade_skills.py`, `AGENTS.md`
- [x] T018 [US5] [needs:T027,T017] [kind:docs] [model:mid] Ship the evidence-linked recommendation-only memory audit skill with authority and nonmutation controls (FR-012, SC-007) — `src/dkify/share/commands/dk-memory-audit.md`, `tests/unit/test_upgrade_memory_audit.py`, `AGENTS.md`

## Phase 9 — Polish and integration

- [x] T019 [kind:docs] [model:mid] Document the upgrade/recovery support matrix and current installer/legacy behavior (FR-013, FR-014) — `UPGRADING.md`, `docs/development.md`, `AGENTS.md`, `.dk/ground/upgrade.md`, `.dk/specs/821-guided-upgrade/quickstart.md`, `README.md`, `.dk/specs/821-guided-upgrade/contracts/cli.md`, `.dk/specs/821-guided-upgrade/contracts/migrations-and-skills.md`, `.dk/specs/821-guided-upgrade/contracts/diagnostics.md`, `.dk/specs/821-guided-upgrade/data-model.md`
- [x] T028 [US1] [needs:T019] [kind:code] [model:mid] Prevent watchdog startup bytecode writes and prove cold installed preview preserves runtime bytes (FR-002, SC-002) — `src/dkify/proc.py`, `tests/unit/test_proc.py`, `tests/acceptance/test_upgrade_cli.py`

- [x] T020 [needs:T028] [kind:test] [model:premium] Prove the complete isolated fleet workflow including preservation, recovery and noninteractive controls (FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012, FR-013, FR-014) — `tests/acceptance/test_upgrade_end_to_end.py`, `tests/fixtures/upgrade/`
