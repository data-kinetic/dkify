# Data model: 739-feature-rename

No new file and no new schema. Re-scoped against v3.9: the rename appends to the attempt log, never rewrites it, and adds one field.

## The carried attempt (per checkout, `.dk/runs/tasks.jsonl`)

| | |
|---|---|
| When | after the move, and on the already-moved path (FR-009) |
| Which | for each task whose latest attempt is under `<old>` (`runlog.latest_by_task(project, old)`), unless the task already has an attempt under `<new>` |
| What | that latest line, appended through `runlog.record_attempt`, with `feature` = `<new>` and `renamed_from` = `<old>`. Every other field is copied as it was, including `attempt`, `outcome`, `commit` and `ts` |
| Kept as is | every line already in the file, byte for byte and in order; lines of other features |

`renamed_from` is an added field of `dk.task-attempt.v1`, which is add-only (`runlog.py:3-6`, AGENTS.md). `tests/fixtures/task-attempt.v1.json` and `tests/unit/test_runlog.py::FROZEN` gain it, so the pin covers it. A second rename sets `renamed_from` to the name it carried from, so each carried line names its own step.

**Readers**:

| Reader | What it does with a carried line |
|---|---|
| `state.fold` via `runlog.latest_by_task(project, new)` (`state.py:134-199`, `:239`) | reads it as the task's latest attempt: held, awaiting merge and landed follow. Unchanged code |
| `taskrun._record` (`taskrun.py:577`) | numbers the next attempt from the highest `attempt` of the task under the feature (T017). On a log without renames, the highest number equals the count it used before |
| `report.attempt_lines` (`report.py:234-247`), and through it `report` and `usage` (`usage.py:669`) | skips it: a carried line is state, not an attempt (T017) |
| `nudge.build_packet` (`nudge.py:92`) | sees a carried failure as the task's latest failure, which is true. Unchanged code |
| `heal` (`heal.py:74`) | finds attempts by `run_id`. A carried line repeats a `run_id`, and `heal` takes the last: the same attempt, under the name the folder has now. Unchanged code |

**Atomicity**: `record_attempt` appends one line per call (`emit.append_line`, `sync=True`). Nothing is replaced, so a line another process appends at the same moment is never lost. v3.9 already refuses the rename while a task of the feature is open (`features.py:170-171`).

## The active feature (`.dk/runs/active-feature`)

It becomes `<new>` when it was `<old>` (v3.9, `features.py:199-206`), or when the current branch is `<old>` (T017). Otherwise, unchanged.

## History, never rewritten

`tasks.jsonl`'s existing lines, `events.jsonl`, `nudges.jsonl`, and `<run_id>/` bundles of finished attempts (`snapshot.json`, `invocation.json`, logs). Each records what happened under the name in use at the time.

## Nothing to carry

- **Full-gates runs**: `full-gates.json` is keyed by head, not by feature (`gates.py:589-631`). #708's flag is the same before and after a rename.
- **Swarm manifests**: v3.9 refuses the rename while a run of the feature is `prepared` or `unverified` (`features.py:172-178`). `merged` and `aborted` runs change no state.
- **Open task pointers**: v3.9 refuses while one of the feature is open (`features.py:170-171`).

## The rename's result

v3.9's keys plus `carried`, `matches`, `branch` and `commands` (contracts/cli.md). On the already-moved path: `feature`, `old`, `carried`, `moved: false`.
