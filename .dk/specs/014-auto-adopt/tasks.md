# Task Breakdown — 014-auto-adopt

**Branch**: feat/244-auto-adopt
**Spec**: .dk/specs/014-auto-adopt/spec.md
**Plan**: .dk/specs/014-auto-adopt/plan.md

Each row is one task of `plan.md`. The row names the files; the full test code,
implementation code, interfaces, exact error messages and expected test counts are in
the matching `### Task N` section of `plan.md` — implement exactly what that section
says, test-first. Do not run the plan's commit step; `dkify implement` commits.

## Phase 1 — Adopt a feature an interrupted specify left behind (US1, US2, US3)

- [ ] T001 [US1] [US3] Implement `adopt_feature()` and its helpers `_adoptable_feature`, `_adoptable_artifact`, `_record_adoption` (plus the `_CLARIFICATIONS` regex and `hashlib`/`os` imports) per plan.md "Task 1": validate before writing, write payload.feature into the latest specify attempt or an audited adopted attempt, record done for each phase whose artifact exists and stop at the first gap (clarify only with a `## Clarifications` section and no open boundary; never graph), audit actor/reason/sha256 via upsert_payload + repair_projections; append the 22 Task 1 tests to the test file (expect 73 passed in tests/test_auto_pipeline.py) — `src/dkify/pipeline/auto.py`, `tests/test_auto_pipeline.py`
- [ ] T002 [US2] [needs:T001] Add the `dkify auto adopt <run_id> --feature <dir> --reason <text>` CLI command (actor = getpass.getuser(); exit 0 / 1 on PipelineError / 2 on missing option; "Nothing new to adopt" when nothing is recorded), make the resume "unacknowledged prior work" error and the in-run blocked specify detail name `dkify auto adopt <run_id> --feature`, and document the command, per plan.md "Task 2"; append the 6 Task 2 tests (expect 79 passed in tests/test_auto_pipeline.py) — `src/dkify/auto_cli.py`, `src/dkify/pipeline/auto.py`, `tests/test_auto_pipeline.py`, `docs/user-guide/auto.md`, `docs/user-guide/commands.md`

## Dependencies & Execution Order

- T002 needs T001: it imports `adopt_feature` and reuses Task 1's test helpers
  `_interrupted_specify` and `_spec_attempts`. Both tasks write `auto.py` and the test
  file, so they could not share a wave in any case.
- Critical path: T001 → T002. No parallelism.

## Implementation Strategy

Sequential, one PR. Task 1 holds the ledger semantics, Task 2 the operator surface, so
a reviewer can accept one and reject the other.
