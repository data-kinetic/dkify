# Feature memory: 825-shared-tree-ownership

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (verify before done: ownership never replaces the merged-head and CI gates), 4 (atomic, scoped writes into other people's trees), 5 (two consumer-visible behaviour changes: UPGRADING.md and the PR's "For Nick"). No principle tags are active in this repository.
- Core budget: `CORE_LINES` = 18,350, 26 free on 427a8b4e (18,324 used). This feature must end at or below 18,324 (estimate −39; Stage 1 alone −47). Measure per row; never edit the budget test.
- `dk.task-attempt.v1` fields are only added (`unowned`); `swarm.json` keeps `stash`/`stash_restored`.

## Important context

- Reproduced on 2026-10-21 (research.md R0): #754 and #752 commit foreign staged and unstaged edits; a red verify also reverts a foreign edit (worse than either issue says); #756's prepare hides another session's work and abort cannot restore it after that session keeps writing.
- Ownership = the row's declared paths + the feature's spec directory + the tick; a row with no declarations keeps today's rule and warns (spec Clarifications).
- Swarm: no stash at all; git refuses any merge over staged changes or over a foreign file the lane touches (research.md R2), so `merge_lane` keeps that lane. Full gates refuse a dirty tree (`[gates] lane` only).
- Swarm stage first (T002–T004) so the stash removal frees the lines the ownership stage (T005–T007) spends; the budget test runs in every task's gate. From T006 on, this branch's own verify commits only declared paths.
- 743 now changes only `config.py` and `gates.py`: no conflict with `taskrun.py`. A guided upgrade treats a swarm run that is not merged or aborted (including `unverified`) as active work; UPGRADING.md says so.

## Open questions

- [ ] Nick: accept that `task verify` no longer commits undeclared paths, and that `swarm prepare` no longer stashes (plan.md, For Nick). Recommended: accept both.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Tasks: `tasks.md`
- Blockers: `memory/blockers.md`
