---
name: dk-routine-hygiene
description: Routine (daily) — add the missing kind appendix to intents by one PR, and file duplicate feature numbers, other intent shape errors and dkify health warnings once per cause. Renames nothing.
argument-hint: "[--dry-run] [--repo owner/name]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`.

- **Cadence**: daily. A person may run it by hand at any time.
- **Tier**: `pr`. It may push one `routine/hygiene-*` branch, open one PR, and file issues. It never writes the
  default branch, never merges, and never renames or renumbers a feature: renumbering moves history and branches,
  so a duplicate number is a finding for a person.
- **The repair**: an intent whose kind owns an appendix but lacks it gets the packaged template's empty appendix, made
  in a throwaway worktree of the default branch. While a `routine/hygiene-*` PR is open, no second one is opened.
- **Fail closed**: if the open PRs cannot be read, no repair PR is opened; if its issues cannot be read, nothing is
  filed and the findings stay on the record.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/hygiene/`; never committed.

## Steps

1. `dkify --json routine hygiene --dry-run` and read the planned `branch.push`, `pr.open` and issue actions.
2. `dkify --json routine hygiene`.
3. If a repair PR opened, let the merge queue take it (`/dk-routine-prs` arms it when it is green). Do not hand-edit
   the appendix it added.
4. Report from `dkify --json routine show hygiene`: the repair PR, each finding's cause (`duplicate-feature-<n>`,
   `intent-shape`, `health-<section>`), and the record's path.

## Output

```
dk-routine-hygiene: <run_id> on <repo> — repaired <n> intent(s) in <PR or none>, filed <n>, unchanged <n>
  record: .dk/runs/routines/hygiene/<run_id>.json
```

## User input

$ARGUMENTS
