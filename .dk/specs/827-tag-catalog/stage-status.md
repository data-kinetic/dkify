# Feature 827-tag-catalog — Stage Status (as of 2026-10-23)

**Branch**: 827-tag-catalog
**Feature dir**: .dk/specs/827-tag-catalog/
**Pipeline state**: init
**Current stage pointer**: Stage 0
**Last updated by**: /dk-stage init at 2026-10-23T15:55Z

## Dashboard

Stage 0 ⏳  Stage 1 ⏳  Stage 2 ⏳  Stage 3 ⏳  Stage 4 ⏳  Stage 5 ⏳  Stage 6 ⏳

Seven stages, one PR each, as the architecture pass orders them: the planning PR, a measured spike, the catalog core
behind Nick's core-line ruling (T007, held), then catalog content (Stage 3) and proof reuse (Stage 4) side by side in
two worktrees from the Stage 2 merge, then pull-request modes and the template, then documentation and the final
proof. Every stage is `code-only-safe`: nothing reaches a consumer until Nick cuts 3.11.0 after Stage 6, and
`check.pr_mode` defaults to `full`.

`.dk/memory/decisions.md` is appended only by T007 and T032, not at each stage close: 823 appends at every stage and a
conflicting PR is sent back to In Progress. A stage close lists its decision ids under "New decisions by stage".

## Stage 0 — Specification and plan ⏳

**Entry gate**: the coordinator brief and the 2026-10-23 architecture pass; 827 free on every ref
**Exit gate type**: code-only-safe
**Exit gate**: spec, plan, contracts and tasks committed on the local branch; graph check clean; analysis.json with no open critical or high finding; Philipp opens the planning PR and Nick merges it
**Task range**: none (planning artefacts only; `dkify stage close` needs rows, so the pointer moves to Stage 1 by a Replan history entry once the planning PR merges)
**Delegated via**: /dk-auto
**PR**: not opened
**Merge sha**: —

## Stage 1 — Measured spike and the core-line ask ⏳

**Entry gate**: Stage 0 merged
**Exit gate type**: code-only-safe
**Exit gate**: T001–T004 and T006 landed (research files and the JUnit fixtures only; `src/dkify` unchanged) + PR merged; research/budget-ask.md handed to the coordinator for the combined ask to Nick
**Task range**: T001-T004,T006
**Delegated via**: /dk-implement (T001, T003 and T004 are one wave; /dk-swarm if two lanes are free)
**PR**: not opened
**Merge sha**: —

- ⏳ T001 — Baseline: line counts, merged siblings, hook and self-test times, versions
- ⏳ T002 — Throwaway prototype of resolve, proof and check modes; lines per piece, hook p95 with 27 entries
- ⏳ T003 — JUnit probe: pytest 9.1.1 xunit2/xunit1, vitest 5.0.5 junit ± addFileAttribute; fixtures kept
- ⏳ T004 — Runner-temp lifetime from source (hosted docs, the just-in-time pool)
- ⏳ T006 — One-page core-line ask with the measured numbers and the two trims

## Stage 2 — Catalog core: references, parameters, overrides, collisions ⏳

**Entry gate**: Nick's ruling recorded on verification/T007.md's Signed-off-by line by Philipp, and T007's hold removed by a Replan history entry
**Exit gate type**: code-only-safe
**Exit gate**: T007–T012 landed + full gate green + PR merged; `src/dkify` at or under the ruled cap; a 3.10 config resolves as before apart from collision warnings
**Task range**: T007-T012
**Delegated via**: /dk-implement (T009 and T010 are one wave)
**PR**: not opened
**Merge sha**: —

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- ⏸ T007 — operator-sign-off: Nick's core-line ruling on research/budget-ask.md — natural reschedule: the day Nick rules; Philipp signs and removes the hold, then T007 runs first — preconditions doc: verification/T007.md

- ⏸ T007 — Apply the ruling: CORE_LINES, its comment line, the D-entry
- ⏳ T008 — Red tests: resolution, refusals, placeholders, collisions, cache, layers
- ⏳ T009 — resolve(), validate keys, load collisions, cached catalog, built-ins; major = 1 on the nine entries
- ⏳ T010 — Red tests: tag add/list/check, --param, constitution apply, hook silence, AGENTS table
- ⏳ T011 — CLI, constitution apply --param, AGENTS table titles, dk-constitution body
- ⏳ T012 — Self-test through references with params.toml; TYPED@1 redefined; C-08 note; tags doc

## Stage 3 — Catalog content: the 27 entries ⏳

**Entry gate**: Stage 2 merged; branch from the Stage 2 merge commit (this branch, rebased)
**Exit gate type**: code-only-safe
**Exit gate**: T013–T019 landed + full gate green (merge main in and rerun if Stage 4 merged first) + PR merged; self-test of 27 entries 0/1 within the re-measured bound; the 3.10 consumer fixture gives the same results
**Task range**: T013-T019
**Delegated via**: /dk-implement in worktree A (T013→T014→T015→T017→T018→T019 serial on tags.toml; T016 beside T013)
**PR**: not opened
**Merge sha**: —

