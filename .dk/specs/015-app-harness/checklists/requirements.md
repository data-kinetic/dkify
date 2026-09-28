# Requirements Checklist: 015-app-harness

Spec quality gate for `spec.md`. Tick each item when it holds; any unticked item is a reason to run `/dk-clarify` before `/dk-plan`.

## Content quality

- [x] Describes WHAT and WHY; implementation choices are left to the plan (named contracts, CLI verbs and manifest fields are user-visible interfaces, not implementation)
- [x] Every user story has a priority (P1–P3) and is independently testable
- [x] Every acceptance scenario is Given/When/Then
- [x] Assumptions are explicit, including constraints carried over from lessons
- [x] Clarifications section is empty (no Q&A copied from another feature)

## Requirement completeness

- [x] No `[NEEDS CLARIFICATION]` markers remain (0 of max 3)
- [x] Every FR is testable and unambiguous
- [x] Every FR maps to at least one user story (see traceability below)
- [x] Success criteria are measurable (counts, exit codes, byte identity)
- [x] Scope boundary to spec 016 is stated (marketplaces, plugins, `harness:` owner, lock, eject)

## #439 acceptance coverage

- [x] 1. `dk.app-harness.v1` schema and `dk.app-harness-cli.v1` contract (FR-001, FR-002)
- [x] 2. App plan builder always in init/upgrade/--check; repo-relative source; context block lists commands and links RULES.md (FR-010, FR-013, FR-022)
- [x] 3. Owner `app:<name>`; whole-harness removal; invalid blocks without pruning (FR-013, FR-018–FR-020)
- [x] 4. `requires.dkify` at render and verify (FR-020, FR-021, FR-024b)
- [x] 5. Non-`dk-` command-ID path; `dk` reserved; collision refusal (FR-006–FR-009, FR-028, FR-029)
- [x] 6. Render rules; description from SKILL.md; `source_sha256` filled (FR-011–FR-013)
- [x] 7. `dkify harness verify [name]` (FR-023–FR-027)
- [x] 8. `pack add` deprecation warning (FR-030)

## Owner rulings (2026-09-27)

- [x] Dashed command IDs everywhere, resolved by registry; `dk` and core verbs reserved (FR-006–FR-009, FR-031, FR-032)
- [x] Dotted pack IDs migrate through `upgrade`, pristine replaced, edited kept, `--check` pure, rc1 fixture (US-10, FR-033, FR-034, SC-010)
- [x] An app run enters the ledger through `runtime.invoke` (FR-035)
- [x] DK-OS supersedes Carbon: app runs local, named refusal `app-command-local-only`, frozen contracts unchanged (FR-029, A002)

## Hard rules

- [x] dkify never writes into `harness/` (FR-014)
- [x] Edited renders are reported and kept, never silently replaced (FR-018, FR-019, US-2 edge case)
- [x] `upgrade --check` stays pure (FR-017, Assumptions)
- [x] Frozen schemas untouched (FR-029, SC-007)
- [x] Harness CLI is subprocess-only, never imported, never `.dk/.venv` (FR-015, FR-027)

## Traceability

| Story | Requirements |
|---|---|
| US-1 | FR-001, FR-003–FR-005, FR-010–FR-016 |
| US-2 | FR-013, FR-016, FR-017 |
| US-3 | FR-002, FR-023–FR-027 |
| US-4 | FR-018–FR-020 |
| US-5 | FR-006–FR-008 |
| US-6 | FR-020, FR-021 |
| US-7 | FR-009, FR-028, FR-029 |
| US-8 | FR-022 |
| US-9 | FR-030 |
