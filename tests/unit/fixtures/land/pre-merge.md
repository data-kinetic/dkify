# Pre-merge checklist: Every item in the 2026-11-04 open-work list is closed here or owned elsewhere

**Feature**: `019-open-work-closeout`   **Generated**: 2026-11-04   **Branch**: `019-open-work-closeout`

Every item is specific and verifiable: it names the requirement, file, test or command that proves it. Tick an item only with the evidence beside it. Test names are from `tools/scripts/publish-subject.test.mjs` (publisher), `packages/py/dkify/tests/acceptance/test_closed_stdout.py` (closed-stdout) and `apps/os-api/test/config/environment-names.test.ts` (vocabulary) unless said otherwise.

## Requirements

- [x] FR-001 the landing's own queue runs decide, by head equality then the commit→PR link, never parents — proven by `ownQueueRuns()` (publish-subject.mjs) and the cases "reports the own run as pending when an earlier landing already has a green queue run", "selects a rewritten queue head through the pull-request link, and reports it red"
- [x] FR-002 own runs none successful, one completed → `queue_proof_failed` naming run, conclusion, jobs or "(no receipt)" — "reports the own red run and its failed jobs beside an earlier green queue run", "reports the own red run with no receipt beside an earlier green queue run"
- [x] FR-003 own runs all in flight → `queue_proof_pending` naming them — "reports the own run as pending when an earlier landing already has a green queue run"
- [x] FR-004 a green own run is verified exactly as before — "selects a rewritten queue head through the pull-request link, then checks it with linkage()", "still refuses an own green run whose receipt proves another tree", and the 53 pre-existing cases unchanged
- [x] FR-005 nothing belongs → today's tree fallback, `no_queue_proof` / `bypassed_push` — "falls back to every queue run when nothing links the landing to one", "falls back to every queue run when the pull-request association cannot be read", "refuses a landed commit whose push bypassed the queue"
- [x] FR-006 refusal set, workflow retry, verdict profile and merge policy unchanged; every existing test green — `git show 67e346f` adds no `new Refusal(` with a new reason; `.github/workflows/` has 0 commits on this branch; `test_publish_workflow.py` ran green in the `test` gate (T005 run `20261104T010619-819a42`)
- [x] FR-007 the two real red runs reproduced and refused `queue_proof_failed` naming the run — "reproduces queue run 41730443817: the landing of 54f2f894 is red on docker, not unproven", "reproduces queue run 41712198730: …only its own run is named"; red first in `verification/T001.md`
- [x] FR-008 the closed-stdout test ignores kind `hook_slow` and only that kind — `TELEMETRY = {"hook_slow"}` and `incidents()` in test_closed_stdout.py; `test_a_real_incident_still_counts`
- [x] FR-009 the pair at one version — `test_dkifys_own_timing_telemetry_is_not_an_incident` (planted through `feedback.record()`, empty) and `test_a_real_incident_still_counts` (planted `BrokenPipeError`, listed)
- [x] FR-010 hook budget and recording unchanged — `git diff 9029291..HEAD -- packages/py/dkify/src/dkify/hooks.py` is empty (0 lines)
- [x] FR-011 a gated check asserts every declared overlay's `DK_ENV` is the mapped, accepted name — "holds the committed overlays to the mapping (the control)", "maps every platform environment to a name the runtime accepts"; the file is under `test/**` in the os-api vitest unit project, which the `test` gate runs
- [x] FR-012 the mapping in exactly one place, comments pointing at it — `PLATFORM_ENVIRONMENTS` in `apps/os-api/src/config/env.ts`; comments in `.dk/app.toml`, `k8s/overlays/local/os-api.yaml`, `k8s/overlays/stage/os-api.yaml` (commit `4ab7ed7`)
- [x] FR-013 a failing check names overlay, declared name, found and expected — "names the overlay, the declared name, the value found and the value expected for a planted `stage`", "refuses a planted `prod` for a declared `prd` the same way", the missing-`DK_ENV` and missing-file cases
- [x] FR-014 edge names the serving backend after a recorded probe; README explains the NIC and the two L2 domains — `infra/edge/hub-stage.yaml` Endpoints `192.0.2.15`; `verification/T006.md`; `infra/README.md` § Networks
- [x] FR-015 runbook with §5 commands, `tls-san`, DNS scheme and deletions, backup gap; every change step names its person — `common/runbooks/hub-stage-operations.md` §1–§8 (each changing section is headed with "Operator")
- [x] FR-016 one errata row per item 1–20, none twice — `common/errata/open-work-dispositions-2026-11-04.md`: numbered rows 20 distinct item rows in §3, 0 repeated (§4's five decision rows are numbered 1–5 as decisions, not items)  (plus the §1 row and the five decision rows in §4)
- [x] FR-017 three parked rows with purpose, trigger, earliest, status — `common/parked-items.md` last three rows (commit `b226f73`)
- [x] FR-018 no secret or token fragment; the PAT by scopes only — `git grep -n 'ghp_[A-Za-z0-9]'` finds only dkify's redaction fixture `packages/py/dkify/tests/fixtures/data-moves/corpus.json`; errata row 4 lists scopes only; `dkify check` tags leg SECRT/NOLOG pass
- [x] FR-019 gates and `dkify check` pass on the finished change — T014 verify `20261104T013942-ec2c17`: lint, typecheck, test, pytest, check all exit 0; `dkify --json check` ok (config, sync, tags 20/0/0, graph, harness PASS; model SKIP)
- [x] FR-020 no cluster, host, DNS or credential change by the feature — as planned, T001–T012 changed none; **amended by the owner on 2026-11-04**: the edge apply, k3s `tls-san` and DNS deletion were run on Operator's instruction and are recorded in `verification/T013.md`; credential rotation and Argo remain person steps (`common/pre-production-checklist.md` rows 1–2)
- [x] SC-001 a landing with an own run is never `no_queue_proof`; the two real runs refuse `queue_proof_failed` naming the run — the two "reproduces queue run …" cases; `verification/T001.md` shows them red before `67e346f`
- [x] SC-002 an in-flight own run is pending beside earlier successes, so the retry loop retries it — "reports the own run as pending…" plus the unchanged retry test `test_the_pending_refusal_is_retried_and_nothing_else_is` (dkify suite, `test` gate)
- [x] SC-003 the closed-stdout outcome no longer depends on hook timing — the FR-009 pair; the 24 existing cases unchanged
- [x] SC-004 a declared-name `DK_ENV` is caught by the gates with a message naming the fix — the planted `stage` case asserts the full message; it runs under the `test` gate
- [x] SC-005 twenty items, one row each; five decisions with owners; three parked rows with triggers — FR-016 count above; errata §4 rows 1–5; parked rows (FR-017)
- [x] SC-006 gates and `dkify check` green locally **and in the CI replay** — local: FR-019; CI replay: PR #23 run `41796754330` on `f99ecc5` completed **success** (`replay (lint, typecheck, test, dkify check)` success; proof jobs skipped, as designed per push). The earlier runs `41794748811` and `41795261025` were **cancelled** when later pushes superseded them and prove nothing; this commit changes only this checklist and `.dk/memory/lessons.md` after that run

## User stories

- [x] US1 acceptance scenarios pass — the ten feature-019 cases in `publish-subject.test.mjs`; fresh run 2026-11-04: 63 tests, 63 pass
- [x] US2 acceptance scenarios pass — `test_closed_stdout.py`: 26 passed (fresh run 2026-11-04), including the pair
- [x] US3 acceptance scenarios pass — `environment-names.test.ts`: 9 passed (fresh run 2026-11-04); `tsc --noEmit` clean on `env.ts`
- [x] US4 acceptance scenarios pass — the errata, runbook, parked rows, README, edge file exist and `dkify check` (MEMHY, SECRT) passes; the probe record is `verification/T006.md`

## Tasks and gates

- [x] Every task in `tasks.md` is ticked or deferred with a reason — `dkify --json tasks`: landed 14 of 14, held 0, waiting 0
- [x] `dkify check` passes (gates, tags, graph) — ok; tags 20 pass, 0 fail; graph PASS (6 features)
- [x] No active blockers in `memory/blockers.md` — the file was never needed; no task was blocked
- [x] No open critical or high finding — `analysis.json`: A1 medium fixed in round 1; A2–A6 info/low

## Quality

- [x] Fail closed: the publisher change adds no publish path — `67e346f` adds a filter (`ownQueueRuns`) and reads the pool; every new branch ends in an existing refusal reason
- [x] NOGRN: new tests do real work and were red first — `verification/T001.md` (6 red, 4 controls green before the fix); the vocabulary test's planted cases assert full messages; the closed-stdout pair plants through the real store
- [x] Every negative test is paired with a passing control at the same version — publisher (PR-linked red / PR-linked green), closed-stdout (`hook_slow` / `exception`), vocabulary (committed tree / planted values)
- [x] SECRT, NOLOG: no token fragment written; the pasted PAT prefix was redacted in `_attic/open-work-2026-11-04.md` and `research.md` — FR-018 evidence
- [x] MEMHY: feature memory within budget and truthful — `context.md` 86 lines (budget 150); the stale "parents" sentence corrected in T010; `dkify check` tags leg passes
- [x] PINACT: no workflow file touched — 0 commits under `.github/workflows/` on this branch; the push needs no `workflow` scope
- [x] Small, reviewable changes: one commit per task — `git log 9029291..HEAD`: 14 task commits plus this checklist
- [x] Attribution: the one `packages/py/dkify/` commit (T003 `d9cb3aa`) carries the hub's convention by decision — D-20261104-attribution-at-f3
- [x] Spec wins over code: the intent's selection rule was corrected in spec, research and intent v1.0.1 — FR-001 note; `research.md` R1; `.dk/intents/019-open-work-closeout.md` W1

## Deployment

- [x] Migrations reversible — N/A: no migration, no schema change
- [x] Configuration documented — `PLATFORM_ENVIRONMENTS` is code with a doc comment; the overlays' `DK_ENV` comments point at it; no new environment variable
- [x] Flags — N/A: none
- [x] Cluster, host and DNS applies — done and recorded (`verification/T013.md`: edge `configured`, SAN served, DNS change `C0000000EXAMPLE00001` INSYNC); the Argo bootstrap and the credential rotation are deferred by the owner to `common/pre-production-checklist.md` rows 1–2 and do not block the merge
- [x] Reversal — revert the PR; the publisher's behaviour for green landings is identical before and after (plan § Rollout); the applies have their own rollback in the runbook

## Evidence

| Item | Evidence |
|---|---|
| Publisher suite | `node --test tools/scripts/publish-subject.test.mjs` → `ℹ tests 63 ℹ pass 63 ℹ fail 0` (2026-11-04) |
| Red first | `verification/T001.md`: 6 ✖ (all `no_queue_proof`), 4 ✔ controls, against `9029291` |
| Closed-stdout | `pytest -q tests/acceptance/test_closed_stdout.py` → 26 passed (2026-11-04) |
| Vocabulary | `vitest run test/config/environment-names.test.ts` → Tests 9 passed (9) |
| Gates | `.dk/runs/20261104T013942-ec2c17/gates/*.log`: lint, typecheck, test, pytest, check all `exit 0`; uncached full `test` gate in `.dk/runs/20261104T010619-819a42/gates/test.log` (T005) |
| `dkify check` | ok: config PASS, sync PASS, tags PASS (20 pass, 0 fail, 0 skip), graph PASS (6 features), harness PASS, model SKIP (no .dk/model/) |
| Tasks | `dkify --json tasks` counts: landed 14, awaiting_merge 0, held 0, waiting 0, runnable 0, total 14 |
| Token grep | `git grep -n 'ghp_[A-Za-z0-9]'` → only `packages/py/dkify/tests/fixtures/data-moves/corpus.json:10` (dkify's redaction fixture) |
| Workflow files | `git log --oneline 9029291..HEAD -- .github/workflows` → 0 commits |
| hooks.py | `git diff 9029291..HEAD --stat -- packages/py/dkify/src/dkify/hooks.py` → empty |
| Errata rows | numbered rows `\| N \|`: 20 distinct item rows in §3, 0 repeated  |
| Probe and applies | `verification/T006.md` (read-only probe), `verification/T013.md` (edge, SAN, DNS with change id) |
| Analysis | `analysis.json`: A1 medium → fixed; no critical or high |
| CI replay | `gh run view 41796754330`: completed, success, head `f99ecc5`, 2026-11-04T08:15:40Z; `41794748811` (4d57e55) and `41795261025` (07db7fb): cancelled, superseded |
