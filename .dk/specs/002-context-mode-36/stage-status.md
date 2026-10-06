# Feature 002-context-mode-36 — Stage Status (as of 2026-10-06)

**Branch**: feat/dkdevops-418-context-mode-36
**Feature dir**: .dk/specs/002-context-mode-36/
**Pipeline state**: in-progress
**Current stage pointer**: Stage 1
**Last updated by**: /dk-implement (Stage 1 landed) at 2026-10-06T17:16Z

<!-- One PR for the whole feature (D010): each stage is a contiguous commit range inside it, implemented
in order by explicit task range (`/dk-implement T001-T004`, …). No stage closes before that PR merges;
every close needs a person (/dk-stage close). Stage 5 holds the rows that wait on other repositories
and people; it never blocks Stages 1–4 because its rows are in the last phase of tasks.md. -->

## Dashboard

Stage 1 ⏳  Stage 2 ⏳  Stage 3 ⏳  Stage 4 ⏳  Stage 5 ⛔

---

## Stage 1 — The session seam (US1) ⏳

**Entry gate**: spec, plan and tasks analysed (/dk-analyze: no critical or high), baseline suite green on the branch base
**Exit gate type**: code-only-safe
**Exit gate**: the "no key outside Claude Code" planted violation fails and the fixed code passes; frozen attempt fixture carries both fields with none renamed; test_core_line_budget quoted (≤ 12,000); PR merged
**Task range**: T001-T004
**Delegated via**: /dk-implement --spawn (one dk-worker at a time)
**PR**: not opened
**Merge sha**: —

- ⏳ T001 — agent_session_id inside Claude Code only
- ⏳ T002 — redacted gate command on every gate record
- ⏳ T003 — frozen attempt fixture gains both fields
- ⏳ T004 — session-seam ledger row

## Stage 2 — Usage capture and the dk.run.v3 export (US2, US3) ⏳

**Entry gate**: Stage 1 landed on the branch
**Exit gate type**: code-only-safe
**Exit gate**: the three accounting planted violations and the one-byte schema flip fail; export follows contracts/run-usage-export.md; the core-move issue is filed; live step 4 recorded under verification/ (the main-session half an unchecked box); PR merged
**Task range**: T005-T016,T035-T036
**Delegated via**: /dk-implement --spawn (one dk-worker at a time)
**PR**: not opened
**Merge sha**: —

- ⏳ T005 — vendor dk.run.v3.json from 058858bb, digest test
- ⏳ T006 — subset JSON Schema validator
- ⏳ T007 — dkify#537 shell-read port with parity vectors
- ⏳ T008 — structure-only transcript fixtures
- ⏳ T009 — locate and sum usage once per message
- ⏳ T010 — compactions and rereads_after
- ⏳ T011 — extension cohort from the main transcript
- ⏳ T012 — capture: one task.usage per attempt through dkify.emit
- ⏳ T013 — export: validated dk.run.v3 NDJSON
- ⏳ T014 — one-writer guard; readers ignore task.usage
- ⏳ T015 — core-move issue, ledger rows
- ⏳ T016 — live capture and export of this pipeline's attempts
- ⏳ T035 — exclude `<synthetic>` lines; verify calls through Context Mode's shell tools
- ⏳ T036 — strengthen the one-writer scan (review of T014)

## Stage 3 — The Context Mode opt-in (US4; R1 = A, R2 = C) ⏳

**Entry gate**: Stage 2 landed on the branch; R1 and R2 recorded (done 2026-10-06, D009)
**Exit gate type**: code-only-safe
**Exit gate**: P-1…P-12 tests with their planted violations; the guard-parity planted write is blocked; SC-4's differential and scenarios 16–19 recorded under verification/ (or failed with evidence); PR merged
**Task range**: T017-T024,T037
**Delegated via**: /dk-implement --spawn (one dk-worker at a time)
**PR**: not opened
**Merge sha**: —

