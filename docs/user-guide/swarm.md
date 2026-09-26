# Swarm: parallel implementation

`dkify swarm` executes the graph's wave plan — tasks whose dependencies are satisfied and
which do not write the same files — in **isolated git worktrees**, then merges the results
back.

```bash
dkify swarm plan                 # the waves, from the graph. Spends nothing.
dkify swarm run                  # run each wave in worktrees, merge results back
dkify swarm run --feature <n>    # one feature
dkify swarm run --stage          # only the current stage's tasks (stage-status.md)
dkify swarm run --max-workers 8  # machine capacity, not a superstition
```

## Why it exists — what it replaced

`/dk-swarm` used to be a prompt that promised parallel execution it could not safely
deliver:

| old shape | new shape |
|---|---|
| Wave planning was a **keyword scan** — find schema tasks by searching descriptions for "schema", pull them forward, and read ordering out of a **prose paragraph**. | Waves come from `dkify graph waves`: dependencies satisfied **and** no shared file writes, checked, not guessed. |
| Worker cap was **2, hardcoded** in the prompt — because the file-overlap check was a textual heuristic nobody trusted. | The graph makes the overlap check sound, so `--max-workers` defaults to 4 and is a capacity knob, not a superstition. |
| IPC was **grepping `SWARM_RESULT:{...}` out of `/tmp/swarm-<name>.log`**, with "mine the worktree branch's git log" as the fallback. | Each worker writes its own **ledger record**; liveness comes from the process handle. |
| Pre-flight **force-committed** your working tree — "Do NOT ask the user — just commit automatically." | Your uncommitted work is **stashed** (a *named* stash, recoverable by hand even if the process dies), and restored on completion. |
| Merge conflicts were **resolved by the model** — "resolve the conflict by combining both workers' changes", committed `--no-edit`. | Merge conflicts are **surfaced by default**. |

## The mechanics

1. **`dkify swarm plan`** — reads the graph and prints the waves: for each wave, the task
   ids, the files they write, and the ledger lineage. Spends nothing.
2. **`dkify swarm run`** then, for each wave:
   - stashes any uncommitted work (named stash, recorded in the ledger),
   - cuts one worktree per task (subject to `--max-workers`),
   - runs `execution.worktree_setup` in each, when it is set, so the project's gitignored
     build outputs are there before the agent starts (see
     [Worktree setup](implement.md#worktree-setup)),
   - dispatches each task to the agent (`--agent`, `--budget <usd>`) on its lane — the
     row's `[model:<lane>]`, its allocation, or `--force-model <lane>` (see
     [Which model a task runs on](implement.md#which-model-a-task-runs-on)),
   - runs the task's gates inside the worktree,
   - merges the branch back, or surfaces the conflict.
3. Each worker writes its own ledger record (`kind: worker`, parent = the wave), so
   `implement status`-style questions have a real answer even if the process dies mid-wave.

Waves are executed **sequentially** — wave N+1 never starts until wave N has merged — which
is what makes the wave plan honest: no task in a later wave depends on work that has not
landed.

### Budget across workers

`--budget` is a ceiling for the whole run, not per worker. dkify enforces it **itself**
(pre-flight against accumulated ledger spend, with a timeout as the hard stop) because
only claude among the agent CLIs has a native `--max-budget-usd`; the rest have neither.
See [agents.md](../tech/agents.md), "Budget cannot be delegated". `--budget` on a `goose` worker
is advisory by construction, and `dkify doctor` (`DK025`) says so plainly.

## What makes a wave unsafe

Two rules, both structural:

- **Unmet dependencies** — a task whose `[needs:]` are not satisfied cannot run yet. This
  is what the *graph* decides, not the prompt. (This is also why a wave plan from a stale
  graph is a guess: `graph waves --strict` refuses to produce one.)
- **Shared file writes** — two tasks writing the same path conflict, so they land in
  different waves. This is the check `[P]` alone could never make: `[P]` is a claim;
  `graph.json` is a fact.

## Failure modes

- **`conflict`** — a worker's branch could not merge cleanly. The conflict is surfaced,
  not resolved by the model; `git status` in the worktree tells you what is left.
- **`gate_failed`** — a worker produced work that failed its gates. The work is not merged,
  and the ledger records the failure with the gate results attached. The attempt is saved
  to a ref before the rollback; `dkify implement recover` can adopt it (see
  [Saved attempts](implement.md#saved-attempts)).

Below the summary table, the swarm's own run id and each lane's run id are printed on lines
of their own (`swarm run: <id>`, `T002 run: <id>`). `dkify implement recover <swarm run id>` lists every lane's retained work (its
worktree, branch or saved attempt) and takes `--adopt-commit`, `--adopt-file` and
`--discard` by task id; `recover <lane run id>` does the same for one lane.
- **Escalation** — with `execution.escalate: on`, a task that failed for a model reason
  is retried inside its own lane's worktree — on the row's `[fallback:]` lane, else one
  rung up its kind's chain — before the lane reports. Lanes escalate independently. A
  row's `[model:]` marker is its starting rung, not a pin; only `--force-model` pins the
  run. `--escalate-to <lane>` and `--no-escalate` work as on `implement run`. The
  row shows the last attempt, and the superseded attempts are in the ledger. See [Escalation](implement.md#escalation).
- **Worktree setup** — a lane whose `execution.worktree_setup` failed, timed out or
  changed tracked files reports `failed` with an `environment failure (worktree_setup)`
  blocker. Its agent never ran, it does not escalate, and its worktree is retained. See
  [Worktree setup](implement.md#worktree-setup).
- **Budget / turn halts** — `budget_halt` in the ledger; the run stops, work already merged
  stays merged, and the run resumes from the first incomplete wave.

## Relationship to `dkify implement`

`implement` runs **one task at a time in the working tree**; `swarm` runs tasks **in
parallel in isolated worktrees**. Same gates, same ledger, same agent dispatch — the
difference is isolation and concurrency. Use `implement` when the task list is small or
conflict-prone; use `swarm` when the graph's waves give you safe parallelism.