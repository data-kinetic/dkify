# Pre-merge checklist: Guided upgrade and repository alignment

**Feature**: `821-guided-upgrade` · **Branch**: `821-guided-upgrade` · **Completed**: 2026-10-21

**Blocking**: None. This checklist records local build evidence within the documented support boundary.

## Requirements

- [x] FR-001: Discovery MUST identify installed and target source, version and commit, including same-version updates and unavailable evidence. *(US1)* — tests/unit/test_upgrade.py; tests/unit/test_upgrade_receipts.py
- [x] FR-002: Preview MUST account for machine impact, effective setting changes, selected projects, exclusions and per-file actions before consent. *(US1, US2, US3)* — tests/unit/test_upgrade_inventory.py; tests/acceptance/test_upgrade_cli.py; cold-preview regression T028
- [x] FR-003: Application MUST use the reviewed immutable target, reject stale inputs and require explicit consent for shared activation and selected mutations. *(US1, US2, US4)* — tests/acceptance/test_upgrade_cli.py; tests/unit/test_upgrade_journal.py
- [x] FR-004: Activation MUST retain and validate recovery material before replacing the tool, record durable progress, and support safe resume or conflict-aware recovery. *(US2)* — tests/acceptance/test_upgrade_recovery.py; tests/unit/test_upgrade_bootstrap.py; verification/T011.md, T026.md
- [x] FR-005: Inventory MUST use registered projects, retain unreachable entries, distinguish worktrees from scratch checkouts and block shared activation while known active work remains. *(US2, US3)* — tests/unit/test_upgrade_inventory.py; tests/acceptance/test_upgrade_cli.py; cold-preview regression T028
- [x] FR-006: Migration MUST preserve user-owned content and apply only supported, ownership-proven actions; every proposed deletion or move MUST have a restorable backup. *(US3)* — tests/unit/test_upgrade_migrations.py; tests/unit/test_upgrade_journal.py
- [x] FR-007: Settings review MUST account for inherited defaults, explicit values, origin, server locks, supported choices and deprecated or unknown entries without erasing customization. *(US1, US3)* — tests/unit/test_upgrade_settings.py; tests/unit/test_upgrade_inventory.py
- [x] FR-008: Agent alignment MUST offer target-supported choices and identify missing binaries and trust steps without silently altering provider installations, credentials or model selections. *(US3)* — tests/unit/test_upgrade_settings.py; tests/acceptance/test_upgrade_fleet.py
- [x] FR-009: Doctor diagnostics MUST support stable machine-readable findings and post-upgrade validation; warnings, refusals and missing proof MUST remain visible. *(US1, US3, US5)* — tests/unit/test_upgrade_doctor.py; tests/acceptance/test_upgrade_fleet.py
- [x] FR-010: Interactive and automated interfaces MUST share the same plan, consent rules and outcomes, including cancellation before mutation. *(US4)* — tests/acceptance/test_upgrade_cli.py; tests/acceptance/test_upgrade_tui.py
- [x] FR-011: A dedicated alignment skill MUST guide review and verification in the current agent session without a nested agent execution service. *(US5)* — tests/unit/test_upgrade_skills.py; verification/T017.md and T017-forward-review.md
- [x] FR-012: A separate memory audit skill MUST produce evidence-linked recommendations for memories, principles, constitution, decisions and related instructions without changing them by default. *(US5)* — tests/unit/test_upgrade_memory_audit.py; verification/T018.md and T018-forward-review.md (bounded fixture evidence, disclosed redaction limits)
- [x] FR-013: Completion MUST enumerate verified, deferred, blocked, awaiting-trust and failed outcomes and provide next actions, including the optional memory audit. *(US2, US3, US4, US5)* — tests/acceptance/test_upgrade_fleet.py; tests/acceptance/test_upgrade_end_to_end.py
- [x] FR-014: Supported format upgrades MUST be explicit; unsupported legacy formats MUST be identified with a documented bridge or manual route, without claiming universal conversion. *(US3)* — tests/unit/test_upgrade_migrations.py; UPGRADING.md
- [x] SC-001: Every project in a test inventory appears exactly once as selected or explicitly excluded; no unreachable registration is lost. — tests/acceptance/test_upgrade_fleet.py; end-to-end mixed inventory
- [x] SC-002: Preview fixtures change zero installed-tool, configuration or project-content bytes; explicitly requested plan/cache artifacts are the only writes. — tests/unit/test_upgrade_inventory.py; tests/acceptance/test_upgrade_cli.py::test_actual_cli_first_cold_plan_preserves_entire_runtime; tests/acceptance/test_upgrade_end_to_end.py preservation snapshots
- [x] SC-003: Preservation fixtures retain all user-owned or conflicting bytes, and every selected setting and file receives a classified outcome. — tests/unit/test_upgrade_settings.py; tests/unit/test_upgrade_migrations.py; fleet preservation
- [x] SC-004: Every injected failure at a declared mutation boundary resumes safely or yields a precise recovery/conflict result; no unverified restoration is reported as successful. — tests/unit/test_upgrade_journal.py; tests/acceptance/test_upgrade_recovery.py; bounded support documentation
- [x] SC-005: Identical inputs and target produce an identical canonical action digest; a repeat application of a completed plan produces no further migration changes. — tests/unit/test_upgrade_migrations.py; tests/acceptance/test_upgrade_end_to_end.py repeat controls
- [x] SC-006: Both terminal and structured-output scenarios exercise selection, refusal, cancellation, partial completion and recovery without hanging. — tests/acceptance/test_upgrade_tui.py; tests/acceptance/test_upgrade_end_to_end.py; tests/acceptance/test_upgrade_cli.py
- [x] SC-007: Memory-audit fixtures identify planted contradictions with evidence and leave all audited source bytes unchanged. — independent memory skill forward fixture report plus exact audited source hashes

