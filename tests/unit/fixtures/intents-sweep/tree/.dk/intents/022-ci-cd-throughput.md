---
id: "022"
title: "The queue lands 500 deployments a day with the same fail-closed proof, and a daily eval loop keeps it honest"
kind: "feature"
status: "draft"
owner: "Operator"
created: "2026-11-04"
updated: "2026-11-04"
version: "1.0.0"
appetite: "three stages"
features: []
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: The queue lands 500 deployments a day with the same fail-closed proof, and a daily eval loop keeps it honest

## Outcome

The merge queue, the publisher and the updater land and deploy up to 500 changes a day without a person per deploy
and without any gate being skipped by guess: results are reused by content hash, the queue proves a batch once,
flakes are quarantined with a date instead of retried, and deployment follows the verdict. A daily evaluation loop
reads every CI and CD outcome, measures them against the principles, and proposes improvements as validated,
tiered recommendations: each one is observed in shadow, then canaried, then enforced, graduating only on consecutive
validated days and reverting on a refuted one, so improvements compound and a regression is attributed to the tier
change that caused it. Nothing in the loop applies itself; people authorise every tier change.

## Users and situation

The developers and agents landing work (one push, one replay, one queue proof per batch), the operator who owns the
rulesets and runners (Operator), and the factory (F3), whose stages will be most of the 500. Today a full queue lands 20 to
30 PRs an hour with a 15-minute proof per group of five, every red entry rebuilds its group, and four replays ran on
one PR because four docs commits were pushed after it opened.

## Current state (verified)

- `main`'s ruleset: required check `replay (lint, typecheck, test, dkify check)`, merge queue with
  `grouping_strategy: ALLGREEN`, `max_entries_to_build: 5`, `max_entries_to_merge: 5`, merge-commit method; repository
  auto-merge enabled 2026-11-04 (`gh api repos/data-kinetic/dk`).
- Replay cold time about 11 minutes; the proof jobs (clean clone, docker suites, pinned reader, compat, receipt) run
  only in `merge_group` and nightly; the receipt artifact per queue run already records every job's result
  (`tools/scripts/proof-receipt.*`). Intent 017 owns the cold replay, deterministic reuse and selection equivalence;
  this intent consumes its data and does not redo it.
- The publisher classifies from the landing's own queue run (feature 019) and the queue head is the landed sha; the
  updater and the `dk` tenant row are parked (`common/parked-items.md`), owned by `007-alchemy-promotes-staging`.
- PR #23 shows the duplicate-replay cost: runs `41794748811`, `41795261025`, `41796754330`, `41894486990` for one PR.
- Principles that bind: full verification is the CI verdict and affected selection is shadow-only until equivalence
  is proven (`.dk/memory/principles.md`, quality bar); fail closed; one controller; `NOGRN`.

## Workstreams

### W1. The queue proves a batch once (P1)

- **Problem:** five entries per group and a per-group proof cap throughput near 30 PRs an hour; a red entry rebuilds
  everyone behind it.
