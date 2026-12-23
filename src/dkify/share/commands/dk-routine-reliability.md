---
name: dk-routine-reliability
description: Routine (monthly) — audit one month of agent work against the recorded baseline (rolled-back attempts, unverified edits, reverts, repeated incident fingerprints), one marked issue per cause.
argument-hint: "[--dry-run] [--tier file] [--repo owner/name] [month]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`. It audits how the agents worked, not what the product does.

- **Cadence**: monthly, over the previous calendar month. A person may run it by hand at any time; nothing in dkify
  schedules it.
- **Tier**: ceiling `file`. It may create, comment on and reopen issues and nothing else: no commit, branch, PR, gate
  edit, quarantine, revert, or `tasks.md` change.
- **Sources**: the attempt records under `.dk/runs/**` (`dk.task-attempt.v1`), `dkify report log` for the same window,
  `dkify feedback list` for the incidents this machine recorded, and `git log` for the commits that revert another
  commit. A source that does not answer is recorded `unavailable` and is a finding: the month is not audited when a
  source was blind.
- **The baseline** is the previous reliability run's record (`dkify --json routine show reliability`): attempts,
  rolled-back and abandoned counts, red-gate rate, incident fingerprints and revert count. Compare like with like and
  print both numbers. With no earlier record, this run writes the baseline and says so: it files a cause only for work
  that lost something, never for a rate it cannot compare.
- **What counts as a finding**: work rolled back after verification, edits made with no `dkify task verify` behind
  them, a feature reverted after merge, one incident fingerprint recurring across two or more features, a task
  abandoned and re-attempted three times. A single red attempt is a number in the record.
- **Idempotent**: every issue carries `<!-- dk-routine:reliability:<cause> -->`, where the cause names the pattern and
  the place (`revert:<sha>`, `fingerprint:218fb79972d730b1`, `unverified:900-x/T004`). Search open and closed issues
  for the marker first: a match gets a comment with the new evidence; a regression reopens it. A run is not an issue.
- **Never**: re-run a gate to see whether it still fails, re-verify an attempt, edit a test, quarantine a job, or close
  a finding on someone's behalf. Each belongs to the verb the finding names.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/reliability/`, never committed.
- **`--dry-run`**: every step with `--dry-run`, which writes nothing a real run reads and needs no single flight.

## Steps

1. `dkify --json routine begin reliability --tier file` (add `--dry-run` for the rehearsal). A refusal naming an open
   run means another audit holds the flight: report it and stop.
2. Read the baseline: `dkify --json routine show reliability --run <id>`; `3` ("no runs recorded") is an empty
   baseline, not an error. Then record each source with
   `dkify --json routine source reliability <name> --status ok|unavailable --detail '<what it answered>'`.
3. Count the month: attempts started, landed, rolled back, abandoned, held; which gate went red and how often; every
   `Revert` commit and the commit it undoes; every incident fingerprint from `dkify feedback list` and the features it
   touched. Print each against the baseline's number.
4. Trace every rolled-back, abandoned or reverted unit to its record and its gate output. A rollback whose cause is a
   flaky gate is a finding about the gate; one whose cause is the task's own instructions is a finding about the task's
   brief. Never conclude from a title alone, and never re-run a gate to confirm a count.
5. Record each pattern with
   `dkify --json routine finding reliability <source> --class bug|improve|unknown --title '<one line>' --evidence
   '<records, shas, fingerprints>'`. `improve` is a rate worth moving with its metric named; `unknown` is a source that
   did not answer.
6. File one issue per cause, each body carrying its marker, its numbers and the verb that owns the fix, and record the
   write with `dkify --json routine action reliability issue.create --target <n> --cause <cause>`.
7. `dkify --json routine finish reliability`. Report from that record: the month, the baseline delta, the causes, the
   issues, and every source that did not answer. This record becomes next month's baseline.

## Output

```
dk-routine-reliability: <run_id> on <repo> [file] — <n> source(s), <a> attempts, <r> rolled back, <v> revert(s)
  rollback   19 of 214 attempts (8.9%, was 6.2%) — 11 on the pytest gate  → issue #<n>
  revert     <sha> undoes <sha> (feature 893, gate green both sides)       → issue #<n>
  repeated   fingerprint 218fb79972d730b1 in 3 features (34 hits)         → issue #<n>
  baseline   no earlier record: this run's numbers are the baseline
  record: .dk/runs/routines/reliability/<run_id>.json
Next: <the owner verb or person for the first cause, or nothing to change this month>
```

## User input

$ARGUMENTS
