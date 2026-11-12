---
id: "045"
title: A rebase cannot park a row as awaiting a merge that will never come
kind: "bugfix"
status: "in-progress"
owner: "Nick"
created: "2026-11-12"
updated: "2026-11-12"
version: "1.0.0"
appetite: "one PR"
features: []
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: an attempt whose commit is unreachable reads as superseded, not as awaiting a merge

## Outcome

A row whose latest attempt recorded a commit that sits on **no ref but `refs/dkify/attempts/*`** reads as *superseded*:
runnable, with a reason naming the commit. `dkify task begin` accepts it again. A commit that any live ref still holds
keeps reading `awaiting_merge`, so a genuine "landed, waiting for the queue" row is unchanged.

## Users and situation

When `main` moves under a feature and the branch is rebased, the person wants the redo to be visible work, not a row
that refuses to start and tells them it is waiting to merge something that no longer exists.

## Current state (verified)

- `state.fold` asks one git question — is the commit in `git rev-list HEAD` — and answers `awaiting_merge` when it is
  not (`packages/py/dkify/src/dkify/state.py`). Reachability is never asked.
- It happened on 2026-11-12: feature `044-pr-gate-on-the-pool` was rebased onto a `main` that had re-shaped
  `.github/workflows/ci.yml` under it. Attempt commit `68bc0525` then lived only under
  `refs/dkify/attempts/20261111T231221-884380/T001`, and `dkify task begin T001` answered "T001 is awaiting merge
  (commit 68bc0525 is not in HEAD yet)" for ever. Filed as `data-kinetic/dkify#969`; recorded as feedback
  `9e180d7ac955c8c2`.

## Workstreams

### W1. Ask whether the commit can still reach a merge (P1)

- **Problem:** an unreachable commit and a queued commit are indistinguishable to the fold, so a rebase parks the row.
- **Do:** `commits_reachable(project, commits)` resolves each sha (`git rev-parse --verify <sha>^{commit}`) and asks
  `git for-each-ref --contains=<sha>`; a commit with any containing ref outside `refs/dkify/attempts/` is live. `fold`
  gains a `reachable` oracle beside `in_head`; a stray commit that is not live becomes `superseded` — the row takes its
  pending state (`runnable`/`waiting`) with the reason `attempt N's commit <sha> is unreachable — its base moved
  (rebase or force-push); the row needs a fresh attempt`. `view()` wires both oracles from git; `fold` stays pure.
- **Don't:** no new state name (the vocabularies in `report`, `nudge` and `stage` must not move); no git call per row —
  only commits HEAD did not answer, once each.
- **Done when:** the two new tests in `tests/unit/test_state.py` pass — dangling → `state.RUNNABLE` with `unreachable`
  and the short sha in the reason; live-ref control → `state.AWAITING`; and `commits_reachable` on a real repository
  returns HEAD's tip, not a commit kept only on `refs/dkify/attempts/<run>/<task>`, and not an unknown sha.
- **Risk:** low — one extra oracle behind an existing pure fold, with the folding table unchanged.

## Constraints

- `fold`'s existing callers and tests keep working: `reachable` is optional and defaults to "everything is live".
- The oracle raises `StateError` only when git itself fails; an unknown sha is simply not live.

## Out of scope

- Teaching `dkify task supersede` or any new verb; the derived state is enough.
- Reaching back into git history to reconstruct what a superseded attempt contained — the attempt ref keeps that.

## Known answers

- Which refs count as live? Everything except `refs/dkify/attempts/`.
- Abbreviated shas? Resolved with `git rev-parse --verify` first, so the fold's 12-character display still works.

## Verification

The new unit tests, the existing folding table, and dkify's own suite green; `dkify check` green. Nick reviews.

## Behaviour (kind: bugfix)

- A ticked row is `landed` without git. A `merged` attempt is `landed`. A held glyph or a `blocked` attempt is `held`.
  A done attempt whose commit is an ancestor of HEAD is `landed`; whose commit a branch holds is `awaiting_merge`.