- **Do:** raise the group to 15–20 entries with a minimum group size and a short wait so the proof is amortised; keep
  `ALLGREEN` and the merge-commit method (the publisher's own-run selection depends on it). Measure the queue:
  wait time, group size, rebuilds per red entry, landings per hour, from the queue runs' metadata and receipts.
  Write the capacity model into `common/plan/` as one table that the eval loop (W3) refreshes.
- **Don't:** switch to `HEADGREEN`, squash or rebase; raise `check_response_timeout_minutes` to hide a slow proof.
- **Done when:** `dkify --json ci queue --since 7d` prints wait p50/p95, mean group size and rebuild count from real
  runs, and a batch of ten green PRs enqueued together lands in one proof run.
- **Risk:** low; a ruleset edit, reversible in one step.

### W2. Flakes are quarantined, never retried, and `dkify check` forbids the cheap skips (P1)

- **Problem:** one flake in a 20-entry group costs 20 rebuilds; retry-to-green hides the defect class the test exists
  for (the `hook_slow` case, feature 019 US2); and the cheapest "speed-ups" (a retry step, `continue-on-error` on a
  required job, a path filter that skips a gate, a merge on a check from another head) are the ones the principles
  forbid, with nothing to stop a workflow edit from adding one.
- **Do:** a flake is a test whose outcome differs across two runs of the same tree; the eval loop detects it from
  receipts and opens an issue labelled `flake` with the test name, the two run ids and a quarantine date; quarantine
  is a marker in the test (skip with the issue number and date), and `dkify check` fails when a quarantine passes its
  date. No workflow or gate may retry a failed job. A `dkify check` leg (or tag) fails a workflow that retries a
  job, marks a required job `continue-on-error`, skips a gate by path filter without a W4 ladder entry, or merges on
  a check that ran on another head.
- **Don't:** add retry steps, `continue-on-error`, or widen a timing budget to make a test pass.
- **Done when:** a test planted to flip on alternate runs is reported with both run ids; a planted expired quarantine
  fails `dkify check`; a planted retry, a planted path filter and a planted `continue-on-error` on a required job
  each fail `dkify check` naming the line, and the committed workflows pass.
- **Risk:** low.

### W3. The daily eval loop (P1)

- **Problem:** nobody reads CI and CD outcomes daily; improvements are argued from memory, and regressions go
  unattributed.
- **Do:** `dkify ci review` runs once a day (a scheduled workflow with read-only `gh`, and on demand) and reads the
  last 24 hours of replay runs, queue runs and their receipts, publish runs and verdicts, and updater pin commits. It
  computes: replay p50/p95 cold and warm, cache hit rate by package, queue wait, group size, rebuilds, flake rate,
  landings and deployments per day, time from landing to stage ready, publish refusals by reason. It writes
  `common/ci-reviews/YYYY-MM-DD.md` (metrics table, deltas against the previous day, the validation results of W4,
  and at most five recommendations) and opens or updates one issue per recommendation labelled `ci-eval` with the
  phase label from intent 021's set. Every recommendation names the principle it keeps and the one it could strain,
  its validation predicate, its horizon and its tier.
- **Don't:** apply a recommendation; write a recommendation without a predicate; use a model call for the metrics
  (the numbers are computed; a model may only draft the prose of the recommendation, through the `dk-mid` lane with
  a budget).
- **Done when:** `dkify ci review --since 24h` writes `common/ci-reviews/<date>.md` from real runs on seven consecutive
  days; a test `test_review_reports_a_planted_refusal` sees a fixture refusal under "publish refusals by reason"; a
  test `test_review_is_reproducible` gets the same metrics table from a second run on the same inputs.
- **Risk:** low; read-only on GitHub; writes files and issues.

### W4. Progressive, compounding validation (P1)

- **Problem:** a change that is "obviously faster" can erode the verdict; today nothing checks yesterday's change
  against today's data, and improvements do not stack on a measured baseline.
- **Do:** every recommendation is a change with three tiers: **shadow** (computed beside the real path, no effect on
  any verdict), **canary** (applied to a bounded slice: one package, one lane, or a fraction of queue groups the
  person names), **enforced**. A tier is held for a horizon of N consecutive days; each day the loop checks the
  predicate (a measured improvement with no divergence or regression against the baseline) and marks the day
  `validated` or `refuted`. N validated days in a row graduate the change one tier, on the person's label; one refuted
  day reverts it to the previous tier automatically and opens an issue with the evidence. Compounding: a graduated
  change's results become the next baseline, so every later measurement is relative to what has already been proven
  and a regression names the latest tier change. The first change through the ladder is 017's affected selection:
  shadow is its equivalence run; canary is selection on one package with the full run beside it; enforced needs
  hundreds of landings with zero divergence and keeps a daily full run as the backstop.
- **Don't:** let a change skip a tier; let the loop graduate anything without a person's label; let a refuted change
  stay in place "because the trend is good".
- **Done when:** `dkify --json ci ladder` lists every change with tier, validated-day count and last predicate result;
  a fixture where day 3 refutes a canary reverts it and opens the issue; a fixture of N validated days moves it to
  the next tier only after the label is present; the baseline file changes only on graduation.
- **Risk:** medium; it is the mechanism that decides what is allowed to be skipped.

### W5. Deployment follows the verdict at rate (P2)

- **Problem:** 500 deployments a day is impossible with a person per deploy or a hand pin.
- **Do:** with 007-alchemy's updater and the `dk` tenant row in place, each landing's verdict produces one stage pin
  commit that Argo applies; production promotion is a pin change gated by soak evidence and a named approver, never
  per deploy. The eval loop measures landing-to-stage time and refusals; the ladder (W4) governs any change to the
  promotion policy.
- **Don't:** build a second controller or a deploy script that bypasses the pin path (principle 7, GITOP).
- **Done when:** `dkify --json ci review --since 30d` lists fifty consecutive stage deployments with no hand step,
  each linking its verdict artifact and pin commit; a test `test_review_reports_landing_to_stage_p95` proves the
  metric from fixtures; Operator signs off the first production promotion by the pin path.
- **Risk:** medium; depends on 007-alchemy.

## Constraints

- Fail closed and full verification stay the CI verdict; selection or any skip reaches the verdict only through the
  W4 ladder. No gate is loosened to meet a number.
- One push per landing (intent 021); no push during a wait; waits read state, never exit codes
  (L-20261104-watch-exit-is-not-the-verdict).
- `NSHLL`, `SECRT`, `NOLOG`, `PINACT`, `NOGRN`, `MEMHY` bind every file; the loop's GitHub token is read-only for runs
  and write-only for issues and labels.
- Model calls, if any, go through LiteLLM lanes with a budget; metrics are never model output.
- Runners are bought last: after W1–W4 show the queue, not the runner, is the limit.

## Out of scope

A second CI system; multi-repository queues; GitHub Projects; rewriting 017's cache or selection work; production
promotion policy itself (owned with 007-alchemy); the factory's own stage scheduling (F3).

## Known answers

- The queue stays merge-commit, `ALLGREEN`.
- Docs-only skips of the test gate, auto-retry of red runs, and merging on a stale head are rejected (assessment
  2026-11-04 in the 019 session; principles 8 and the quality bar).
- The phase labels are intent 021's (`pre-launch`, `launch`, `post-launch`); recommendations use them plus `ci-eval`.
- Horizon N defaults: shadow 7 days, canary 14 days; enforced needs 500 landings or 30 days, whichever is later.

## Decisions only a person makes

- The queue group size and wait (W1) and any later change to them.
- What a canary slice is for each change, and the label that graduates a tier (W4).
- Whether the daily workflow may open issues unattended or only draft them (default: opens, labelled `ci-eval`).
- Runner spend (W1 after measurement).

## Verification

- `dkify check` and the gates green; `dkify sync --check` clean.
- Fixture-driven tests for the queue metrics, the flake detector, the report reproducibility, the ladder's
  graduation and reversion, and the W6 guardrails; each negative paired with a passing control at the same version.
- Seven real daily reports before W4 is allowed to graduate anything beyond shadow.
- A throughput rehearsal: ten green PRs enqueued together land in one proof run, recorded with run ids.

## Open questions

1. Where do daily reports live long term: `common/ci-reviews/` in the hub, or an artifact store with the hub holding
   only the baseline file? Default: the hub, pruned to the last 90 days plus monthly summaries.
2. Should the ladder's baseline be per package or per repository? Default: per repository, with per-package cache
   metrics inside it.
