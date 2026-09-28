# Requirements Checklist: 030-dkv3-fortnight

Spec quality gate for `spec.md`. Tick each item when it holds. Any unticked item is a reason to run `/dk-clarify` before `/dk-plan`.

## Content quality

- [x] Describes WHAT and WHY. CLI verbs, wire schemas and file names that users or agents see are named as interfaces; reuse maps and code paths stay in the brief and the plan.
- [x] Every user story has a priority (P1–P3) and can be tested on its own
- [x] Every acceptance scenario is Given/When/Then
- [x] Assumptions are explicit, including dependencies on DKOSPLAT-50, DK-OS and human-held credentials
- [x] Clarifications section holds only this feature's sessions (no Q&A copied from another feature)

## Requirement completeness

- [x] No `[NEEDS CLARIFICATION]` markers remain (0 of max 3)
- [x] Every FR is testable and unambiguous
- [x] Every FR maps to at least one user story (see traceability below). FR-001–FR-010 are cross-cutting and apply to every story.
- [x] Success criteria are measurable (exit codes, counts, byte identity, dates, p95 ms)
- [x] Requirement homes are referenced, not restated (brief §Requirement homes)

## v3 "done" rule per Plane item

- [x] DKOSPLAT-60: exit-gate home, probe, planted violation (Done guard; stage→cycle refused) (FR-003, FR-014, FR-018, FR-020)
- [x] DKOSPLAT-77 part B: exit-gate home, probe, planted violation (side-branch SHA / failed CI; no evidence) (FR-021–FR-027, FR-054, FR-055)
- [x] DKOSPLAT-77 part A: exit-gate home (010 T136), planted violation + positive control (FR-028–FR-034)
- [x] DKOSPLAT-75: exit-gate home (plan 480), negative controls for #483 and #484, live half an honest unchecked box (FR-035–FR-039)
- [x] DKOSPLAT-61: exit-gate home (011 Phase 4), planted violation through construction, hook and CI (FR-040–FR-047)
- [x] DKOSPLAT-64: exit-gate home (011 after T244), three planted violations (FR-048–FR-053)

## Hard rules

- [x] Frozen schemas untouched; new shapes are new files (FR-005, SC-010)
- [x] Nothing dkify writes ever sets Done (FR-013, FR-014)
- [x] No gate passes on seeing nothing (FR-004)
- [x] Generated files regenerated, never hand-merged (FR-007)
- [x] One parser / allocator / finalizer / ban list per concern (FR-006)
- [x] Stages referred to as `DKOSPLAT-n` + title, never bare `S<n>` (Background)

## Traceability

| Story | Stage | Requirements |
|---|---|---|
| US-1 | 1 | FR-011, FR-012, FR-016, FR-027 |
| US-2 | 1 | FR-013, FR-014 |
| US-3 | 1 | FR-015 |
| US-4 | 1 | FR-017, FR-018, FR-019, FR-020 |
| US-5 | 2 | FR-021, FR-026 |
| US-6 | 2 | FR-022, FR-023, FR-024, FR-025 |
| US-7 | 7 | FR-054, FR-055 |
| US-8 | 3 | FR-028, FR-029, FR-032, FR-033, FR-034 |
| US-9 | 3 | FR-029, FR-030 |
| US-10 | 3 | FR-031 |
| US-11 | 4 | FR-035, FR-038 |
| US-12 | 4 | FR-036, FR-037 |
| US-13 | 4 | FR-039 |
| US-14 | 5 | FR-040, FR-041 |
| US-15 | 5 | FR-043, FR-045 |
| US-16 | 5 | FR-042, FR-044, FR-045 |
| US-17 | 5 | FR-046, FR-047 |
| US-18 | 6 | FR-048 |
| US-19 | 6 | FR-049 |
| US-20 | 6 | FR-050, FR-051 |
| US-21 | 6 | FR-053 |
| US-22 | 6 | FR-052 |
