# Requirements checklist: 016-marketplace-plugins

Specification quality gate for `spec.md`. Tick each item before `/dk-plan`.

## Content quality

- [x] Describes WHAT and WHY; HOW is limited to named contracts the brief fixes (schema IDs, commands, file paths)
- [x] Every user story has a priority and can be tested on its own
- [x] Acceptance scenarios use Given/When/Then
- [x] Non-goals name 3.1 (015), 3.3, 3.4 and 4.0 explicitly
- [x] Dependencies on spec 015 are listed (DEP-1 to DEP-5)

## Requirement completeness

- [x] Every FR is testable and unambiguous (FR-001 to FR-035)
- [x] Every FR maps to at least one user story
- [x] Success criteria are measurable (SC-001 to SC-011)
- [x] No `[NEEDS CLARIFICATION]` markers; decisions are logged (D-016-01 to D-016-17)
- [x] Assumptions documented, including the known gap (consumer repo visibility)
- [x] Clarifications recorded for this feature only (session 2026-09-27, Q1–Q5, autonomous assumptions)

## Owner rulings encoded

- [x] Plugin = integration; harness = tooling naming plugins in `requires.plugins`
- [x] Private first: the only default source is `data-kinetic/dkify-marketplace-private` (FR-009)
- [x] Public path wired and proven against a fixture public marketplace (FR-034, US7, SC-005)
- [x] Visibility on the source, never the entry; optional `scope: customer:<slug>` (FR-002, FR-003)
- [x] Leak rule on every outbound path, with explicit refusals and tests per path (FR-027, FR-029, SC-003)
- [x] `marketplace validate` refuses customer names and private dependencies in public sources (FR-028)
- [x] Auth is the user's own GitHub credentials; missing access is a named hard error (FR-011, FR-012)
- [x] Version-free owners `plugin:<name>`; versions only in the lock (FR-020, FR-021)
- [x] Immutable `<name>--v<semver>` tags (FR-004, FR-018, D-016-05)
- [x] Own pinned runtime environment, never `.dk/.venv`, never imported (FR-026)
- [x] `<plugin>-<verb>` for every agent target; `dk` reserved; collisions refused (FR-006, FR-030)
- [x] Never writes `extraKnownMarketplaces` / `enabledPlugins` (FR-031)
- [x] `kind: harness` validates but `plugin add` refuses it (US9, FR-013)
- [x] `hubspot` + `google` pilots; `connectors` pack retires (FR-032, FR-033)

## Constraints

- [x] Frozen contracts `dk.execution.v2`, `dk.run.sync.v2`, `dk.routing.v1` unchanged (SC-010)
- [x] `upgrade --check` stays pure and offline (FR-023, SC-002)
- [x] `[NOLOG]`: no tokens or secrets in logs or artifacts (FR-035, SC-011)
- [x] Plugin registration change is listed as a DK-OS handoff (DK-OS v3 supersedes Carbon), deferred until after 016
