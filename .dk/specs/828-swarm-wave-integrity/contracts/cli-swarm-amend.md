# Contract: `dkify swarm amend`

```
dkify swarm amend --run <run> --task <T> --add-file <path> [--add-file <path> …] [--json]
```

Adds paths to one lane task's declaration while its wave is prepared, with the lead's approval.

## Effects (all or nothing)

1. The lane worktree's `tasks.md` row of `<T>` declares each new path (appended to the clause after the last ` — `, or a new clause), written atomically by `tasks.add_files`. The lane's own `task verify` commits it with the lane's work.
2. `swarm.json` of the run: `amendments[<T>]` gains each new path (order kept, no repeats).
3. `.dk/runs/swarm-active.json`: the run's `lanes[<T>]` gains each new path, so the lead's edit guard covers it.
4. One NDJSON event `swarm.amend` with `run`, `task`, `added`, `already`.

At merge, every recorded amendment of a merged task is applied to the target's row in the tick commit, whatever else happened to that row.

## Result

`--json` result line: `{"run": "<run>", "task": "<T>", "added": ["tests/test_a.py"], "already": []}`.
Human: `swarm <run>: T001 now declares \`tests/test_a.py\` (recorded; applied at merge)`; for a path already declared: `T001 already declares \`a.py\``.

## Exit codes

| Code | When |
|---|---|
| 0 | added, or every path was already declared |
| 2 | the run is not `prepared`; `<T>` is not in the run; its worktree does not exist; a path is absolute, contains `..`, or is empty; a path overlaps a path another lane of the run declares or was amended to (the message names that lane); no `--add-file` |

Nothing is written on exit 2. Runs under the swarm lock like `prepare`, `merge` and `abort`.
