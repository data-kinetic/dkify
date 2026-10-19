# Feature memory: 676-spec-numbers-every-ref

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- No principle tags are active in this repository. Its rules are its tests: the core line budget (`tests/acceptance/test_budgets.py`, CORE_LINES = 13500, never edited here) and the capability ledger.
- Core budget: 13,399 non-blank lines at `f6212585`. PR #712 (674) claims about 61 of the 101 free. This feature may add at most +20 (SC-006).
- Git calls go through `paths.git` (no hooks run). `taken_numbers()` must keep a fixed number of git calls, whatever the branch count (FR-007).
- Use this checkout's dkify (`uv run dkify`, 3.8.1), never the `dkify` on PATH.

## Important context

- The defect is reproduced on v3.8.1 in a scratch repo (research R1). Three cases each issue `002`: a fetched `origin/topic/x` holding 007-x, an unfetched `topic/y`, and a local branch holding 011-z. No warning appears.
- Design (D020, D021): one `git cat-file --batch-check` (is each tip present, and what is its `.dk/specs` tree?) plus one `git show` of the distinct trees, plus `git worktree list --porcelain` for the other worktrees. Unfetched live branches get one warning. No refusal and no fetch.
- Measured on dkify's own clone: 153 refs, 117 distinct tips, 24 distinct spec trees. Per-ref `ls-tree` would take 152 processes and 1,073 ms; the batch takes 3 processes and 50 ms.
- Red-first: test rows land first with `@pytest.mark.xfail(strict=True)`, so the task gate stays green while they prove red. Each code row removes the markers of the tests it turns green.
- Five clarifications were answered as assumptions (spec.md, Session 2026-10-18).

## Open questions

- [ ] Philipp: keep US3 (counting uncommitted specs in other worktrees), or cut it? It goes beyond #704's two Done-when bullets.
- [ ] Philipp/Nick: issue-numbered branch names (`fix/673-…`) inflate feature numbers through `FEATURE_REF` (research R8). This is unchanged here; whether to change it is a separate decision.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contract: `contracts/feature-new.md`
- Related: #523 (PR #636), #705 (feature rename), #706 (decision numbers)
