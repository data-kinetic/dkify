# Implement: task execution with teeth

`dkify implement` runs each pending task through a loop that ends in one of two ways:
**commit**, or **roll back**. Work that fails its gates is *removed from the tree*, not
left beside a tick in `tasks.md`.

```bash
dkify implement run                 # every pending task
dkify implement run --feature <n>   # one feature
dkify implement run -t T004 -t T007 # specific tasks (repeatable)
dkify implement run -t T011 --rerun # re-attempt a deferred or blocked task
dkify implement run --stage         # only the current stage, per stage-status.md
dkify implement run --keep-going    # don't stop at the first failure; dependents still wait
dkify implement status              # what's pending, and what the ledger says about attempts
dkify implement recover <run_id>    # an implement or swarm run: list retained work; --adopt-commit, --adopt-file, --discard
```

## The loop

For each task: `pre-sha → agent → gates → commit, or roll back`.

1. **pre-sha** — the working tree is snapshotted before the agent runs, so the next step
   has a before to compare against. (It is a sha, not a copy — the tree is assumed clean
   of local edits to the files the task writes.)
2. **agent** — the task is dispatched to the headless agent (`--agent`, `--budget <usd>`)
   on its lane (see [Which model a task runs on](#which-model-a-task-runs-on)). One task,
   one ledger record.
3. **gates** — `.dk/gates.yaml` runs against the result. Gates run from the repo root.
4. **commit, or roll back** — gates green → commit as `<task id>: <description>` (the
   row without its id, markers or path clause, cut at a word boundary within 72
   characters); gates
   red → the work is **removed** from the tree, and `gate_failed` lands in the ledger with
   the failing gate's output attached. Before the removal the attempt is saved (see
   [Saved attempts](#saved-attempts)), so a gate that failed for the environment's reason
   does not cost you the work.

Every commit the engine makes (task, deferred, checkpoint, blocker record, and the merge of
a task's worktree branch) is authored by the project's attribution identity and ends with
its trailer, both read from `.dk/memory/attribution.md`. `swarm`'s merges and ticks do the
same.

That last step is the whole point. The command's own help is blunt about what it replaced:

> Work that fails its gates is REMOVED, not left in the tree with a tick beside it in
> tasks.md — which is what happened before, because the old command's verification was
> "run available validation, if configured" with no consequence attached.

## Worktree setup

`implement run` runs each task in a fresh worktree (`git worktree add`), and so do
`swarm` lanes and `dkify distributor run --parallel` waves. A fresh worktree has none of
the project's gitignored build outputs: no `node_modules`, no generated Prisma client, no
built workspace packages, no `.venv`. Without them a gate cannot resolve the project's
own imports until the agent builds them itself, which costs turns on every task, and a
task whose agent does not build them fails its gates for the environment's reason.

`execution.worktree_setup` in `.dk/config.yaml` names the commands that build them. They
run in every new task worktree, after `git worktree add` and before the agent starts:

```yaml
execution:
  # pnpm workspace with Prisma: install from the store, generate the client, build packages
  worktree_setup:
    - pnpm install --frozen-lockfile --prefer-offline
    - pnpm --filter @repo/database exec prisma generate
    - pnpm -r build
  worktree_setup_timeout_s: 600       # seconds for all the commands together (default 600)
```

```yaml
execution:
  worktree_setup: uv sync --frozen  # Python with uv: the project's own .venv in the worktree
```

```yaml
execution:
  worktree_setup: go mod download && go generate ./...   # Go
```

The key takes one command or a list of them. Each runs through the shell in the new
worktree, in order, with the same scrubbed environment gates get. The output goes into the
run's transcript as a `worktree_setup` event (the `implement` or `swarm` run's; dkd writes
it beside the lane's telemetry). Without the key nothing runs, exactly as before.

- **Its outputs must be gitignored.** dkify snapshots the worktree's tracked state (HEAD,
  and every path `git status` lists, with its content) before and after the setup. A
  setup that modifies a tracked file, leaves an untracked file that is not ignored, or
  commits fails the task with a message that names the paths. So the task's pre-state is
  the checkout the agent starts from, and the task diff, scope checks, Jev and saved
  attempts see only what changed after setup. Ignored outputs are invisible to all of
  them, and a rollback never removes an ignored path, so they survive a retry.
- **A failed setup is an environment failure.** A command that exits non-zero, a setup
  that runs past `worktree_setup_timeout_s` (its whole process group is killed) or a
  tracked change stops the task before any agent runs. The record is `failed` with
  `result.environment.category: worktree_setup`, a blocker in `blockers.md` says what
  happened, and the task never escalates: no model can fix the environment. The worktree
  is kept, and a plain re-run tries the task again once the environment is fixed.
- **It runs once per task worktree, so keep it cheap.** `implement run` gives every task
  a fresh worktree, and so do swarm lanes and dkd waves, so a run of 40 tasks pays the
  setup 40 times. Point it at a shared cache, never a cold download:
  - pnpm: `pnpm install --prefer-offline`. Every worktree links from the one content-
    addressed store, so an install is mostly hard links. A `--frozen-lockfile` install
    also skips resolution.
  - uv: `uv sync --frozen`. uv's global cache (`~/.cache/uv`, or `UV_CACHE_DIR`) is
    shared by every worktree, so a sync links or copies wheels it already has.
  - Go: `go mod download`. It reads the module cache (`GOMODCACHE`, by default
    `$GOPATH/pkg/mod`), which every worktree shares, and build output goes to the shared
    `GOCACHE`.

  Build only what the gates import. A whole-monorepo `pnpm -r build` per task is the
  expensive shape; `pnpm --filter @repo/database... build` is the cheap one.
- **In place it runs once.** `dkify distributor run` without `--parallel` works in your
  own checkout, so it runs the setup once, before the first task of the run, not once per
  task. If the setup fails or times out there, dkd restores your checkout to what it was
  before the setup: tracked files the setup edited go back to HEAD, and files it created
  that are neither tracked nor ignored are deleted. Its gitignored outputs stay. A file
  that was already edited or untracked before the setup is never touched: the error names
  it, and you clean it up by hand. A task worktree is not restored; it is kept for
  `dkify implement recover`.
- `dkify config validate` checks both keys. A `worktree_setup` that is neither a command
  nor a list of them is refused before any worktree or agent exists.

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

- **`dkify init` activates the gates for the stack it finds.** `pyproject.toml` or
  `setup.cfg` means Python (ruff, mypy, pytest through `.dk/.venv`); `package.json` with a
  pnpm, npm or yarn lockfile means TypeScript/Node (`lint`, `tsc`, `test`, each only when
  the project has something for it to run, spelled for its package manager); `go.mod`
  means Go (`go vet`, `go test`). The other stacks' rows stay as commented stubs. A bun
  lockfile with no pnpm/npm/yarn one, a `package.json` with no lockfile, and a root
  `go.work` with no `go.mod` are not detected: they get the "unknown" file.
- **No gates is a legitimate state.** When `init` recognises no stack it activates no
  language gate, and says so at the top of the file. The loader does *not* invent
  `pytest -x -q` for what might be a Go project — a gate that fails for the wrong reason
  on every task is worse than no gate. `dkify config set gates.preset python|ts|go` fills
  one in later.
- **`upgrade` never re-targets the file.** It is the project's. When its gates are
  Python's and the repo is detectably Node or Go, `upgrade` prints the `config set
  gates.preset` line that would swap them.
- Each gate result is recorded in the ledger (`GateResult`: name, command, exit code,
  elapsed ms, bounded stdout/stderr tails).
- `gates.yaml` is consulted by `dkify implement` and — when the distributor is enabled —
  by `dkify distributor run`. In both, a failure can kick off the escalation chain (see
  [Escalation](#escalation)).

### The machine's gate budget

Every gate on a machine shares one pool of worker slots. That includes gates from every
project, every session and every swarm lane. The pool is half the CPU cores, rounded
down and at least 1. Without it, each test runner sizes itself to the whole machine: one
`pytest -n auto` beside two Vitest gates once put a 14-core Mac at load 36.

```yaml
# .dk/config.yaml
execution:
  gate_budget: 4               # slots on this machine (default: half the cores)
  gate_budget_timeout_s: 3600  # how long a gate waits for a free slot (default 3600)
```

```yaml
# .dk/gates.yaml
gates:
  - name: lint
    command: "pnpm lint"
    workers: 1                 # slots this gate asks for (default: the whole budget)
```

- **A gate gets at least one slot** and at most `workers`. It takes what is free and
  gives it back when it finishes, before the next gate asks.
- **Its command learns the number** from `DK_GATE_WORKERS`. dkify also sets
  `PYTEST_XDIST_AUTO_NUM_WORKERS`, which is how many workers `pytest -n auto` starts
  (an explicit `-n 8` is left alone). For other runners, pass the number on:
  `vitest run --maxWorkers=$DK_GATE_WORKERS`, `jest --maxWorkers=$DK_GATE_WORKERS`,
  `node --test --test-concurrency=$DK_GATE_WORKERS`.
- **dkify does not set Vitest's variables.** `VITEST_MAX_WORKERS` (Vitest 4 and later)
  and `VITEST_MAX_THREADS`/`VITEST_MAX_FORKS` (3.x) override the project's own config.
  They raise `fileParallelism: false` or `maxWorkers: 1` to the number given, so a
  database suite that runs its files one at a time would run them in parallel.
  `--maxWorkers` keeps `fileParallelism: false`.
- **When every slot is taken, the gate waits.** It prints one line naming who holds the
  slots, and another when it gets its own. After `gate_budget_timeout_s`, or as soon as
  the run is interrupted, the task ends `gate_unavailable`: the gate never ran, the work
  stays in the tree, and the row stays pending.
- **A crashed holder frees its slots.** A slot is an exclusive `flock` on a file under
  `~/.dk/gate-budget/`, and the kernel drops it when the process dies, even under
  SIGKILL.
- **Two projects can set different budgets.** A process uses slots `0` to `budget-1`, so
  projects set to 4 and 8 never hold more than 8 together, and the first never holds
  more than 4.
- **dkify 3.0 and 3.6 share one budget.** The files follow one protocol,
  `dk.gate-budget.v1`, which both lines implement:
  - Slot `i` is `~/.dk/gate-budget/slot-{i:03d}.lock`. A process with budget N uses
    slots `0` to `N-1`.
  - Holding a slot is a BSD `flock(LOCK_EX | LOCK_NB)` on that file. A `fcntl` record
    lock would not conflict with it.
  - Slots are taken and given back while holding a blocking `flock` on
    `turnstile.lock`.
  - A held slot contains a JSON record (`format`, `pid`, `host`, `gate`, `since`). It is
    informational only, and the slot is emptied before release.

### A gate's processes end with it

Each gate command leads its own session, so everything it starts is in one process
group, and dkify ends that whole group:

| When | What happens |
|---|---|
| The gate exits | Anything it left running gets SIGTERM, 1s, then SIGKILL. |
| `timeout_s` passes | The group gets SIGTERM, 5s, then SIGKILL. The gate is a timeout. |
| The run is interrupted | Ctrl-C, or a stop reaching a swarm lane or a dkd wave: the same SIGTERM, 5s, SIGKILL. In a lane the task ends `interrupted`; the work stays in the tree and the row stays pending. |
| dkify itself is killed | A watchdog process sees its owner go and ends the group, even after SIGKILL. |

After the SIGKILL, dkify waits until no live process is left in the group. A zombie does
not count. If the group does not empty within 5s, dkify prints its members on stderr.

A process that starts its own session (`setsid`, a daemon) leaves the group, and the
group kill does not reach it. dkd's `run_bash` tool, the shell of a direct-provider
agent, runs its commands the same way.

### An interrupted task can always be recovered

A task's worktree and branch are on record before either exists and before anything is
spawned: `implement run` and `swarm` write `.dk/runs/<run_id>/attempts/<task>.json`
first. That file is removed once the task's own record is in the ledger.

If the task never records itself, the registration becomes its ledger record instead:
outcome `interrupted`, with the worktree and branch. This happens at once when the run is
interrupted, and the next time you run `dkify implement recover <run_id>` if dkify was
killed outright. Either way, `dkify implement recover <run_id> --discard <task>` finds
the worktree and branch and removes them. `recover` leaves a registration alone while
the dkify process that wrote it is still running.

### After every task: teardown and Docker cleanup

Some of what a gate starts outlives its process group: a Docker container, for example,
belongs to the Docker daemon. Every task that reached its agent cleans up after itself,
whatever its outcome: done, failed, rolled back or interrupted. Each escalation attempt
cleans up before the next one starts.

The gates and the teardown get `DK_RUN_ID`, `DK_TASK_ID` and `DK_WORKTREE` (the tree the
task runs in), alongside `DK_FEATURE` and `DK_PRE_SHA`. Label what they start with them:

```bash
docker run -d --label dk.run="$DK_RUN_ID" --label dk.task="$DK_TASK_ID" \
  --label dk.worktree="$DK_WORKTREE" postgres:16.4
```

```yaml
# .dk/gates.yaml
teardown:
  command: "bash scripts/test-db.sh --teardown"   # runs in the task's tree
  timeout_s: 120                               # default 120
```

After the task, in this order:

1. **`teardown:`** runs, when declared. It gets the gates' environment and runs in its
   own process group. When `timeout_s` passes, that group is stopped. Its output goes to
   the task's transcript (`.dk/runs/<run_id>/transcript.jsonl`, event `teardown`). A
   non-zero exit or a timeout is also printed on stderr. It does not change the task's
   outcome.
2. **Containers labelled `dk.run=<run_id>`** are removed with their anonymous volumes
   (`docker rm -fv`), and volumes with that label are removed too. A resource that also
   carries a label valued `shared` is kept, and is listed as kept in the log. This needs
   a `docker` on PATH and a daemon that answers; otherwise it is skipped. A failed
   removal is printed as `ERROR` on stderr and logged as `docker_reap`.

### `dkify clean`

Run `dkify clean` to find what a task left behind because it never reached its own
cleanup: dkify was killed, the daemon was down, or a removal failed. It looks at every
container and volume on the machine carrying `dk.run`, `dk.task` or `dk.worktree`, or a
label key the current project declares. Then it runs the project's own reaper, if one is
declared:

```yaml
# .dk/config.yaml (dk-os's own setup)
clean:
  worktree_labels: [dkos.test-db]                      # old per-worktree containers
  command: "bash scripts/test-db.sh --reap --yes"       # the databases in its shared container
  dry_run_command: "bash scripts/test-db.sh --reap"     # what --dry-run runs instead
```

| The resource's labels say | `dkify clean` |
|---|---|
| any label has the value `shared` | keeps it, always, as a task's own cleanup does |
| its run (`dk.run`) is still live | keeps it |
| `dk.run`, and a worktree label naming an absolute path that no longer exists | removes it |
| `dk.run`, and the run is finished | removes it |
| no `dk.run`, and a declared key names an absolute path that no longer exists | removes it |
| anything else: no `dk.run`, a worktree that exists, a value that is not a path, or only `dk.task` / `dk.worktree` | keeps it, and says why |
| none of these labels | never lists it, never touches it |

`dkify clean --dry-run` prints the same list and removes nothing. It runs
`clean.dry_run_command` if one is set; otherwise it only prints the `clean.command` it
would run. A reaper that exits non-zero makes `dkify clean` exit 1.

Before the Docker pass, `dkify clean` looks at this project's own leftovers: task
worktrees under `.dk/runs/*/worktrees/` and `dkify/task/*` or `dkify/wt/*` branches that
no run accounts for. "Accounted for" means a ledger record of their run names them, or a
registration does (see
[An interrupted task can always be recovered](#an-interrupted-task-can-always-be-recovered)).
Those belong to `dkify implement recover`. The rest were left by an interrupt before
registration existed, and no dkify command could see them.

| The worktree or branch | `dkify clean` |
|---|---|
| has commits that are not in HEAD | keeps it, always |
| is a worktree with uncommitted files | saves them to `refs/dkify/attempts/<run_id>/<task>`, then removes the worktree and its branch |
| has nothing of its own | removes it |
| is named by a ledger record or a registration | never lists it |
| is a branch outside `dkify/task/` and `dkify/wt/` | never lists it |

`dkify doctor` reports the same leftovers as `DK057`, and `dkify doctor --fix` removes
them under the same rules. `git show refs/dkify/attempts/<run_id>/<task>` shows what was
saved.

A run is live while a dkify process holds `~/.dk/tasks/<run_id>.lock`, from its gates to
the end of its cleanup. The kernel drops that lock if dkify dies. dkify does not use the
ledger for this, because a task's record is closed when its agent ends, before its gates
run.

### The reviewer pass

When the distributor is enabled, `gates.yaml` also drives an optional **reviewer pass** —
a second model, from a *different family*, reads the diff and emits a verdict before
commit. `reviewer_rejected` is a distinct ledger outcome, deliberately not `gate_failed`:
a lint failure and a human-style "this design is wrong" are different kinds of refusal.
The family rule is set in `distributor.yaml`.

A schema-valid verdict with `approved: false` is `reviewer_rejected`, with its blockers,
even when the reviewer's result envelope contradicts it (`"ok": true` beside
`"outcome": "gate_failed"`). The review run and the task's `result.reviewer.trace` carry an
`envelope_diagnostic` naming the inconsistency. A rejection is the safe direction: nothing
commits either way. Approvals stay strict: an approval in an inconsistent envelope is
`reviewer_unavailable`, and a run that timed out, exited non-zero or wrote its result for a
different command or run is never read as a verdict.

## The ledger's role

Each task attempt writes a `kind: task` record with `parent_run_id`, the task id, files
touched, gate results, and outcome. `dkify implement status` reads those records to say
what is pending and what the recent attempts did — so a task that failed three times
*shows* the three attempts and their gate output, rather than a single red row.

A task's state is its **latest** record — a `task` record, or a swarm lane's `worker`
record, whichever is newer. It has landed when that record is `done`, `deferred` or
`blocked`; any other outcome, including `dependency_unmet` and one this version does not
know, means pending. A lane's `done` lands only once its work reached the target (its
commit is in HEAD's history, or, with nothing to commit, its row is ticked); until then it
reads `awaiting_merge`: not landed, not run again, and `implement run --task` refuses it.
The check is exact and costs at most one git call for all such lanes together (a ticked
row costs none); a git failure is reported, never read as "not merged".

Rows held back behind a `⏸`/`⛔` row, by `[needs:]` or by phase order, are listed as
waiting too (`T003 needs T001 (held ⏸ deferred, earlier phase)`) by `status`, `next`,
`run` and the conductor's `result.waiting`. `implement status` and `implement run` compute this with the same function,
so what `status` calls pending is what `run` will dispatch. `status` also lists the
deferred and blocked tasks a plain run skips, and the tasks waiting on them. One function,
`task_view`, decides what is runnable for `status`, `next`, `run`, the conductor, the MCP
`tasks` tool (`pending_only`) and the wave planner behind `swarm` and dkd's walk, so none of
them can disagree: a deferred task is never re-run by a swarm, and a task whose declared
dependency is deferred or blocked is not counted as runnable. `next` also respects the
current `/dk-stage` range strictly: when nothing in it is runnable it says so rather than
opening a later stage's task.

## Failure modes

- **`gate_failed`** — work removed from the tree and saved to a ref first; the ledger
  records which gate refused it and where the attempt is.
- **`no_result`** — the agent produced nothing through any result channel. A real outcome,
  not an exception (see [agents.md](../tech/agents.md), "How a result comes back").
- **`budget_halt` / `turn_halt` / `timeout` / `stuck_loop`** — the run stopped itself.
  `--keep-going` continues past failures but not past a budget halt.
- **`conflict`** — a task whose work collided with something already committed
  (relevant when tasks are dispatched with parallel intent outside `swarm`).
- **`failed`, environment `worktree_setup`** — `execution.worktree_setup` failed, timed
  out or changed tracked files in the task's worktree. No agent ran and nothing escalates;
  see [Worktree setup](#worktree-setup).

## Declared dependencies, `--task` and `--keep-going`

A run never launches a task on top of a dependency that is missing. Each task's worktree is
cut from the current `HEAD`, so a dependency that did not land is not in it, and the agent
would work against a guess. A task whose dependency is deferred or blocked is not
attempted, gets no ledger record and is not a failure: the run prints one line for it,
`waiting: T002 needs T001 (deferred)`, runs everything else that is runnable and exits 0
when nothing else failed. The batch record and the conductor's record list the waiting
tasks under `result.waiting`. A dependency that fails in the same batch still leaves its
dependents a `dependency_unmet` record (below). Without `--keep-going` the run stops at the
first task that runs and does not land.

Naming a task does not change that. `dkify implement run --task T002`, when T002 `[needs:]`
T001 and T001 has not landed, refuses before anything is dispatched. It names the
dependency and why, `T002 needs T001 (deferred)`, and prints what to run: the dependency
first (with `--rerun` when it is deferred or blocked), or both together, `--task T001
--task T002`, which runs T001 first and T002 only once T001 lands. `dkd run T002` refuses
the same way. The refusal also names the way out when the dependency's work already
exists: `dkify implement recover <run_id> --adopt-commit <task>` adopts it and records the
task as landed (a `done` record and a tick), or tick its row by hand.

Before launching a task, the run follows its `[needs:]` markers transitively, reading them
the way `dkify graph why` does. Phase order is not followed. A dependency has landed when it
is `done` in this batch or, if it was not attempted in this batch, when its row is ticked or
its latest ledger record is `done`. A deferred or blocked dependency has not landed: the
deferral keeps the task itself out of a plain run, but its work is not in the tree. The walk
stops at a dependency that has landed: its work is on `HEAD`, so it satisfies what needs it
whatever its own dependencies look like.

A task with a dependency that has not landed is not launched. It gets a
`dependency_unmet` record that names what it is waiting on, such as
`waiting on T003 (reviewer_rejected)` or `waiting on T009 (not landed)`. Tasks that do not
depend on the failure keep going. Where the run knows the agent's own outcome, the reason
names it (`model_error`, `timeout`) rather than a generic `failed`. The end-of-run summary
lists the tasks that were not launched and why, and the order to retry in. It then prints
the command to resume with, on a line of its own and with the original run's flags. A plain
resume never re-attempts a deferred or blocked dependency, so when one of those is what the
tasks wait on, the summary prints `dkify implement run --task <id> --rerun` first.

`dependency_unmet` is neither landed nor a failure. The next run dispatches the task as soon
as its dependencies have landed; no `--rerun` is needed. `recover` does not list it, because
nothing was run and nothing was retained.

## Outcomes the engine decides

- **`deferred`** — the agent stopped on an external gate (credential, live verify, human),
  possibly with a **code half already written**. The engine preserves that half: a real
  diff (anything outside `.dk/` pipeline state) is committed with a `(deferred)` subject
  and the run id, the row is **not** ticked, and the agent's blockers are appended to
  `memory/blockers.md` (idempotently, by id). Ids are task-scoped, `T004-B002`: an
  agent's own `B002` is prefixed with its task and an id-less note gets the task's next
  number, so parallel lanes never share an id and a `merge=union` of blockers.md keeps
  every lane's line. A blocker exists only where a line defines it (`- T004-B001 …` or
  `## B001 …`); a note that refers to one ("still blocked by B001") is written once with
  the id it resolves to (`T004-B001` inside T004) and never makes another task's new
  `B001` look like a repeat. No diff → no commit.

  Deferring was the agent's decision, so a plain `implement run` skips the task from then
  on. Naming it with `--task` alone is refused, with a message that names the flag to use.
  Once the gate opens, re-attempt it with `dkify implement run --task <id> --rerun`. The
  batch and the task records both note that you asked, who you are, and what the previous
  outcome was. `--rerun` applies to deferred and blocked tasks only. A `done` task named
  with `--task` is still skipped, with a warning. dkify has no command to re-run
  landed work.

  dkify does not re-attempt a task on its own when its blocker's `Status:` changes: a
  deferred task's ledger record does not reliably identify its `blockers.md` entry.
- **`rejected`** — the agent reported `done` with no real implementation: only pipeline
  files touched, or none of the row's declared outputs touched. Rejected **before** any
  tick or commit; the ledger records it, and nothing is left to undo. Documentation-only
  rows carry the `[docs]` marker in `tasks.md` to be allowed this.

  A row that touched **some** of its declared outputs is not rejected: a declared file
  can legitimately need no change (an optional variable leaves a test env file alone; a
  feature with no new dependency leaves `package.json` alone). The gates and the reviewer
  judge it as usual, and when it lands, the run record carries
  `untouched_declared: [...]` and `implement run` and `implement status` print a warning:

  ```
  warning: T088 landed; declared but unchanged: apps/api/test/support/env.ts
  ```

  The distributor (dkd) applies the same rule, from the one shared definition in
  `dkd/declared_outputs.py`, and prints the same warning. `[docs]` and
  `[intent:verify]` rows are unaffected: docs rows are not held to their declared
  outputs, and verify rows are judged by their evidence.

  One exception: a row another task already built. When the agent changes nothing and
  its result payload carries `already_satisfied` (a string, a list of evidence lines, or
  an object such as `{"by": "T013", "evidence": ["pytest -k json: 3 passed"]}`), the
  attempt is judged like `[intent:verify]`: the gates run, and the reviewer gets the claim
  and its evidence and approves (the row lands, with only its tick) or rejects it. With no
  reviewer configured nobody can judge the claim, so it is rejected with a message saying
  so. An empty `done` without that evidence is rejected as before.
- **`interrupted`** — the batch was stopped between tasks (Ctrl-C). The parent record is
  finalized `interrupted`, and re-running the **same command** resumes: tasks whose latest
  ledger record is `done`, `deferred` or `blocked` are skipped, tick or no tick.
- **`discarded`**: you threw a task's retained work away with
  `dkify implement recover <run_id> --discard <task> [--reason "…"]`. The worktree, its
  branch and the saved-attempt ref are removed, and a `discarded` record with your user
  name and the reason is appended to the ledger. That is now the task's latest record, so
  the task is pending again and the next plain run dispatches it. Re-running the same
  discard is safe: what is already gone counts as removed, and no second record is written.

## Saved attempts

Every outcome that rolls a task back (`gate_failed`, and an agent failure such as
`model_error` or `timeout`) first commits the attempt's changes, tracked and untracked
(ignored files, `.dk/` pipeline state and `rollback.protected_paths` left out), to
`refs/dkify/attempts/<run_id>/<task>`. The commit's parent is the task's pre-sha, and its
author and committer are the project's attribution identity. HEAD, the branch and the
index are not moved, so the scoped rollback that follows leaves the tree exactly as it
was before the task. This holds for a task's worktree and for the in-place (interactive)
path.

The task's ledger record names the attempt under `result.recovery` (`commit`, `ref`). An
attempt that changed nothing gets no commit and no ref; `result.recovery.note` says so.
If the attempt cannot be saved, the rollback is skipped and the work is left in the tree,
with `ATTEMPT NOT SAVED` in the record's error. The save follows the same D022 limits as
the rollback (`rollback.max_files`, `rollback.max_bytes`): when the rollback would refuse,
nothing is saved either, the work stays in the tree, and the record says `ROLLBACK
REFUSED`.

`dkify implement recover <run_id>` lists the task with its saved commit, and
`--adopt-commit <task>` cherry-picks it onto the current branch once the gate is fixed, and
records the task as landed: a `done` ledger record naming the adopted commit, and its row
ticked. A cherry-pick that fails is aborted, never left in progress. Work that already
landed (a merged swarm lane) is not listed, and adopting it is refused.
`--discard <task>` deletes the ref. After a discard, `recover` no longer lists the task
and `--adopt-commit` refuses it, even while git still holds the commit.

## Which model a task runs on

Models are named by **lane**, one vocabulary for every backend (#414):

| Lane | For | claude | dkd (OpenRouter) |
| --- | --- | --- | --- |
| `fast` | setup, tests, bulk mechanical edits | haiku | deepseek-v4.1-flash |
| `docs` | documentation, small prose edits | haiku | gemini-3.5-flash-lite |
| `mid` | ordinary code | sonnet | claude-sonnet-5 |
| `premium` | refactors, high-risk or high-complexity work | opus | claude-opus-5.5 |
| `judge` | dkd's reviewer (never an implementer) | — | gpt-6-sol |

Each lane is mapped once, per backend, in `.dk/models.yaml`: a column per supported
agent CLI (`claude`, `codex`, `goose`) and a `dkd` column
with the provider block `dkify distributor run` calls. The names, their tiers and the
shipped mapping live in `templates/scaffold-distributor/src/dkd/lanes.py`, the one
standard-library file both the engine and the vendored dkd read (like `retry_policy.py`).

A task's first attempt runs on, in order:

1. `--force-model <lane>` — every task, pinned (no escalation). It overrides the
   allocation, and says so.
2. the row's `[model:<lane>]` marker — with or without `.dk/routing.yaml`;
3. `/dk-allocate`'s recommendation (`tasks.routing.json`), or the lane a
   `.dk/routing.yaml` policy selects when the row names none;
4. the agent CLI's own default.

When `.dk/routing.yaml` exists its candidate rules still apply: the chosen lane is routed
as the row's marker, so a lane the policy doesn't list for the agent is refused. A lane
the agent can't resolve (no column for it in `.dk/models.yaml`) stops the run **before
anything is dispatched**, naming the task and the fix — never a silent fall-through to
the agent's default. The lane and why (`override`, `escalation`, `marker`, `routing`,
`default`) are recorded on the run (`model_alias`, `model_source`) and shown by
`dkify implement status`.

Pre-3.0 names still work everywhere: `[model:sonnet]` is `mid`, `impl-premium` is
`premium` (see [Upgrading to 3.0](upgrading-to-3.0.md#one-model-lane-vocabulary)).

| Flag | Effect |
| --- | --- |
| `--force-model <lane>` | every task on that lane, pinned; overrides markers and the allocation |
| `--escalate-to <lane>` | a stuck task retries on that lane instead of its fallback/chain; first attempts untouched |
| `--no-escalate` | one attempt per task for this run |
| `--model <lane>` | deprecated spelling of `--force-model`; prints a warning |

The same flags work on `dkify swarm run` and `dkify distributor run`.

## Escalation

A task that fails for a model reason can run again on a stronger model. This is the
retry policy `dkify distributor run` has always had, and both paths now run it from one
file, `templates/scaffold-distributor/src/dkd/retry_policy.py` (standard library only:
dkd imports it, and the engine loads the copy inside the dkify it is running).

```yaml
# .dk/config.yaml
execution:
  mode: headless
  escalate: 'on'          # on | off. init writes on; upgrade backfills off
  max_escalations: 1      # how many times one task may move up its chain
  escalation_chain:       # per task kind, cheap to premium, in lanes (the same as dkd's)
    setup: [fast, mid]
    code: [mid, premium]
    test: [fast, mid]
    refactor: [premium]
    docs: [docs, mid]
```

- **What escalates.** An attempt that ends `gate_failed`, `reviewer_rejected`,
  `model_error`, `timeout`, `stuck_loop` or `turn_halt`. Nothing else:
  `sandbox_violation`, `conflict`, `budget_halt`, `reviewer_unavailable`,
  `gate_unavailable`, `rejected` and the agent's own `deferred`/`blocked` keep their one
  attempt.
- **The first attempt is unchanged.** Escalation never changes the lane a task first
  runs on (see [Which model a task runs on](#which-model-a-task-runs-on)). The fallback
  and the chain are read only afterwards, to pick a retry. The task's kind is
  read the way dkd reads it (`[kind:]`, `[docs]`, `[intent:verify]`, the phase, the
  declared paths, the leading verb). A kind with no chain never escalates.
- **Where a retry goes: the fallback, then one rung up, never down.** A retry climbs from
  the first attempt's *effective* lane, recorded on its run as `model_alias`. A marker is
  the starting rung, not a pin, as in `dkify distributor run` (#407):
  - The row's `[fallback:<lane>]` comes first — written by `/dk-allocate` (into
    `tasks.routing.json`, or by hand on the row) — when it is above the lane that
    failed. A fallback that doesn't resolve stops escalation with the reason recorded.
    After it, the chain continues one rung at a time. The fallback is a retry lane, so
    it's used only where escalation is on: with `execution.escalate: off` (what `upgrade`
    writes into an existing project) the engine runs each task once and ignores it. dkd
    always escalates.
  - `--escalate-to <lane>` replaces the fallback and the chain: one retry, on that lane,
    and never below the first. It escalates even when `execution.escalate` is `off`.
  - An alias on the chain moves to the next entry.
  - An alias not on the chain moves to the lowest entry with a strictly higher
    `.dk/models.yaml` tier (`bulk` < `cheap` < `mid` < `premium`): a `code` row on `fast`
    climbs to `mid`. Ranks use the project's own tiers from `.dk/models.yaml`, with the
    shipped lane tiers as the fallback. dkd applies the same rule, from the same function
    (`retry_policy.retry_ladder`).
  - An alias with no known tier doesn't escalate. Neither does a run on the agent's
    default model with no marker on the row, which has no rung at all. Give the row a
    `[model:]` marker (or allocate it) if you want escalation.
  - Where tiers are known, a target must be strictly higher, so a chain written out of
    order can't step down. A run warns about a chain that descends or repeats an alias.
  - A retry never skips a rung: with `max_escalations: 1`, a `docs` task goes to `mid`,
    not `premium` — unless its `[fallback:]` says `premium`.
  - The target must resolve for the agent in `.dk/models.yaml`. When `.dk/routing.yaml`
    exists, it must also be one of routing's candidates for that agent. Otherwise
    there's no escalation, and the reason is recorded.
  - A retry that still can't be dispatched (a routing refusal, an unknown alias) is
    recorded on the failed attempt and never aborts the batch.
  - `--force-model` on the command line is an operator override: it pins the run, and no
    task in it escalates. `--no-escalate` gives one attempt per task. A `[model:]` marker
    on a row doesn't pin it. When routing doesn't list the marked row's next rung as a
    candidate, there's no escalation, and the reason is recorded.

  The chain names lanes, the same vocabulary as dkd's `escalation_chain` in
  `.dk/distributor.yaml`: each agent CLI resolves a lane through its column in
  `.dk/models.yaml`, and dkd through the `dkd` column.
- **How.** Whether an attempt will be retried is decided once, from its effective alias
  and target, and that one decision drives both the rollback and the retry.
  - A failed attempt is saved and rolled back (see [Saved attempts](#saved-attempts)).
  - A `reviewer_rejected` attempt is saved and rolled back only when a retry follows,
    including files it created, before the retry starts. Otherwise it's left in the
    tree for `recover`, as before.
  - The retry runs in the same worktree. Its input ends with **What went wrong on prior
    attempts**: the failed gate's output or the reviewer's blockers, the diff, and the
    ref the work was kept at.
  - Each attempt is its own ledger record. The earlier one is copied into the main
    ledger, with `superseded_by` naming the later one, before a backoff or the next
    attempt starts, so a Ctrl-C leaves a consistent ledger.
  - The last attempt is the task's latest record. That's what `implement status`,
    resume and `--keep-going` read, and its `result.escalation` lists the aliases tried
    and why escalation stopped.
  - Refs of superseded attempts stay until #333 cleans them up.
- **When it stops early.**
  - **An interrupt:** no new attempt starts once a stop begins (#349). The stop is
    checked right before every retry, after the rollback and after any backoff. A retry
    a stop prevented is recorded as `interrupted`, so a plain re-run resumes the task.
  - **An environment failure** no model can fix, recognised from a normalised error
    signature. These stop, and a blocker in `blockers.md` says why. There are two
    sources:
    - *From a failed gate,* only these named signatures:
      - a missing module that is dkify or dkd, or a tool the project's gates invoke
        (`pytest`, `mypy`, `ruff`, …, read from the gate commands). It must appear as an
        exception line in a traceback or collection error, or as
        `python: No module named <tool>`;
      - a leaked or foreign interpreter: `SRE module mismatch`, lost platform
        libraries, or a traceback frame in a `site-packages` outside the project's
        checkout and venv;
      - `command not found` for a gate's own tool.

      Every other missing module escalates as usual. That covers the project's own code
      in any layout and a third-party import the task added. A `setup` task never gets
      the import rules.
    - *From the agent process's own `model_error`:* a missing credential. A 402/429
      quota refusal is different: it backs off for 60 seconds and retries the **same**
      model once, and a second refusal stops with a blocker.
    - Quota and credential words in gate or test output never count. When in doubt, the
      failure escalates as usual.
- **Cost.** Each retry is a full agent run, plus the reviewer if one is configured.
  `--budget` applies **per attempt**. A failing task runs at most `1 + max_escalations`
  attempts plus one quota retry: **three** with the default `max_escalations: 1`.
- **Turning it off.** `dkify config set execution.escalate off` gives one attempt per
  task, exactly as before. `max_escalations: 0` keeps only the quota retry and the
  environment blockers.

## Relationship to `dkify swarm`

`implement` is the single-task loop; [`swarm`](swarm.md) is the parallel, isolated-worktree
version. Same gates, same ledger, same dispatch — `swarm` additionally checks the graph
for safe concurrency. Small or conflict-prone list → `implement`; graph gives you safe
waves → `swarm`.
