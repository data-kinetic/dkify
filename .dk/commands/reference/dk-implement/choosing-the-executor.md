# `/dk-implement` — choosing the executor

Ask, do not guess. Read this when deciding between `implement`, `swarm` and interactive for a wave.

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
