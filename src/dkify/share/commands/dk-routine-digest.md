---
name: dk-routine-digest
description: Routine (daily) — turn the last 24 hours of routine records into one message (what each routine found and did, and what needs a person), print it, and send it only on configured channels.
argument-hint: "[--repo owner/name]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`.

- **Cadence**: daily, after the other routines. A person may run it by hand at any time.
- **Tier**: `read`. It writes nothing anywhere: no issue, no comment, no file outside its own record.
- **Input**: every real (not dry-run) `dk.routine-run.v1` record that started in the last 24 hours, its own left out.
- **Needs a person**: a failed or refused action, an `unknown` finding (a source that did not answer), an abandoned
  run.
- **Channels**: `[notify] channels` in `.dk/config.toml`. Empty means print only. `stdout` is the one channel that
  exists; any other name is refused as unknown and the exit is 1.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/digest/`; never committed.

## Steps

1. `dkify --json routine digest`.
2. Relay the `message` field as it is. Do not summarise it again or add to it.
3. If the exit is 1, say which channel name is unknown and that `[notify] channels` needs fixing.

## Output

The digest's own message, then:

```
  record: .dk/runs/routines/digest/<run_id>.json
```

## User input

$ARGUMENTS
