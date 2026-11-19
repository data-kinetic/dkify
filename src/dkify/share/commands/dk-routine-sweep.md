---
name: dk-routine-sweep
description: Routine (weekly) — delete the remote branches the default branch provably contains and no open PR or worktree holds, spare merge-queue branches, and prune dead worktrees. Deletes nothing it cannot prove.
argument-hint: "[--dry-run] [--repo owner/name]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`.

- **Cadence**: weekly. A person may run it by hand at any time.
- **Tier**: `sweep`. It may delete remote branches and prune worktree entries, and file issues. It never deletes a
  local branch, a tag, the default branch or `gh-readonly-queue/*`.
- **The proof**: a branch goes only when `git merge-base --is-ancestor` says the default branch contains it and no
  open PR or worktree holds it. A squash-merged branch has no such proof and stays: name it in the report if you
  think it is dead, and let a person delete it.
- **Fail closed**: if the open PRs cannot be read, nothing is deleted and one `unknown` finding is recorded.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/sweep/`; never committed.

## Steps

1. Run from a full clone of the repository (not a shallow one): the ancestor proof needs the history.
2. `dkify --json routine sweep --dry-run` and read the planned `ref.delete` actions.
3. `dkify --json routine sweep`.
4. Report from `dkify --json routine show sweep`: branches deleted, the count kept by reason (default, merge-queue,
   open-pr, worktree, not-contained), worktrees pruned, any `failed` deletion, and the record's path.

## Output

```
dk-routine-sweep: <run_id> on <repo> — deleted <n>, kept <n> (open-pr <n>, worktree <n>, not-contained <n>)
  record: .dk/runs/routines/sweep/<run_id>.json
```

## User input

$ARGUMENTS
