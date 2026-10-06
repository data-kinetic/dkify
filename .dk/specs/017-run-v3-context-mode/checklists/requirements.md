# Requirements checklist: 017-run-v3-context-mode

Specification quality gate for `spec.md`. Tick each item before `/dk-plan`.

> **Retarget (2026-10-06, D044).** The gate was passed on the original six-story spec. Since the
> Retarget, US-4–US-6 and FR-022–FR-039 are out of scope (kept in place), FR-040/FR-041 are amended
> and FR-042 (golden vectors) and FR-043 (opt-in removal) are added from the binding brief. The
> items below that name US-4–US-6 or P-1…P-10 describe the kept-as-input text, not owed work.

## Content quality

- [x] Describes WHAT and WHY. HOW is limited to the named contracts the brief fixes (schema ids, config key, command, event names, pin)
- [x] Every user story has a priority (US-1–3 P1, US-4–5 P2, US-6 P3) and an independent test
- [x] Acceptance scenarios use Given/When/Then and cover brief Acceptance 1–21 (including 8a/8b, amendment X-2)
- [x] Out of scope names spec 030 S7, the dk-os and rocksteady halves, hosted Context Mode, and DKOSPLAT-83…86

## Requirement completeness

- [x] Every FR is testable and unambiguous (FR-001 to FR-041)
- [x] Every FR maps to at least one user story (accounting → US-1, compactions → US-2, wire → US-3, opt-in → US-4, pilot → US-5, 3.5/process → US-6)
- [x] Success criteria are measurable (SC-001 to SC-007) with baselines where the brief gives one
- [x] No `[NEEDS CLARIFICATION]` markers. The brief decided every fork, and A-8 (stale marker) is an open question that a live test settles
- [x] Assumptions documented (A-1 to A-10)
- [x] Clarifications section empty for this new feature

## Constraints carried

- [x] `[FROZN]`: v1/v2, telemetry v1 and the hosted result stay byte-identical, and PINNED is unchanged (FR-016, FR-018, SC-003)
- [x] `[VERSN]`: `dk.run.v3.json` is generated, never hand-extracted (FR-018)
- [x] `[ZVAL]`: v3 validated before queueing, and the hook parser validates types (FR-014, FR-019)
- [x] `[LOUD]`: unknown is null, never 0 or [] (FR-003, FR-011, FR-012, FR-032)
- [x] `[NOLOG]` / `[PRIVY]`: only integers and `extensions` leave the run (FR-013, FR-033)
- [x] `[ENVSEP]`: Context Mode forced off for dispatched executions, by mechanism (FR-024)
- [x] `[NODUP]`: S7 and DKOSPLAT-83…87 are not re-implemented (`rereads_after` reuses DKOSPLAT-87's `tool_calls` and shares `score_run`'s "files read" helper), and the brief's Reuse map binds the plan (FR-012, FR-020, header)
- [x] `[NOHRN]`: nothing written under an app's `harness/` (no FR touches one)
- [x] `[GATENEG]`: a planted violation for every new check (FR-041)
- [x] P-1 … P-10 isolation constraints are covered by FR-025 … FR-033
- [x] Guidelines with no CI check are labelled as such (FR-040)

## Carried to /dk-plan

- [ ] `contracts/dk.run.v3.md` with the brief's binding schema block, verbatim (PR-A)
- [ ] Reuse map rows 1–34 resolved against the code in this tree (DKOSPLAT-83…86 now merged)
- [ ] #505 follow-up commit on `docs/030-spec-kit` (FR-020)
