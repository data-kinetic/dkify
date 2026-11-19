---
name: dk-routine-triage
description: Routine (daily) — file each finding from dkify's incidents, red workflows and unreadable sources as exactly one issue per cause, comment only when the evidence changes, and reopen a regression. A second run on the same facts writes nothing.
argument-hint: "[--dry-run] [--repo owner/name]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub). It runs on the routine contract that `dkify routine` enforces.

- **Cadence**: daily, against the default branch. A person may run it by hand at any time.
- **Tier**: `file`. It may create, comment on, update and reopen issues, and nothing else: no commit, push, branch,
  PR, label creation, deploy or setting change. `dkify routine` refuses any other action and records the refusal.
- **Idempotent**: every issue carries `<!-- dk-routine:triage:<cause> -->` and `<!-- dk-evidence:<fingerprint> -->`.
  One cause has one issue; a run is not an issue.
- **Single flight**: one triage run per repo at a time. If `dkify routine triage` says a run is already open and no
  triage is running, a person decides: `dkify routine abandon triage --reason "<why>"`. Never abandon a run you did
  not see die.
- **Record**: one `dk.routine-run.v1` per run under `.dk/runs/routines/triage/` (gitignored); attach its path to your
  report. Never commit it.
- **`--dry-run`**: plans every write, records it as `would`, writes nothing a later run reads.

## Steps

1. **Check the tool.** `dkify --version` must be the hub line (the workspace `dkify`, not an older one on PATH);
   `dkify routine --help` must list `triage`. `gh auth status` must succeed for the repository; if it does not,
   run anyway: the `issues` and `runs` sources will be recorded `unavailable` and filed as one `unknown` finding.
2. **Dry run first** on a repository this routine has not run in before: `dkify --json routine triage --dry-run`.
   Read the planned actions. A plan that would create more than ten issues on a first run is a baseline, not news:
   stop and report it to the person instead of filing.
3. **Run.** `dkify --json routine triage`. It gathers, reconciles and applies in one step:
   - sources: the repository's issues carrying a triage marker, dkify's open incidents on this machine
     (`dkify feedback list`), and the latest run of each workflow on the default branch;
   - per cause: no issue → create; open with the same evidence → nothing; open with new evidence → one comment and
     the fingerprint updated; closed as completed → reopened as a regression; closed as not planned → nothing.
4. **Read the record** (`dkify --json routine show triage`) and report:
   - sources and their status; findings by class (`bug`, `improve`, `unknown`);
   - each action taken, with the issue it touched; any `refused` or `failed` action, with its reason;
   - the record's path.
5. **Do not** close issues, edit titles or labels, or route a finding anywhere else: closing with the proving sha and
   routing through `dk.finding.v1` belong to later routines (dk#723).

## Output

```
dk-routine-triage: <run_id> on <repo> — <n> finding(s), <n> write(s), <n> refused
  sources: issues ok · incidents ok · runs unavailable (gh-failed)
  created #N <cause> · commented #N <cause> · reopened #N <cause>
  record: .dk/runs/routines/triage/<run_id>.json
```

## User input

$ARGUMENTS
