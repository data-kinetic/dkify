---
id: "005"
title: "A pull request is green or red in under six minutes"
kind: "feature"
status: "draft"
owner: "Nick King / Data Kinetic"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "two stages"
features: ["006-replay-under-six"]
repository: "https://github.com/data-kinetic/dk.git"
---
# Intent: the replay job answers in six minutes, and its gate list is the one the author ran
This is `005-replay-under-six` from `_attic/roadmap.md` (plan 002, first light F1), the row after the intent verbs.
## Outcome
A pull request is green or red in a median of six minutes or less, on exactly the gate list the author's `dkify task
verify` ran. Turbo and uv caches are keyed on what the gates read, unchanged work is skipped rather than re-run, the
`proof` jobs wait for the inputs they need, and a swarm wave costs one push with the PR staying draft until its stage
closes. Over ten consecutive PRs, first-pass green is at least nine in ten.
## Users and situation
When Nick (or an agent in his session) pushes a branch, he wants the verdict in minutes and for the same checks he saw
locally, so he can fix red and move on instead of waiting, re-pushing to cancel a stale run, or discovering that CI ran
a different list from the one that passed on his machine.
## Current state (verified)
- CI is the bottleneck by measurement: 58 runs, 11 green, 19 failed and 27 cancelled by the next push, median
  10.2 minutes (`.dk/intents/002-platform-baseline.md`, `common/plan/hub-target-plan.md`; measured 2 Nov on the
  002 branch — re-measure on this branch before planning).
- `[gates]` in `.dk/config.toml` is already the single list `task verify` runs locally and the CI `replay` job runs
  (`.dk/config.toml`), so the two agree by construction; what the cache does not yet key on is that list's hash.
- `swarm` has no push step and no PR: `packages/py/dkify/src/dkify/swarm.py` prepares worktrees and merges waves
  locally, so "one push per wave, draft until `stage close`" is work to add, not a behaviour to throttle.
## Workstreams
### W1. Caches keyed on what the gates read, and no re-running of unchanged work (P1)
- **Problem:** Turbo and uv caches miss for reasons the gates cannot see, so a push re-runs work whose inputs are
  byte-identical, and `changed_only` is not used for the gates that could use it.
- **Do:** key both caches on `checkset.mjs`'s hash — the gate list, the toolchain locks and the dkify tree — run
  `turbo run --affected` for the package jobs, honour `changed_only` for the gates that declare it, and gate the
  `proof` jobs on their inputs so a docs-only branch never starts them.
- **Don't:** cache anything that can change without its key changing (secrets, network state, a floating image tag);
  do not make a gate skip silently — a skipped gate says so in the run's summary.
- **Done when:** `cargo`/`turbo` reports a cache hit for a byte-identical push, and a test asserts the cache key
  changes when `checkset.mjs`, a lockfile or the dkify tree changes.
- **Risk:** a wrong key makes CI quietly stale — the failure mode that erodes trust in the green; the test above is
  the guard, and a cache hit is visible in the run.
### W2. One push per swarm wave, a draft PR, and the ten-PR measurement (P2)
- **Problem:** a wave pushes once per worker, so the queue fills with runs the next push cancels, and the PR is
  reviewable before its stage is closed.
- **Do:** make `swarm` push once per wave and keep the PR draft until `stage close`; record each replay's gate list
  and compare it with the recorded local attempt's list.
- **Don't:** change what a gate does to make the number better — the median is measured, not tuned, and a skipped
  gate still appears in the list.
- **Done when:** ten consecutive PRs show a replay median of six minutes or less, first-pass green at least nine in
  ten, and every replay's gate list equal to its local attempt's recorded list (`dkify report review`).
- **Risk:** the sample is ten PRs, so one outlier moves the median; the gate-list equality is the claim that matters
  and it is checked every run.
## Out of scope
Making the gates themselves faster (that is their owners' work); per-package test selection beyond `changed_only`;
the publish and promotion path (006, 007); anything in `_attic/roadmap.md`'s later phases.
## Known answers
- The row reserves the appetite at `two stages` and the dependency on `004` (`_attic/roadmap.md`).
- The gate list stays `[gates]` in `.dk/config.toml` — one list for local and CI, as intent 002 left it.
## Decisions only a person makes
None. The measurement is a number the pipeline produces, not a judgement.
## Open questions
1. Is the six-minute median measured on all PRs, or only on PRs that touch code? Default: all PRs, with the gate list
   recorded either way; a docs-only PR hitting the proof jobs would be the defect the cache work removes.
2. Does the ten-PR window start at the first PR after this lands, or include the last ten before it? Default: the ten
   PRs after it lands — a before-and-after comparison on a changed cache is not the same measurement.
3. Does `swarm` keep one PR per wave or one per feature? Default: one per feature, staying draft — the roadmap's row
   says the PR stays draft until `stage close`, which only means one PR across waves.
## Verification
`dkify report review` shows, for ten consecutive PRs, a replay median of six minutes or less, first-pass green at
nine in ten or better, and each replay's gate list equal to the local attempt's recorded list. A byte-identical
re-push reports cache hits in the run summary, and a lockfile or `checkset.mjs` change invalidates them.