## User stories

- [x] US1: acceptance scenarios pass — test_upgrade_cli.py same-version/provenance controls; test_upgrade_end_to_end.py cold preview and exact inventory.
- [x] US2: acceptance scenarios pass — test_upgrade_recovery.py actual offline/interruption/conflict controls; verification/T011.md, T026.md and terminal recovery in T020.
- [x] US3: acceptance scenarios pass — test_upgrade_settings.py, test_upgrade_migrations.py and test_upgrade_end_to_end.py mixed-fleet preservation/action accounting.
- [x] US4: acceptance scenarios pass — test_upgrade_tui.py real PTYs and test_upgrade_end_to_end.py actual xterm/dumb/automation flows.
- [x] US5: acceptance scenarios pass — verification/T017-forward-review.md and T018-forward-review.md independent fixture exercises; shipped reader/skills tests.

## Tasks and gates

- [x] TASKS: All 28 tasks are landed, the graph is valid, and no active feature blocker or critical/high finding remains.
- [x] GATES: Combined full gates and serial timing pass; startup, dependency and core budgets hold.

## Quality

- [x] PRESERVATION: User choices, policy, ownership metadata, Git state and the read-only DK-OS connection are preserved by the tested workflow.
- [x] AUDIT: Alignment and memory-audit recommendations retain authority and source preservation; repairs require separately scoped approval.
- [x] DRAFTS: All four original untracked user drafts retain their original SHA-256 hashes.

## Deployment

- [x] LOCAL: Deployment is N/A for this build: all six stages close locally; supported migration/recovery/manual routes are documented.

## Evidence

