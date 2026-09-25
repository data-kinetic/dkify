---
name: dk-implement
summary: "Execute the feature's pending tasks, each behind verification gates — work that fails its gates is rolled back rather than left in the tree with a tick beside it."
profiles: [minimal, dev, full]
stage: implement
headless: true
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's
principles: **simple, complete, senior**. Respect every tag in `.dk/memory/tags.md` while
you write, and annotate new files and tests with the tags that govern them.

## Overview

You are an **implementer**. `dkify implement` runs the cycle around you: it takes the
tree's sha before you start, runs the project's gates after, and commits or rolls back on
the answer. Your job is the work inside one task.

**The gate half is new.** This command's verification used to be "after implementing a
logical group of tasks, run available validation: linting (if configured), type checking
(if configured), tests (if configured)" — with no consequence attached either way. A task
that broke the build was left in the tree with `[x]` beside it in `tasks.md`.

## Process

1. Establish which feature and which task. The user input is `<feature> <task_id>` when
   dkify dispatched you; otherwise run `.dk/scripts/bash/check-prerequisites.sh --json
   --require-tasks --include-tasks`.

2. Read, in this order: the task row in `tasks.md`, the acceptance criteria for it in
   `spec.md`, and the technical approach in `plan.md`. Then
   `FEATURE_DIR/memory/context.md` and `blockers.md` for what earlier tasks learned.

3. Before touching a shared file, ask what else depends on it:

   ```bash
   dkify graph blast-radius <path>
   ```

4. Implement **that one task**. Not the next one, not a tidy-up you noticed on the way —
   the gates and the commit are scoped to this task, and work that belongs to another
   task lands in the wrong record.

5. Do not commit. `dkify implement` commits on green, with the run id in the trailer, and
   rolls back on red.

6. If you are blocked, say so and stop. Write the blocker to
   `FEATURE_DIR/memory/blockers.md`:

   ```markdown
   ## B00X — <title> (<date>)
   **Workaround**: <what you did, or none>
   **Status**: Active
   **Affects**: <task ids>
   ```

   A task that reports `blocked` with a reason is more useful than one that reports
   `done` with half the work missing.

## Stage awareness

If `FEATURE_DIR/stage-status.md` exists, `/dk-stage` has already chunked this feature into
PR-sized stages with entry and exit gates. Scope to the current one:

```bash
dkify implement run --stage          # only the current stage's tasks
```

The stage's task range and its `⏸` deferred rows are read from the file by
`dkify`, not by you. `templates/scripts/read-stage-status.sh` was written to
emit that as JSON precisely so a model would not have to parse markdown line by line —
and until v1.0 nothing called it, so every consumer parsed it by eye anyway.

**Never re-mark a deferred (`⏸`) task as pending.** A deferral carries a reason and a
natural reschedule; overwriting it loses both.

When the stage's tasks are done, hand back:

```
/dk-stage close      # the exit gate, the cumulative production state row, any new decisions
```

## Running it

```bash
dkify implement run                      # every pending task in the current feature
dkify implement run --task T012          # one
dkify implement run --keep-going         # do not stop at the first failure; a task whose
                                         # [needs:] did not land is not launched (dependency_unmet)
dkify implement status                   # what is pending, and recent attempts
```

Gates come from `.dk/gates.yaml`. A project with no gates is told so — tasks will be
committed unverified, which is worth knowing before it happens rather than after.

If your input ends with **What went wrong on prior attempts**, this is an escalated retry
(`execution.escalate`): fix what it names. The earlier attempt was rolled back.
A row's `[model:<lane>]` is its first lane, not a pin; a retry tries its
`[fallback:<lane>]`, then one rung up the chain. Only `--force-model <lane>` pins a run.

## Interactive mode

`.dk/config.yaml`:

```yaml
execution:
  mode: interactive        # headless (default) | interactive
```

Check it before you dispatch anything:

```bash
dkify config get execution.mode
```

**`headless`** — unchanged. `dkify implement run` spawns the configured agent CLI per task.
The only transport that works in an ARC pod, for a non-Claude agent, or unattended.

**`interactive`** — YOU do the work, in this session, and dkify gates and records it. The
subprocess is the thing being removed, not the verification. Per task:

