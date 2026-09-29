# Tasks: 001-dkv3-port

<!-- One phase on purpose: the five stages are independent PRs cut from the spec branch, so
edges exist only where one stage's code needs another's ([needs:]). A phase boundary would
make every later stage wait on every earlier one. Stage ranges: S1 T001–T005 (DKOSPLAT-77),
S2 T006–T007 (DKOSPLAT-60), S3 T008–T010 (DKOSPLAT-75), S4 T011–T014 (DKOSPLAT-61),
S5 T015–T018 (DKOSPLAT-64). Each row carries its test; its red run on `main` is quoted in the PR. -->

## Phase 1 — Port, one stage per Plane item

- [x] T001 [US1] [kind:refactor] [model:mid] Move default_branch into paths and let changed_files take pathspecs, keeping `tags --changed` unchanged (FR-002, FR-006) — `src/dkify/paths.py`, `src/dkify/tags.py`, `tests/unit/test_tags.py`
- [x] T002 [US1] [needs:T001] [kind:code] [model:premium] Parse and record stage evidence, derive closure, and add stage evidence, stage verify and close --no-evidence (FR-001–FR-005) — `src/dkify/stage.py`, `tests/unit/test_stage_evidence.py`, `tests/unit/_schema.py`
- [x] T003 [US3] [needs:T002] [kind:code] [model:mid] Copy the frozen v1 stage-status schema, generate v2 from code, and emit both views from stage verify (FR-008) — `schemas/dk.stage-status.v1.json`, `schemas/dk.stage-status.v2.json`, `src/dkify/stage.py`, `tests/unit/test_stage_schema.py`
- [x] T004 [US2] [needs:T001] [kind:code] [model:premium] Add the branch plan-gate mode as the default, with a fallback note and the p95 budget kept (FR-006, FR-007) — `src/dkify/hooks.py`, `src/dkify/share/config.defaults.toml`, `tests/acceptance/test_plan_gate_branch.py`
- [x] T005 [US1] [needs:T002,T003,T004] [kind:docs] [model:fast] Document evidence in the dk-stage body and template, and add the stage-evidence and plan-gate-branch ledger rows — `src/dkify/share/commands/dk-stage.md`, `src/dkify/share/templates/stage-status.md`, `capabilities.toml`
- [x] T006 [US3] [needs:T003] [kind:test] [model:mid] Pin the Plane plugin's consumer contract on a three-stage fixture, with a planted field drop (FR-009) — `tests/fixtures/stage-status/three-stage/`, `tests/unit/test_stage_contract.py`
- [ ] T007 [US3] [needs:T006] [kind:docs] [model:fast] Record the DKOSPLAT-60 plugin acceptance list in the plugins design and add the plane-stage-view ledger row — `_research/native/plugins-harness.md`, `capabilities.toml`
- [x] T008 [US4] [kind:code] [model:mid] Warn once when the event log cannot be appended, leaving the command result unchanged (FR-010) — `src/dkify/emit.py`, `tests/unit/test_seam.py`
- [x] T009 [US4] [needs:T008] [kind:code] [model:mid] Append each attempt line with one O_APPEND write (FR-011) — `src/dkify/runlog.py`, `tests/unit/test_seam.py`
- [x] T010 [US4] [needs:T009] [kind:code] [model:mid] Mirror only complete lane log lines, each once, and add the seam-integrity ledger row (FR-012) — `src/dkify/swarm.py`, `tests/unit/test_seam.py`, `capabilities.toml`
- [x] T007 [US3] [needs:T006] [kind:docs] [model:fast] Record the DKOSPLAT-60 plugin acceptance list in the plugins design and add the plane-stage-view ledger row — `_research/native/plugins-harness.md`, `capabilities.toml`
- [ ] T008 [US4] [kind:code] [model:mid] Warn once when the event log cannot be appended, leaving the command result unchanged (FR-010) — `src/dkify/emit.py`, `tests/unit/test_seam.py`
- [ ] T009 [US4] [needs:T008] [kind:code] [model:mid] Append each attempt line with one O_APPEND write (FR-011) — `src/dkify/runlog.py`, `tests/unit/test_seam.py`
- [ ] T010 [US4] [needs:T009] [kind:code] [model:mid] Mirror only complete lane log lines, each once, and add the seam-integrity ledger row (FR-012) — `src/dkify/swarm.py`, `tests/unit/test_seam.py`, `capabilities.toml`
- [ ] T011 [US5] [kind:code] [model:premium] Move the attribution parser into one module that reads 3.x and 3.5 rule files, bans and several identities, and route every commit message through one finalizer (FR-013, FR-014) — `src/dkify/attribution.py`, `src/dkify/taskrun.py`, `src/dkify/swarm.py`, `tests/unit/test_attribution.py`
- [ ] T012 [US5] [needs:T011] [kind:code] [model:premium] Install a commit-msg hook from sync when attribution is on and no hook manager is present, and make the context line say so truthfully (FR-015) — `src/dkify/hooks.py`, `src/dkify/scaffold.py`, `src/dkify/context.py`, `tests/acceptance/test_attribution_cli.py`, `tests/acceptance/test_init_sync.py`
- [ ] T013 [US5] [needs:T012] [kind:code] [model:mid] Add the attribution check command and the check leg, and fetch the base in the CI template (FR-016) — `src/dkify/attribution.py`, `src/dkify/cli.py`, `src/dkify/check.py`, `src/dkify/share/templates/github-ci.yml`, `tests/acceptance/test_attribution_cli.py`
- [ ] T014 [US5] [needs:T013] [kind:code] [model:mid] Report malformed rules, several identities and a missing or shadowed hook in doctor, and turn attribution-commit-msg green (FR-017) — `src/dkify/doctor.py`, `tests/acceptance/test_attribution_cli.py`, `capabilities.toml`
- [ ] T015 [US6] [kind:code] [model:premium] Merge append-only memory-file conflicts during swarm merge and keep the abort for overlapping edits (FR-018) — `src/dkify/swarm.py`, `tests/unit/test_memory_truth.py`
- [ ] T016 [US6] [needs:T015] [kind:code] [model:mid] Renumber new unscoped or duplicate blocker headings at task verify with the one allocator, and tell agents never to hand-allocate ids (FR-019) — `src/dkify/taskrun.py`, `src/dkify/share/commands/dk-implement.md`, `tests/unit/test_memory_truth.py`
- [ ] T017 [US6] [kind:code] [model:mid] Keep a hand-edited AGENTS block with a warning by its recorded hash, and never replace or write through a symlinked context file (FR-020, FR-021) — `src/dkify/scaffold.py`, `tests/acceptance/test_context_truth.py`
- [ ] T018 [US6] [needs:T014,T017] [kind:code] [model:mid] Check the block's enforcement claims and symlinked context files in doctor, add the squash-merge rationale, and add the ledger rows (FR-022, FR-023) — `src/dkify/doctor.py`, `src/dkify/share/templates/attribution.md`, `tests/acceptance/test_context_truth.py`, `capabilities.toml`
