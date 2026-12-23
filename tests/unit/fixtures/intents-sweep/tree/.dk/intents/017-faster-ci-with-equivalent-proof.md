---
id: "017"
title: "PR replay answers in six minutes with equivalent proof"
kind: "improve"
status: "draft"
owner: "Operator / Example"
created: "2026-11-03"
updated: "2026-11-03"
version: "1.0.0"
appetite: "three stages"
features: []
depends_on: ["005-replay-under-six", "006-publish-verdict"]
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent — Faster CI with equivalent proof

## Outcome

Authors get useful PR feedback in a median of six minutes or less. Local dkify and Actions use the same fast verification contract and record what ran against the candidate tree. A queued candidate runs each applicable runtime proof once, and the publisher can still establish that the proof applies to the landed commit before granting registry write authority.

- **Objective** — Shorten the wait for a trustworthy PR result while reducing repeated work through the queue and landed replay.
- **Metric** — PR replay wall time and first-pass green rate. Track queue wait, proof wall time, runner-minutes, cache hits by task and the landed replay separately.
- **Baseline** — Four green replays across PRs #9 and #10 ranged from 10m10s to 14m21s with an 11m48s median. This is a diagnostic sample of successful runs, with repeated pushes from two PRs. Establish the comparable first-pass baseline during planning.
- **Target** — Median replay ≤6 minutes and first-pass green ≥90% over 20 consecutive eligible PRs. Report the ten-PR checkpoint required by intent 005. Keep the target plan's ≤20-minute queue-proof target separate.
- **Guard** — Equal required outcomes against full replay on the same subject. Account for the test inventory and each legitimate exclusion. Missing, failed, cancelled or unexpectedly skipped required work blocks the applicable outcome. The pinned reader, queue provenance, cold-install control and refusal cases remain independently verifiable.

## Users and situation

An author waiting on a PR needs enough information to fix a red gate or proceed to review. The operator needs to distinguish a code regression, a missing prerequisite, an overloaded runner and stale evidence. The publisher needs proof tied to the landed commit, including for a small change whose runtime work can legitimately be excluded.

## Current state (verified)

- PR #9 landed the replay infrastructure. PR #10 landed the publisher on `main` at `cdb2507`. Its queue proof failed, the landed replay passed and the publisher refused before registry writes. The review saw reader access failure, a shallow-history pin failure and Docker disk exhaustion. T028 and T029 are ticked at `5c7e86a`. Treat the next native proof and T009 as separate observations and recheck them before planning (Git history and Actions runs linked below).
- Latest green PR replay spent 13m21s in Turbo, including 13m09s in dkify tests and 8m25s in overlapping API tests. Dependency installs took seconds, remote task caching was disabled and Turbo logged 0 of 21 task-cache hits (run 41589674221, replay job timings and logs).
- Local verification reads five configured gates. CI runs a separate build/typecheck/test wrapper plus inventory and adoption checks, then exports the configured gate list. The list does not establish equality of the commands or outcomes (`.dk/config.toml`, `.github/workflows/ci.yml`, `package.json`).
- A Turbo dry run in an isolated checkout found that changing the root verdict schema invalidated none of the sampled test hashes. Changing the producer invalidated the scripts test but missed the dkify test that invokes it. A shared auth source edit correctly reached the API test. The real `@dk/e2e#test` task was cacheable because the uncached `test:e2e` configuration names a different task (`turbo.json`, `pnpm exec turbo run test --filter='!@dk/e2e' --dry=json`).
- The first queue run took 24m25s. The clean-clone and Docker paths both built the pinned runtime and started Compose e2e. The proof selector also omits some root locks, workflow files and deployment inputs (`.github/workflows/ci.yml`, `tools/scripts/clean-proof.sh`, run 41592637206).

| Measured subject | Wall time | Reference |
| --- | --- | --- |
| PR #9 replay | 10m10s, 10m50s | [Earlier run](https://github.com/data-kinetic/dk/actions/runs/41555213300) · [Later run](https://github.com/data-kinetic/dk/actions/runs/41560905864) |
| PR #10 replay | 12m45s, 14m21s | [Earlier run](https://github.com/data-kinetic/dk/actions/runs/41588046859) · [Later run](https://github.com/data-kinetic/dk/actions/runs/41589674221) |
| PR #10 queue, landed replay and publication | 24m25s red, 11m05s green, 18s refusal | [Queue](https://github.com/data-kinetic/dk/actions/runs/41592637206) · [Landed replay](https://github.com/data-kinetic/dk/actions/runs/41594177984) · [Publisher](https://github.com/data-kinetic/dk/actions/runs/41595416634) |