- ⏳ T013 — Batch 1: NOLOG re-seed, NOENV, NOTODO, TOKENS, NODUP, VERLOG
- ⏳ T014 — Batch 2: ACTPIN, PRRUNNER, GITOP, IMGTAG, CLUSTERDNS, ARGOPROJ
- ⏳ T015 — Batch 3: ENVSEP, AUDIT, RBAC, A11Y, GATENEG (parameterised, proven_by)
- ⏳ T016 — Red tests: FROMDIGEST and VERSN parsers
- ⏳ T017 — Packaged parsers and their entries
- ⏳ T018 — The 27-entry catalog and its re-measured self-test bound
- ⏳ T019 — A 3.10.1 consumer config gives the same results

## Stage 4 — Same-job proof reuse ⏳

**Entry gate**: Stage 2 merged; a second branch from the Stage 2 merge commit in its own worktree (no file shared with Stage 3)
**Exit gate type**: code-only-safe
**Exit gate**: T020–T024 landed + full gate green (merge main in and rerun if Stage 3 merged first) + PR merged; every reason code has its sentinel test; the schema is published
**Task range**: T020-T024
**Delegated via**: /dk-implement in worktree B; T023 on the premium lane with a review
**PR**: not opened
**Merge sha**: —

- ⏳ T020 — Red tests: tree id, identity, checkset, record, proof run
- ⏳ T021 — proof.py producer, `dkify proof run`, schemas/dk.proof.v1.json
- ⏳ T022 — Red tests: the 27 verifier cases with a sentinel
- ⏳ T023 — The verifier's identity rules and the run_rule hook (premium)
- ⏳ T024 — Proof reuse end to end in a simulated job

## Stage 5 — Pull-request modes and the CI template ⏳

**Entry gate**: Stages 3 and 4 merged
**Exit gate type**: code-only-safe
**Exit gate**: T025–T030 landed + full gate green + PR merged; seven planted-failure mode cases green; the three templates pass ACTPIN@1
**Task range**: T025-T030
**Delegated via**: /dk-implement (T025 and T030 are one wave; T026 on the premium lane with a review)
**PR**: not opened
**Merge sha**: —

- ⏳ T025 — Red tests: the mode table, force-full, deleted/renamed, base
- ⏳ T026 — The mode decision, --changed/--base, pr_mode and docs_paths (premium)
- ⏳ T027 — Red acceptance tests: the seven planted-failure mode cases
- ⏳ T028 — Narrowed tags leg, empty-narrowed PASS, selftest-first, seconds
- ⏳ T029 — Shipped templates: one check step, sha pins, uv cache
- ⏳ T030 — uv cache in dkify's own CI

## Stage 6 — Documentation and the final proof ⏳

**Entry gate**: Stage 5 merged; ask Nick whether the 823 visibility window is near before merging
**Exit gate type**: code-only-safe
**Exit gate**: T031 and T032 landed + PR merged; T005 landed, or its deferral signed by Philipp; then Nick cuts 3.11.0 (`scripts/bump_version.py minor --pr`); adoption follows in dk-os T030 and dk-alchemy-v3 T021
**Task range**: T031-T032,T005
**Delegated via**: /dk-implement
**PR**: not opened
**Merge sha**: —

**Deferred from Stage 6** (with explicit reason + natural reschedule):
- ⏸ T005 — operator-sign-off: pushing a probe branch and running jobs on the self-hosted pool — natural reschedule: when Philipp allows the push — preconditions doc: verification/T005.md

- ⏳ T031 — UPGRADING, CHANGELOG Unreleased, README, GETTING_STARTED, development docs, capabilities row
- ⏳ T032 — Full gate, timing budgets, quickstart, core count, leak grep; the reserved D-entries
- ⏸ T005 — Observed runner-temp probe (six jobs, hosted and self-hosted)

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

## New decisions by stage

<!-- cite each by its id in .dk/memory/decisions.md: `D-YYYYMMDD-<slug>` (an old `D###` stays as it is) -->

- Reserved in plan.md (Decisions), appended by T032: D-20261023-catalog-one-packaged-file, D-20261023-catalog-placeholders, D-20261023-catalog-collisions-warn, D-20261023-proof-same-job, D-20261023-check-mode-dkify-decides, D-20261023-typed-redefined, D-20261023-templates-pinned
- Appended by T007: D-2026102x-core-budget-<n>

## Replan history

**Next action**: Philipp reviews the planning commit on the local branch 827-tag-catalog and opens the Stage 0 PR; after it merges, move the pointer to Stage 1 with a Replan history entry and run /dk-implement for T001, T003 and T004.
