# Plan: an unreachable attempt commit is superseded, not awaiting merge

**Feature**: `850-unreachable-attempt-state`   **Spec**: `spec.md`   **Date**: 2026-11-12

## Summary

Two additions and one branch inside `state.py`, plus three tests. The fold gains a second oracle next to `in_head`;
`view()` supplies it from git; a stray commit that no live ref holds becomes a *superseded* note on a pending row
instead of an `awaiting_merge` verdict.

## Technical context

| | |
|---|---|
| Language / version | Python 3.12, stdlib only (`subprocess`, already imported) |
| Files | `src/dkify/state.py`, `tests/unit/test_state.py` |
| Testing | `pytest tests/unit/test_state.py`, then dkify's own suite and `dkify check` |
| Git cost | one `rev-parse` + one `for-each-ref` per commit still in question, and only for commits HEAD did not answer |
| Compatibility | `fold(..., reachable=None)` defaults to "everything live", so existing callers and the folding table do not move |

## Design

```python
ATTEMPT_REF = "refs/dkify/attempts/"  # where a rolled-back attempt's commit lives; it never merges

def commits_unreachable(project, commits) -> set[str]:
    dead = set()
    for commit in {...}:
        full = git rev-parse --verify f"{commit}^{{commit}}"      # unknown sha → skip, never raise
        refs = git for-each-ref f"--contains={full}" --format=%(refname)
        if not any(not r.startswith(ATTEMPT_REF) for r in refs): dead.add(commit)
    return dead
```

In `fold`, after the `in_head` verdict:

```python
superseded = {}
stray = {tid: c for tid, c in candidates.items() if c not in merged and tid not in base}
dead = (unreachable or (lambda cs: set()))(sorted(set(stray.values())))
for tid, commit in stray.items():
    if commit not in dead:  base[tid] = (AWAITING, [f"commit {commit[:12]} is not in HEAD yet; row not ticked"])
    else:               superseded[tid] = ("… is unreachable — its base moved (rebase or force-push); "
                                           "the row needs a fresh attempt")
```

and in the final assembly, `if tid in superseded: state, reasons = status[tid], [superseded[tid]]` — so the row keeps
the vocabulary (`runnable`/`waiting`) that `report`, `nudge`, `stage` and the graph already understand, with one
reason explaining why it is startable again.

## Decisions

- **D1 — no new state name.** `state.STATES` stays five values; adding a sixth would ripple through `report.SUCCESS`,
  `nudge`, `stage` and the dashboards for a case that is really "pending, with a reason".
- **D2 — the oracle stays optional and pure in `fold`.** Tests keep the no-git table; only `view()` touches git.
- **D3 — an unknown sha proves nothing.** A repository whose history was rewritten differently may
  not hold the object at all; that is the same verdict as unreachable.

## Test plan

`tests/unit/test_state.py`: the two fold cases (dangling → `RUNNABLE` + reason; live → `AWAITING`), and
`commits_reachable` against a real temporary repository with a commit kept only on `refs/dkify/attempts/run-1/T001`
and a bogus sha.

## Risks

- **Low.** The git call happens only for candidates HEAD did not answer, and a failure to run git raises `StateError`
  exactly as `commits_in_head` already does.
- **Behavioural risk:** a repository where an attempt branch legitimately sits outside `refs/dkify/attempts/` (a
  hand-made branch holding the attempt) now reads `awaiting_merge` — which is the correct reading, since a branch can
  still merge.