## Workstreams

### W1. Measure and shorten the cold replay (P1)

- **Problem:** The dkify suite sets the critical path and shares runner resources with API tests that start Postgres. Local and CI verification are also described separately.
- **Do:** Profile package and test-file duration before changing the schedule. Trial independent capacity for dkify and the API, then balance shards using measured file times. Keep DB state isolated between shards. Use the same dkify-owned fast gate definitions locally and in CI, with one required result per subject. Record command, result, selection, tree, checkset, runner/toolchain and timing. Classify mandatory inventory and adoption checks explicitly in that contract.
- **Don't:** Drop standalone acceptance, test files or failure paths to reach a time target. Keep shard jobs behind one required result and carry the required-check identity across PR and queue events.
- **Done when:** A before-and-after cold run on the same tree and comparable runner image shows the critical path and its change, with the full test inventory covered once and the same required verdict. A planted failure and a missing shard each turn the aggregate red. Local and CI manifests can be compared by subject.
- **Risk:** Medium. More concurrency can increase DB contention or compute cost. Record runner-minutes and wall time together, and retain the faster measured arrangement.

### W2. Reuse deterministic results and prove selection (P1)

- **Problem:** An unchanged suite is executed again on a fresh runner. Some cross-workspace inputs are absent from the current task hashes.
- **Do:** Give each reusable task a complete input boundary, including consumed root schemas, shared test configuration, producer scripts, runtime versions and dependency outputs. Keep package cache keys separate from the aggregate checkset, which describes the gate contract. Use trusted cache writers and keep runtime-dependent tests out of reusable result caches. Measure warm replay after proving key correctness. Compare affected selection with full verification in shadow, using an explicit event base and conservative fallback.
- **Don't:** Share untrusted cache outputs across protected refs. Keep live Docker and Postgres proof fresh wherever equivalence depends on runtime state. Require evidence before affected selection becomes authoritative.
- **Done when:** Same-input deterministic tasks hit across two approved CI runs. A cache-key test shows that planted changes invalidate the expected tasks. Compose e2e runs fresh. Affected and full outcomes agree on the proposed input classes and unknown scope runs the full required set.
- **Risk:** High. An incomplete key or selector can reuse a false green. Revert to full execution on unexplained divergence and retain the cold control.

### W3. Run overlapping queue proof once (P2)

- **Problem:** Two jobs build the same pinned runtime and launch Compose. The separate execution increases disk pressure and spends runner time on the same proof.
- **Do:** After intent 006's qualifying observation, assign the runtime build and Compose suite one owner per queue candidate. Carry the exact image identity into every consumer and keep separate outcomes for clean install, Docker-marked tests, Compose, compatibility, reader and replay. Make the proof scope account for root workflow, lock, gate, template, platform and deployment inputs. Preserve full history for the strict standalone template pin check and check disk before expensive work.
- **Don't:** Change the recorded merge policy. Replay gates landing and applicable queue proof gates publication. Keep a full uncached nightly control and retain the trusted publisher's subject and privilege checks.
- **Done when:** A qualifying queue run builds the required runtime once, runs Compose once and publishes a receipt with the same required coverage. A refusal test proves that a failed or missing proof prevents publication. The receipt, verdict, digest and pinned reader acceptance can be joined by native run ID and landed subject.
- **Risk:** High. Consolidation can hide a prerequisite, change the cold-clone claim or add serial wait. Compare critical path and runner-minutes, and demonstrate rollback to the previous proof schedule.

## Constraints

- Plan up to three implementation stages, one for each workstream. Put characterization tests and the baseline capture before any change row. Intent 005 supplies the landed replay code. Its open measurement is an output of this follow-up. Changes to queue proof wait for the first accepted verdict under intent 006. Route unresolved shallow-history, reader-access or disk defects to that repair.
- Keep dkify usable offline. Use the workspace CLI for planning and verification. Use the existing gate, checkset and evidence machinery. Keep workflow, toolchain and runtime pins reviewable and use the same comparable runner profile when claiming a measured improvement.
- Record required proof outcomes and explicit exclusions. Treat full replay as authoritative until affected equivalence is demonstrated. Give a candidate with unknown scope the full required checks.
- Report cheap prerequisite failures early. Keep the actual tests and acceptance threshold intact. Record permission or environment errors separately from application test failures.