| Item | Evidence |
|---|---|
| FR-001 | tests/unit/test_upgrade.py; tests/unit/test_upgrade_receipts.py; combined full gate passed. |
| FR-002 | tests/unit/test_upgrade_inventory.py; tests/acceptance/test_upgrade_cli.py; cold-preview regression T028; combined full gate passed. |
| FR-003 | tests/acceptance/test_upgrade_cli.py; tests/unit/test_upgrade_journal.py; combined full gate passed. |
| FR-004 | tests/acceptance/test_upgrade_recovery.py; tests/unit/test_upgrade_bootstrap.py; verification/T011.md, T026.md; combined full gate passed. |
| FR-005 | tests/unit/test_upgrade_inventory.py; tests/acceptance/test_upgrade_cli.py; cold-preview regression T028; combined full gate passed. |
| FR-006 | tests/unit/test_upgrade_migrations.py; tests/unit/test_upgrade_journal.py; combined full gate passed. |
| FR-007 | tests/unit/test_upgrade_settings.py; tests/unit/test_upgrade_inventory.py; combined full gate passed. |
| FR-008 | tests/unit/test_upgrade_settings.py; tests/acceptance/test_upgrade_fleet.py; combined full gate passed. |
| FR-009 | tests/unit/test_upgrade_doctor.py; tests/acceptance/test_upgrade_fleet.py; combined full gate passed. |
| FR-010 | tests/acceptance/test_upgrade_cli.py; tests/acceptance/test_upgrade_tui.py; combined full gate passed. |
| FR-011 | tests/unit/test_upgrade_skills.py; verification/T017.md and T017-forward-review.md; combined full gate passed. |
| FR-012 | tests/unit/test_upgrade_memory_audit.py; verification/T018.md and T018-forward-review.md (bounded fixture evidence, disclosed redaction limits); combined full gate passed. |
| FR-013 | tests/acceptance/test_upgrade_fleet.py; tests/acceptance/test_upgrade_end_to_end.py; combined full gate passed. |
| FR-014 | tests/unit/test_upgrade_migrations.py; UPGRADING.md; combined full gate passed. |
| SC-001 | tests/acceptance/test_upgrade_fleet.py; end-to-end mixed inventory; combined full gate passed. |
| SC-002 | tests/unit/test_upgrade_inventory.py; tests/acceptance/test_upgrade_cli.py::test_actual_cli_first_cold_plan_preserves_entire_runtime; tests/acceptance/test_upgrade_end_to_end.py preservation snapshots; combined full gate passed. |
| SC-003 | tests/unit/test_upgrade_settings.py; tests/unit/test_upgrade_migrations.py; fleet preservation; combined full gate passed. |
| SC-004 | tests/unit/test_upgrade_journal.py; tests/acceptance/test_upgrade_recovery.py; bounded support documentation; combined full gate passed. |
| SC-005 | tests/unit/test_upgrade_migrations.py; tests/acceptance/test_upgrade_end_to_end.py repeat controls; combined full gate passed. |
| SC-006 | tests/acceptance/test_upgrade_tui.py; tests/acceptance/test_upgrade_end_to_end.py; tests/acceptance/test_upgrade_cli.py; combined full gate passed. |
| SC-007 | independent memory skill forward fixture report plus exact audited source hashes; combined full gate passed. |
| US1 | test_upgrade_cli.py same-version/provenance controls; test_upgrade_end_to_end.py cold preview and exact inventory.; combined full gate passed. |
| US2 | test_upgrade_recovery.py actual offline/interruption/conflict controls; verification/T011.md, T026.md and terminal recovery in T020.; combined full gate passed. |
| US3 | test_upgrade_settings.py, test_upgrade_migrations.py and test_upgrade_end_to_end.py mixed-fleet preservation/action accounting.; combined full gate passed. |
| US4 | test_upgrade_tui.py real PTYs and test_upgrade_end_to_end.py actual xterm/dumb/automation flows.; combined full gate passed. |
| US5 | verification/T017-forward-review.md and T018-forward-review.md independent fixture exercises; shipped reader/skills tests.; combined full gate passed. |
| TASKS | `dkify --json tasks`: landed28/total28, waiting0/held0/runnable0; `analysis.json`; `memory/blockers.md`. |
| GATES | Full run20261021T155904-d128b4: 3824passed, no skips; serial timing46passed; core18309/18350. See `../verification/stage6.md`. |
| PRESERVATION | `test_upgrade_settings.py`, `test_upgrade_migrations.py`, `test_upgrade_end_to_end.py`; `verification/T014.md`, `T015.md`, `T020.md`. |
| AUDIT | `verification/T017-forward-review.md`, `T018-forward-review.md`; shipped reader tests and independently recomputed fixture byte/mode manifests. |
| DRAFTS | Independent comparison with `.dk/runs/821-guided-upgrade-drafts.json`; result `.dk/runs/821-final-drafts-proof.json`. |
| LOCAL | `stage-status.md` pipeline done; `UPGRADING.md`; build.pr=none. No real tool/fleet upgrade, push, PR, release or version bump was performed for this feature. |

`dkify check` passed config, sync, graph and harness. Tags were skipped because no error-severity tag is active and `check.require_tags=false`; model was skipped because no `.dk/model/` exists. Structural memory-hygiene regressions passed in the suite. Jev is not configured; independent agent reviews are recorded separately in `memory/build.json` and `verification/`.

Recovery proof is limited to the measured platform/uv/interpreter/native-dependency matrix. Unrecognized partial files are preserved and reported for manual recovery. Semantic audit evidence comes from independent synthetic fixture exercises; the final audit disclosed conservatively withheld authority evidence and does not claim universal detection or redaction.
