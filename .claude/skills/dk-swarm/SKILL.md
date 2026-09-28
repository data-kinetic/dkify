---
name: "dk-swarm"
description: "Run a feature's tasks in parallel across isolated git worktrees, in waves the dependency graph proves are safe, then merge them back. Stashes your working tree rather than committing it."
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's
principles: **simple, complete, senior**.

## Overview

You are an **operator**. `dkify swarm` plans the waves, creates the worktrees, dispatches
the workers, merges the results and restores your working tree. You choose the scope, read
what it reports, and decide what to do about a conflict.

**Five things this command used to do by hand, and no longer does:**

| was | now |
|---|---|
| found schema tasks by grepping descriptions for the word "schema" | `dkify graph waves` |
| read the rest of its ordering out of a prose paragraph | the same |
| capped at 2 workers, because the file-overlap check was a guess | the graph makes the check sound; the cap is configuration |
| grepped `SWARM_RESULT:` out of `/tmp/swarm-*.log` | each worker writes a ledger record |
| **force-committed your uncommitted work without asking** | a named, recoverable stash |

## Process

1. **Look at the plan first. It spends nothing.**

   ```bash
   dkify graph build
   dkify swarm plan                     # add --feature F, --max-workers N
   ```

   If the graph refuses — a cycle, or a stale graph — STOP and report it. A wave plan
   built from a task list that contradicts itself is confidently wrong.

   If `dkify graph build` reported `GRAPH-SPARSE`, say so: most rows declare neither a
   file nor a dependency, so the ordering is largely unconstrained. Offer to add
   `[needs:]` markers and backtick paths before running anything in parallel.

2. **Run it.**

   ```bash
   dkify swarm run --agent claude --max-workers 4
   ```

   Your uncommitted work is stashed under a named message and restored at the end. If the
   process dies before restoring, the stash is still in `git stash list` — tell the user
   the message to look for.

3. **Read the wave table.** Each row is a real run with a ledger id. With
   `execution.escalate: on`, a lane whose task failed for a model reason has already
   retried it inside its own worktree — on the row's `[fallback:<lane>]` first, then one
   rung up `execution.escalation_chain.<kind>`, never down (see `/dk-implement`); the row
   is the last attempt, and the attempts it superseded are in the ledger with
   `superseded_by`. Lanes escalate independently. A row's `[model:<lane>]` marker is its
   first model and starting rung, not a pin. `--force-model <lane>` pins the whole run
   (it overrides the allocation); `--escalate-to <lane>` and `--no-escalate` change only
   the retries. `--model` is the deprecated spelling of `--force-model`.

4. **On a conflict**, the merge is aborted and the paths are named. Nothing is
   auto-resolved. Decide with the user: re-run the losing task sequentially with
   `dkify implement run --task <id>`, or resolve by hand and merge the branch yourself.
   The branches are kept — they are named `dkify/wt/<run_id>-<task>`.

## Stage awareness

If `FEATURE_DIR/stage-status.md` exists, scope the run to the current stage:

```bash
dkify swarm plan --stage
dkify swarm run --agent claude --stage
```

Tasks outside the current stage are out of scope, and `⏸` deferred rows are skipped —
both read from the file by `dkify` rather than by you.

When the wave table is clean, hand back to `/dk-stage close` to record the exit gate and
the cumulative production state.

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

- **Never compute waves yourself.** `[P]` is a claim by whoever wrote the row; two `[P]`
  tasks writing one file corrupt each other in parallel worktrees. The graph checks that,
  and a keyword scan cannot.
- **Never commit the user's working tree to get a clean start.** That is what the stash is
  for, and the old instruction — "Do NOT ask the user — just commit automatically" — was a
  destructive act on work nobody agreed to lose.
- **Never resolve a merge conflict by combining both sides.** Two concurrent edits to one
  file, merged unreviewed, is how a swarm produces code neither worker would have written.
- **Never raise `--max-workers` past what the graph allows.** It already caps each wave;
  the flag only lowers it further.

## Output

The wave table, the run id, and — if anything conflicted — the paths and the branches
still holding that work.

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
