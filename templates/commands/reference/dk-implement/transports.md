# `/dk-implement` — transports, and choosing between them

`dkify implement` can execute a task list three ways. They differ in WHERE the model runs,
not in what is verified: the gates, the scoped rollback, the commit trailer, the tasks.md tick
and the ledger row are identical on all three.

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
dkify implement begin --task T012        # snapshot + open the ledger run; prints <run_id>
#   ... write the code yourself, HERE, and leave it UNCOMMITTED ...
dkify implement verify --run <run_id>    # gates -> commit-on-green | rollback-on-red
```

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