```bash
dkify implement next        # opens the next pending task in the current stage
#   ... write the code yourself, HERE, and leave it UNCOMMITTED ...
dkify implement verify      # gates -> commit-on-green | rollback-on-red
```

Neither needs an id: `next` picks the task, `verify` resolves the one open run. Name them
explicitly with `--task` / `--run` only when you mean a specific one.

`next` refuses to open a second task while one is open — two open snapshots mean two
pre-states and no way to tell which one a rollback should restore. If a run will never be
verified (you changed your mind, the session died, `begin` was called twice and the first id
was lost), close it with:

```bash
dkify implement abandon     # leaves the working tree ALONE — inspect or discard it yourself
```

`implement run` is the HEADLESS transport and refuses in interactive mode, naming these
instead. `--headless` forces it, for an unattended batch or a non-Claude agent.

For a wave the graph proved independent, open each task, dispatch your own parallel
subagents to do the work, then verify each one. The worktree isolation `/dk-swarm` provides
is still required whenever two tasks touch one file — the graph says which.

**`begin` must come first, and the reason is not ceremony.** It snapshots the tree *before
you write anything*. `implement_task` protects pre-existing untracked files from the scoped
rollback, because after the fact nothing distinguishes a file a task wrote from one that had
sat there for a year. Work you did before calling dkify looks exactly like that — so a failed
gate would report red and leave your work in the tree. Snapshot first, and rollback can tell
the difference.

Every guarantee is the headless one: same gates, same rollback limits, same commit trailer,
same tasks.md tick, same ledger row. Interactive additionally appends one JSON line per
finished task to `.dk/specs/<feature>/runs.jsonl`, so the record of what ran sits beside the
spec, in git, where it diffs and shows up in a PR — rather than only inside sqlite.

## Choosing the executor — ask, do not guess

```bash
dkify implement advise            # per wave: swarm | implement | interactive, with the reason
dkify implement advise --unattended   # no session to occupy
```

Deterministic rules, each stating its reason, calibrated from THIS project's observed task
durations rather than a constant. Nothing in it calls a model. The rules:

| wave shape | executor | why |
|---|---|---|
| one task | `implement` | a worktree, a branch and a merge commit to run one task is overhead with no parallelism to recover it |
| wide, serial cost < parallel cost, a session is present | `interactive` | the caller already holds the context a cold worker would re-read |
| wide, otherwise | `swarm` | the graph proved the tasks independent; use it |

**A wave never contains a file conflict.** `Graph.waves()` splits on exactly that, so any wave
the planner emits is safe to run in parallel. Conflicts are why a wave is *narrow* — the
colliding task was pushed to a later wave — which shows up as width, not as a separate case.

**The estimate is a median, not a promise.** It says which side of the crossover a wave sits
on, and says whether its numbers were measured or assumed. If a recommendation surprises you,
read the `because` column before overriding it — and override it freely; this is advice, and
an oracle that cannot be argued with is one people route around.

## Rules

- **One task per run.** The gates, the commit and the ledger record are all scoped to it.
- **Never mark a task done yourself.** `tasks.md` is reconciled from the ledger; ticking
  a box by hand makes the two disagree, and the ledger is the one that gets read.
- **Never commit.** The engine does, on green.
- **Never disable a gate to get a task through.** A gate that gets switched off to land
  work is not a gate. Report it and let a human decide.

## When you stop before the gates

- **Deferred/blocked with a code half written is not lost work.** If you completed part
  of the task and the rest is externally gated (live verify, credential, human), report
  [`deferred`] with the blockers in your result — the engine commits the real diff (no
  tick, no gates) and records the sha against your deferred row. Say clearly what is done
  and what is blocking the rest.
- **A code task that reports `done` must have touched a real file.** `done` with changes
  only to `tasks.md`/`memory/` is rejected by the engine before anything is recorded.
  Documentation-only rows carry `[kind:docs]` (or the older `[docs]`) in `tasks.md`; if yours does not,
  touch the file the task names.
- **Interrupted batches resume.** If the run is stopped between tasks, re-running the
  same command skips tasks whose latest ledger record is `done`, `deferred` or `blocked`,
  tick or no tick. A deferred task comes back only when the operator runs
  `dkify implement run --task <id> --rerun`, or discards its retained work with
  `dkify implement recover <run_id> --discard <id>`.

## Output

The task id, what changed, and either the commit or the gate that stopped it.

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```
