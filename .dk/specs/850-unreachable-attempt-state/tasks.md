# Tasks: 850-unreachable-attempt-state

One PR, one row: the fold's second oracle and the three tests that hold it.

## Phase 1 — Superseded, not awaiting (US1)

- [ ] T001 [US1] [kind:code] [model:mid] `state.commits_unreachable` answers which commits are provably unreachable — they resolve with `git rev-parse --verify <sha>^{commit}` and no ref outside `refs/dkify/attempts/*` holds them; a sha the repository does not hold is not reported, and `StateError` only when git fails; `fold` gains an optional `unreachable` oracle and turns a stray commit that is not live into a superseded note on a pending row — `runnable`/`waiting` kept, reason `attempt N's commit <sha12> is unreachable — its base moved (rebase or force-push); the row needs a fresh attempt` — while a stray commit a live ref holds still reads `awaiting_merge`; `view()` wires it (FR-001…FR-005; SC-001…SC-003) — `packages/py/dkify/src/dkify/state.py`, `packages/py/dkify/tests/unit/test_state.py`

**The row stays unticked, deliberately.** `dkify task verify T001` ran its gate green (135.5 s, `pytest`) and then could
not commit: it runs `git commit <declared paths>` from the project root while the changed-file check compares against
git-root paths, so a declaration cannot satisfy both inside a subtree (feedback `b02c55262196be14`). The change is
committed by hand with that evidence in the message; the row's tick is a lie this tooling cannot tell.