- ⏳ T017 — the pin and lock from the T025 patch
- ⏳ T018 — no ELv2 package in the repo or the wheel
- ⏳ T019 — runtime bootstrap and check
- ⏳ T020 — per-session mcp.json and settings.json
- ⏳ T021 — plan and tag gates read Context Mode's shell tools (core)
- ⏳ T022 — the launcher
- ⏳ T023 — opt-in and guards ledger rows
- ⏳ T024 — live bootstrap, SC-4 differential, scenarios 16–19
- ⏳ T037 — stop the hooks' npm install (found live by T024)

## Stage 4 — The replay harness (US5, US6) ⏳

**Entry gate**: Stages 2 and 3 landed on the branch
**Exit gate type**: code-only-safe
**Exit gate**: harness unit tests with planted leftovers of each kind; the dry run's four rows and empty leftover check recorded under verification/; the readiness checklist has no blank row; PR merged
**Task range**: T025-T029
**Delegated via**: /dk-implement --spawn (one dk-worker at a time)
**PR**: not opened
**Merge sha**: —

- ⏳ T025 — 3.0's compaction recorder, ported
- ⏳ T026 — the serial forced-compaction harness
- ⏳ T027 — replay ledger row
- ⏳ T028 — dry run with a fake claude
- ⏳ T029 — default-readiness checklist

## Stage 5 — Held on other repositories and people ⛔

**Entry gate**: X-A (017's release/3.0 merge), X-B (dkify-ops run sync), X-C (dk-os 012 amended for 3.6), X-D (dkify#607 on main), the 012 verdict
**Exit gate type**: runtime-green
**Exit gate**: the schema re-pinned to the merge commit with the CI comparison; golden vectors pass; the 20-run replay committed; one record stored in DK-OS staging quoted; the verdict recorded
**Task range**: T030-T034
**Delegated via**: /dk-implement once each blocker clears
**PR**: not opened
**Merge sha**: —

- ⛔ T030 — re-pin to the release/3.0 merge commit + CI comparison (X-A)
- ⛔ T031 — vendor the golden vectors (X-A, T043)
- ⛔ T032 — the 20-run replay on dk-os (X-C, X-D)
- ⛔ T033 — a stored record via GET /v1/run-records (X-B)
- ⛔ T034 — the verdict and the readiness checklist at the verdict (operator)

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

## New decisions by stage

- Planning: D006–D011 (`.dk/memory/decisions.md`).

## Replan history

- 2026-10-06: Stage 3's rows landed on the branch (T017–T024, T037). Live step 6 in verification/step-6-live-opt-in.md: SC-4 failed on the first on run (the hooks' npm), passed after T037; scenarios 14, 15, 17, 18 (confinement depends on the worker's cd, both arms), 19 (mechanism level) recorded; 16 fixture-proven. Stays ⏳ until the PR merges (D010).

- 2026-10-06: T037 added to Stage 3. T024's first live run found Context Mode's hooks running `npm install better-sqlite3` on every call (their dependency check looks under the package, npm ci hoists it): five 120 s stalls and writes to `~/.npm` (SC-4 failed). T024's attempt was abandoned; it re-runs after T037.

- 2026-10-06: Stage 2's rows landed on the branch (T005–T016, T035, T036); live step 4 recorded in verification/step-4-live-capture.md; dkify#615 filed for the core move. Stays ⏳ until the PR merges (D010).

- 2026-10-06: T036 added to Stage 2 as the review follow-up of T014 (its scan only catches a write on the same line as the log name); T015 now needs it.

- 2026-10-06: T035 added to Stage 2 (T009's worker found two gaps the brief leaves open: `<synthetic>` lines, verify calls through Context Mode's shell tools); T012 now needs it.

- 2026-10-06: Stage 1's four rows landed on the branch (T001 94d961ea, T002 5c1d5c71, T003 008cb432, T004 2cf2723a). It stays ⏳ until the feature PR merges and a person closes it (D010).

**Next action**: Run `/dk-implement T025-T029` (Stage 4; Stages 1–3 landed on the branch and close with `/dk-stage close` after the PR merges, D010).