## Out of scope

- Changing the verdict schema, merge policy, staging policy or production approval.
- Replacing Turborepo, uv or GitHub Actions, or adding a service solely for timing reports.
- Changing the factory, choosing a sandbox backend, or retiring the existing runtime.

## Known answers

- This is a follow-up to intent 005 and feature `006-replay-under-six`. Their task and PR history remains the record of what landed. Intent 006 and feature `007-publish-verdict` own the first accepted verdict. [Intent 005](005-replay-under-six.md) · [Intent 006](006-publish-verdict.md) · [T009 observation](../specs/007-publish-verdict/verification/T009.md)
- The target is six minutes over 20 consecutive comparable PRs. Keep the existing ten-PR checkpoint as an interim measurement. [Target plan](../../common/plan/hub-target-plan.md#first-light-the-shortest-path-to-a-working-line) · [Replay observation](../specs/006-replay-under-six/verification/T011.md)
- Queue proof currently gates publication. Record its actual result even when replay already allowed the commit to land. [Owner decision](../memory/decisions.md#d-20261103-queue-gates-on-replay-verdict-gates-on-proof)
- Intent IDs 007 through 016 are reserved. This follow-up uses the next unreserved ID, 017. [Roadmap](../../_attic/roadmap.md)

## Decisions only a person makes

| Decision | Who | When it comes up |
| --- | --- | --- |
| Approve additional runner spend or a shared cache service | Operator | After the cold profile shows the time and runner-minutes trade-off |
| Make affected selection authoritative | Operator | After the paired full-run evidence and refusal controls are available |
| Approve workflow and proof-path changes for merge | Operator | After a real PR and queue exercise the same required check identity |

## Verification

Collect job and step timings on the actual Actions run. Use the dry-run command in a disposable checkout to compare task keys before and after one planted change. The existing dkify report can compare configured gate lists. Capture actual execution outcomes separately until those records support a direct comparison.

```sh
gh run view 41589674221 --repo data-kinetic/dk --json jobs
gh run view 41592637206 --repo data-kinetic/dk --json jobs
pnpm exec turbo run test --filter='!@dk/e2e' --dry=json
./.venv/bin/dkify report review --ci --since 7d
```

| Example | Evidence expected |
| --- | --- |
| Same tree and runner profile with cold caches | Before/after run IDs, wall time, runner-minutes, per-file or shard timing, equal test inventory and required outcomes |
| Same deterministic inputs on a fresh runner | Task cache hit with the same output identity. Compose and required live probes run fresh |
| Edit the root verdict schema or the producer script | Every task that consumes the changed bytes misses. The schema and producer checks agree with a full run |
| Edit a shared auth package | The API's affected tests are selected through the dependency graph |
| Change a root lock, workflow, platform pin or deployment input | The applicable proof is selected or a reviewed exclusion names why |
| Fail a shard, cancel selected proof or break the reader | The corresponding aggregate or publication refuses with the failed subject named |
| Repeat a qualifying merge after the proof change | One runtime build and one Compose execution. The receipt joins to the landed SHA and the verified digest through the accepted publisher and reader |

Use the first replay attempt for each of 20 consecutive eligible PRs in the post-change window. Freeze the eligibility rule before collection. Report cancellations and missing checks as non-green for first-pass rate, record retries separately, and publish the sample and denominator with the median. Report cold and warm cases separately. Preserve the run IDs so the next review can reproduce the measurement.

References for planning. [Delivery reconciliation](../../common/errata/hub-delivery-reconciliation-2026-11-02.md) · [Gate definitions](../config.toml) · [CI workflow](../../.github/workflows/ci.yml) · [Clean proof](../../tools/scripts/clean-proof.sh) · [Turbo config](../../turbo.json) · [Turbo caching](https://turborepo.dev/docs/crafting-your-repository/caching) · [GitHub merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)

## Open questions

1. Which runner layout should enter the timing trial? Default: separate dkify and API jobs on the existing runner class, then shard the slower job using measured file times.
2. Which cache transport should enter the first warm-run trial? Default: use existing Actions infrastructure with content-addressed keys and trusted writes. Consider a managed shared cache after measuring what is left.
3. Which PRs count toward the outcome window? Default: count consecutive PRs eligible for the normal required replay. Report docs-only runs as a separate cohort and include cold code runs in the measured code cohort.
