---
name: dk-routine-factory
description: Routine (daily) — review the last day of the factory's own runs (attempts, red rate by station, judge disagreements, cost, stalls, features stopped on a blocker) and file one marked issue per cause worth a person.
argument-hint: "[--dry-run] [--tier file] [--repo owner/name] [date]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`. It reviews the machine that builds, not the code it builds.

- **Cadence**: daily, over the previous UTC day (or the date given). A person may run it by hand at any time; nothing
  in dkify schedules it.
- **Tier**: ceiling `file`. It may create, comment on and reopen issues and nothing else: no commit, branch, PR,
  pipeline edit, gate change, pin, merge, or cluster read.
- **Sources**: the attempt records under `.dk/runs/**` (`dk.task-attempt.v1`), each feature's `tasks.md` and
  `stage-status.md`, `dkify report review` for the same window, and `dkify report log` for the runs it summarises. A
  source that does not answer is recorded `unavailable` and is a finding: a blind day never reports as a quiet one.
- **What counts as a finding**: a station whose red rate rose against the baseline, a feature whose stage has been
  open with no attempt for two days, a task abandoned or rolled back more than once, a judge verdict that disagreed
  with the merge, a day's model spend past its cap, a feature stopped on a blocker a person has to clear. A single red
  attempt that the next one fixed is a number in the record, not an issue.
- **Idempotent**: every issue carries `<!-- dk-routine:factory:<cause> -->`, where the cause names the station or
  feature and the reason (`gate:pytest`, `stall:893-x`, `spend:daily`), never the run. Search open and closed issues
  for the marker first: a match gets a comment with the new evidence, and a regression reopens the issue. A run is not
  an issue.
- **Budget**: `[routines.budget] other` in `.dk/config.toml`. Stop before a step that would pass it and record why.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/factory/`, never committed.
- **`--dry-run`**: every step with `--dry-run`, which writes nothing a real run reads and needs no single flight.

## Steps

1. `dkify --json routine begin factory --tier file` (add `--dry-run` for the rehearsal). A refusal naming an open run
   means another factory run holds the flight: report it and stop.
2. Read, per source: `dkify --json report log`, `dkify --json report review`, and the attempt records under
   `.dk/runs/**`. Record each with
   `dkify --json routine source factory <name> --status ok|unavailable --detail '<what it answered>'`.
3. Compute the day's numbers: attempts started, landed, rolled back, held; red rate per gate and per station; judge
   verdicts and their confidence; minutes and dollars per landed task; every feature with an open stage and the age of
   its last attempt. Compare each against the run before it and print both numbers, never a verdict alone.
4. Record each finding with
   `dkify --json routine finding factory <source> --class bug|improve|unknown --title '<one line>' --evidence '<the
   records and shas it rests on>'`. `bug` is a factor that lost work; `improve` is one that cost time or money.
5. File what needs a person, one issue per cause, each body carrying its marker and its numbers:
   `--class bug` and a red rate that rose → the station's owner; a stall → the feature's last verb; a blocker → the
   person who owns the decision. Before filing, search open and closed issues for the marker. Record the write with
   `dkify --json routine action factory issue.create --target <n> --cause <cause>`.
6. `dkify --json routine finish factory`. Report from that record: the day's numbers, the findings, the issues it
   created or commented on, and what it could not read.

## Output

```
dk-routine-factory: <run_id> on <repo> [file] — <n> source(s), <a> attempts, <r> red, <s> stalled, <k> issue(s)
  red rate   pytest: 9/40 (22%, was 8%) — the one gate that rose        → issue #<n>
  stall      893-routine-closeout: stage 2 open, last attempt 3 days    → dkify stage status
  spend      daily: $41 of $50 (other)                                  → a person
  record: .dk/runs/routines/factory/<run_id>.json
Next: <the owner verb or person for the first finding, or nothing that needs one>
```

## User input

$ARGUMENTS
