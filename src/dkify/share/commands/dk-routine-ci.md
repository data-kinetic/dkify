---
name: dk-routine-ci
description: Routine (daily) — file each flaky job on the default branch and each required check with no run on its head as exactly one issue per cause. Reads CI; never re-runs or edits it.
argument-hint: "[--dry-run] [--repo owner/name]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`.

- **Cadence**: daily. A person may run it by hand at any time.
- **Tier**: `file`. It reads workflow runs, jobs, the ruleset and the head's checks, and files issues. It never
  re-runs a job, edits a workflow or changes a ruleset.
- **Flaky**: a job that failed in one attempt while the same workflow then passed on the same commit (a re-run, or a
  later run on that `head_sha`), over the newest 100 runs. One issue per workflow and job: `flaky-<workflow>-<job>`.
- **Missing**: a context the default branch's ruleset requires that has no check run or status on its head:
  `required-missing-<context>`. A new head is not new evidence.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/ci/`; never committed.

## Steps

1. `dkify --json routine ci --dry-run` and read the findings and planned issue actions.
2. `dkify --json routine ci`.
3. Report from `dkify --json routine show ci`: each cause, whether its issue was created, commented, reopened or left
   unchanged, any `unknown` source, and the record's path.

## Output

```
dk-routine-ci: <run_id> on <repo> — flaky <n>, missing <n>; created <n>, commented <n>, reopened <n>, unchanged <n>
  record: .dk/runs/routines/ci/<run_id>.json
```

## User input

$ARGUMENTS
