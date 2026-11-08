# herdr supervisor

`herdr` is the terminal runtime the coding agents live on. One supervisor (a `codex` or `omp` agent) runs in one
pane and watches the workers (the agents running `dkify` and `mini-factory`) in the others. The full procedure is
`common/runbooks/herdr-supervisor.md`.

## Shape

```sh
# one workspace per feature
created=$(herdr workspace create --cwd ~/Code/dk --label dk --no-focus)
pane=$(printf '%s\n' "$created" | jq -r '.result.root_pane.pane_id')

# a worker pane
split=$(herdr pane split "$pane" --direction right --no-focus)
worker=$(printf '%s\n' "$split" | jq -r '.result.pane.pane_id')

# the supervisor
herdr agent start supervisor --kind omp --pane "$pane"
herdr agent prompt supervisor "Read mini-factory status and dkify tasks; hold one full-gate slot; report the next task." \
  --wait --until idle --timeout 600000
```

## The loop

1. The supervisor reads `mini-factory --json status` and `dkify tasks`, then names the one runnable task.
2. A worker runs `dkify task begin <T>` then `dkify task verify <T>`; the supervisor waits on `herdr agent wait`
   or `herdr pane wait-output`.
3. On a block, the supervisor reads the pane (`herdr agent read`), answers a bounded question through
   `mini-factory answer`, or hands the dialog to the person (`herdr agent send-keys`).
4. Progress goes to the `mini-factory` ntfy topic; the `dk-ntfy` skill is the subscribe/publish bridge.

## Rules

- One full-gate slot per repo; never two `task verify` runs at once.
- The supervisor never edits a task's files; it reads, decides and dispatches.
- A credential stays on the trusted host; never put it in a pane command line.
- A `herdr` restart restores the layout, not the processes: re-read `mini-factory status`, reconcile pending
  transitions, then resume.