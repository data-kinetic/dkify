---
name: dk-routine-prs
description: Routine (3× daily) — classify every open PR, arm green non-draft PRs for the merge queue the base's ruleset declares, update a cancelled-only PR's branch once per head, and name stale and dirty PRs in one issue each.
argument-hint: "[--dry-run] [--repo owner/name]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`.

- **Cadence**: three times a day. A person may run it by hand at any time.
- **Tier**: `pr`. It may arm auto-merge, request a branch update, and file issues. It never merges by hand, pushes
  `main`, closes a PR, approves a review or changes a ruleset; `dkify routine` refuses and records anything else.
- **Idempotent**: arming is skipped for an armed PR; a branch update is asked once per head; stale and dirty PRs
  are one issue each per repo, carrying `<!-- dk-routine:prs:<cause> -->`.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/prs/`; never committed.

## Steps

1. `gh auth status` must succeed for the repository. Without it the PR source is recorded `unavailable` and filed
   once as an `unknown` finding; nothing is armed.
2. In a repository this routine has not run in before: `dkify --json routine prs --dry-run` and read the plan.
3. `dkify --json routine prs`. Classes: `draft`, `dirty`, `unknown` (no checks or some still running), `green`,
   `blocked-cancelled` (only cancellations failed), `blocked-other`. Arming needs the base's ruleset to list a merge
   queue **and** a workflow in the checkout to listen to `merge_group`; a queue nobody's CI listens to is one finding
   and nothing on that base is armed.
4. Report from `dkify --json routine show prs`: the count per class, each PR armed or updated, the stale and dirty
   issues, any `refused` or `failed` action, and the record's path.

## Output

```
dk-routine-prs: <run_id> on <repo> — <n> open: green <n>, draft <n>, dirty <n>, blocked <n>, unknown <n>
  armed #N · updated #N@<sha> · stale issue #N (k PRs) · dirty issue #N (k PRs)
  record: .dk/runs/routines/prs/<run_id>.json
```

## User input

$ARGUMENTS
