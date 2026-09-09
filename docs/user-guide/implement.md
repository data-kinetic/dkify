# Implement: task execution with teeth

`dkify implement` runs each pending task through a loop that ends in one of two ways:
**commit**, or **roll back**. Work that fails its gates is *removed from the tree*, not
left beside a tick in `tasks.md`.

```bash
dkify implement run                 # every pending task
dkify implement run --feature <n>   # one feature
dkify implement run -t T004 -t T007 # specific tasks (repeatable)
dkify implement run --stage         # only the current stage, per stage-status.md
dkify implement run --keep-going    # don't stop at the first failure
dkify implement status              # what's pending, and what the ledger says about attempts
```

## The loop

For each task: `pre-sha → agent → gates → commit, or roll back`.

1. **pre-sha** — the working tree is snapshotted before the agent runs, so the next step
   has a before to compare against. (It is a sha, not a copy — the tree is assumed clean
   of local edits to the files the task writes.)
2. **agent** — the task is dispatched to the headless agent (`--agent`, `--model <alias>`,
   `--budget <usd>`). One task, one ledger record.
3. **gates** — `.dk/gates.yaml` runs against the result. Gates run from the repo root.
4. **commit, or roll back** — gates green → commit with the task id in the message; gates
   red → the work is **removed**, and `gate_failed` lands in the ledger with the failing
   gate's output attached.

That last step is the whole point. The command's own help is blunt about what it replaced:

> Work that fails its gates is REMOVED, not left in the tree with a tick beside it in
> tasks.md — which is what happened before, because the old command's verification was
> "run available validation, if configured" with no consequence attached.

## Gates

`.dk/gates.yaml` (see the [scaffold template](../../templates/scaffold/gates.yaml)) declares
the project's verification:

```yaml
gates:
  - name: ruff
    command: "ruff check ."
    must_exit: 0
    timeout_s: 60
  - name: pytest
    command: "pytest -x -q"
    must_exit: 0
    timeout_s: 180
```

- **No gates is a legitimate state.** A fresh scaffold has not chosen its toolchain yet.
  The loader does *not* invent `pytest -x -q` for what might be a Go project — a gate that
  fails for the wrong reason on every task is worse than no gate. (The scaffold ships the
  Python defaults commented out, plus stubs for TypeScript/Node and Go.)
- Each gate result is recorded in the ledger (`GateResult`: name, command, exit code,
  elapsed ms, bounded stdout/stderr tails).
- `gates.yaml` is consulted by `dkify implement` and — when the distributor is enabled —
  by `dkify distributor run`, where failures kick off the escalation chain.

### The reviewer pass

When the distributor is enabled, `gates.yaml` also drives an optional **reviewer pass** —
a second model, from a *different family*, reads the diff and emits a verdict before
commit. `reviewer_rejected` is a distinct ledger outcome, deliberately not `gate_failed`:
a lint failure and a human-style "this design is wrong" are different kinds of refusal.
The family rule is set in `distributor.yaml`.

## The ledger's role

Each task attempt writes a `kind: task` record with `parent_run_id`, the task id, files
touched, gate results, and outcome. `dkify implement status` reads those records to say
what is pending and what the recent attempts did — so a task that failed three times
*shows* the three attempts and their gate output, rather than a single red row.

## Failure modes

- **`gate_failed`** — work removed, ledger records which gate refused it.
- **`no_result`** — the agent produced nothing through any result channel. A real outcome,
  not an exception (see [agents.md](../tech/agents.md), "How a result comes back").
- **`budget_halt` / `turn_halt` / `timeout` / `stuck_loop`** — the run stopped itself.
  `--keep-going` continues past failures but not past a budget halt.
- **`conflict`** — a task whose work collided with something already committed
  (relevant when tasks are dispatched with parallel intent outside `swarm`).

## Outcomes the engine decides

- **`deferred`** — the agent stopped on an external gate (credential, live verify, human),
  possibly with a **code half already written**. The engine preserves that half: a real
  diff (anything outside `.dk/` pipeline state) is committed with a `(deferred)` subject
  and the run id, the row is **not** ticked, and the agent's blockers are appended to
  `memory/blockers.md` (idempotently, by `B\d+` id). No diff → no commit. Re-running the
  task once the gate opens starts from the preserved half.
- **`rejected`** — the agent reported `done` with no real implementation: only pipeline
  files touched, or a declared output path missing. Rejected **before** any tick or
  commit; the ledger records it, and nothing is left to undo. Documentation-only rows
  carry the `[docs]` marker in `tasks.md` to be allowed this.
- **`interrupted`** — the batch was stopped between tasks (Ctrl-C). The parent record is
  finalized `interrupted`, and re-running the **same command** resumes: tasks the ledger
  already shows landed (`done`/`deferred`/`blocked`) are skipped — tick or no tick.

## Relationship to `dkify swarm`

`implement` is the single-task loop; [`swarm`](swarm.md) is the parallel, isolated-worktree
version. Same gates, same ledger, same dispatch — `swarm` additionally checks the graph
for safe concurrency. Small or conflict-prone list → `implement`; graph gives you safe
waves → `swarm`.