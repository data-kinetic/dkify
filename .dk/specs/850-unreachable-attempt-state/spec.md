# Spec: an unreachable attempt commit is superseded, not awaiting merge

**Feature**: `850-unreachable-attempt-state`   **Intent**: `.dk/intents/045-unreachable-attempt-state.md`   **Date**: 2026-11-12

## Why

`state.fold` decides *awaiting_merge* by asking one question: is the latest attempt's commit in `git rev-list HEAD`.
A commit that a rebase left on no ref but `refs/dkify/attempts/*` answers "not in HEAD" exactly like one sitting in the
merge queue, so the row parks itself for ever: not landed (dependents wait) and not runnable (`task begin` refuses).

## Requirements

- **FR-001** `commits_unreachable(project, commits)` returns the commits that are **provably** unreachable: each sha is
  resolved with `git rev-parse --verify <sha>^{commit}` and, only when it resolves, `git for-each-ref --contains` must
  show no ref outside `refs/dkify/attempts/*`. A sha this repository does not hold is **not** reported — not knowing is
  not proof, and such a row keeps today's reading.
- **FR-002** `fold(feature, taskfile, latest, in_head, unreachable=None)` keeps its purity and its existing default:
  without the oracle nothing is proven unreachable, so today's callers and the folding table are unaffected.
- **FR-003** A stray commit (not in HEAD, row not ticked) that is **provably unreachable** makes the row *superseded*: it takes its
  pending state (`runnable` when its dependencies landed, else `waiting`) and its reason reads
  `attempt N's commit <sha12> is unreachable — its base moved (rebase or force-push); the row needs a fresh attempt`.
- **FR-004** Every other stray commit keeps `awaiting_merge` with `commit <sha12> is not in HEAD yet; row not
  ticked`, unchanged from today.
- **FR-005** `view()` wires `commits_unreachable` from git; `StateError` is raised only when git itself fails.

## Success criteria

- **SC-001** New test: dangling commit → `state.RUNNABLE`, reason contains `unreachable` and the short sha; live-ref
  control at the same version → `state.AWAITING`.
- **SC-002** New test: `commits_unreachable` on a real repository excludes HEAD's tip, returns a commit kept only on
  `refs/dkify/attempts/<run>/<task>`, and returns nothing for a sha the repository does not hold.
- **SC-003** The existing folding table in `tests/unit/test_state.py` passes unchanged, and dkify's suite and
  `dkify check` stay green.

## Out of scope

- A `task supersede` verb, or any new state name in `state.STATES`.
- Reconstructing a superseded attempt's content: the attempt ref keeps it.
