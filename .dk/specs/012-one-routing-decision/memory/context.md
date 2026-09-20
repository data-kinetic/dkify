# Context — 012-one-routing-decision

**Opened:** 2026-09-19
**Repo:** dkify
**Grew out of:** [`.dk/plans/routing-consolidation-investigation.md`](../../../plans/routing-consolidation-investigation.md)
**Depends on:** [009-config-state-authority](../../009-config-state-authority/) Phase 5

## Why this exists

A task's model is decided three times.

```
dk-allocate    classify kind/complexity/risk against distributor.yaml >
               allocator.rules, first-match wins, write [model:alias] into
               tasks.md                                 (dkd/allocator.py, 242 LOC)
                     |
                     |  transport: markdown prose
                     v
dk-distribute  parse tasks.md -> task.model_marker      (dkd/tasks.py:21 _MODEL_RE)
               static = resolve(task, config, score_table)
                                                        (dkd/router.py:115 + score.py)
                     |
                     v
               if .dk/routing.yaml exists:
                   project_decision(..., task.model_marker,
                                    default_alias=static.alias)  -> overrides
                                                        (routing.py:328)
```

`dkd/router.py:247-264` is the whole story in fifteen lines: dkd resolves a static
route, then hands its own answer to the core router as a *default* and takes whatever
comes back. Three of those four steps exist because the one before it could not be
trusted to be the answer.

## A correction the investigation had to make first

An earlier reading called this "three routers with partial coupling". That was wrong,
and the correction changes what is worth consolidating.

There is **one decision function**. `routing.py:328 project_decision()` (`dk.routing.v1`)
has exactly three consumers — `pipeline/implement.py`, `runtime/invoke.py`, and
`dkd/router.py:258`. Core and the vendored distributor already share it.

`distributor.py` (1,136 LOC) does not import `routing.py` because **it does not route**.
Its docstring is explicit: "a thin Typer sub-app over the vendored `dkd` runtime…
forwards heavy operations to the bootstrapped venv's `dkd` binary." Its three
non-forwarding jobs are bootstrap-on-demand, price staleness, and `run --estimate`.
That is a control surface, and a reasonable one.

The evidence layer is shared too: `dkd/score.py:40` walks up for `.dk/dkify.sqlite`,
the same store core reads.

So the architecture is more coherent than a first pass suggests. What follows is the
part that is not.

## Verified (2026-09-19, `main` @ `fda4fff`)

### The marker is a decision stored in the definition file

`[model:alias]` in `tasks.md` is a **routing decision** living in the file that owns what
a task *is*. That is the authority split [009](../../009-config-state-authority/) exists to
fix, appearing in a second place.

Consequences already in the code:

- `_MODEL_RE` is duplicated byte-for-byte — `graph/build.py:31` and `dkd/tasks.py:21`.
  They cannot simply be merged: `templates/scaffold-distributor/pyproject.toml` does not
  declare dkify, and every dkify import inside dkd is deferred into a function body so
  the vendored runtime works standalone. A test now pins the two patterns together
  (`tests/test_catalogue.py`), which is containment, not a fix.
- `dkd/tasks.py:98` must raise "ambiguous routing — multiple `[model:...]` markers", a
  failure mode that exists only because the transport is prose.
- `dkd/tasks.py:88` strips backtick spans first, so a docstring containing a literal
  `[model:...]` is not read as routing.
- `allocator.py` must be idempotent and must never overwrite an existing marker, because
  the file is also hand-edited. A store row would not need that rule.

### Two rankers over one evidence store

| | Core | dkd |
|---|---|---|
| Rank candidates | `routing.py:169 select()` | `router.py:115 resolve()` + `_static_resolve()` |
| Build a leaderboard | `routing.py:270 _history()` | `score.py:73 build_table()` |
| Read evidence from | `.dk/dkify.sqlite` | `.dk/dkify.sqlite` (`score.py:40`) |
| Budget ceiling | `select(budget_usd=…)` | `budget.py` (142 LOC) |
| Escalation | promotion dict in `select()` | `escalation.py` (246 LOC) |

Same store, same question, two implementations. `resolve()` is the older one;
`project_decision()` postdates it, carries hashed evidence and a `shadow` default, and is
what core uses directly.

### A dotted command id survives inside the routing heuristic

```python
# routing.py:134
complex_work = high_risk or command in {"dk-plan", "dk-analyze", "dk-specify", "dk.review"} or len(paths) > 5
```

Three dashed catalog commands and one dotted internal pseudo-command in the same set.
`dk.review` is not in the command catalog — it is an internal marker, consistently dotted
across `pipeline/reviewer.py:204,232,244`, `agent/executor.py:97,99` and
`pipeline_adapter.py:30`.

It works today precisely because it is dotted *everywhere*. It is a latent trap: the
moment anything normalizes command ids on that path — which is what
[010](../../010-runtime-split/)'s A-INV proposes for the executor — `dk.review` stops
matching and every review is silently classified as not-complex.

**Do not rename it as a drive-by.** `pipeline/reviewer.py:232` compares
`run.command == "dk.review"` against persisted ledger rows, so a rename also changes how
historical runs read.

### The distributor carries its own venv

`.dk/distributor/.venv` (`distributor.py:85 venv_path`), with the runtime vendored into
`.dk/distributor/src`. Not a violation of a stated principle — the "one interpreter" rule
is written about *packs* — but it is a second interpreter and a vendored source copy
inside a project tree, and it is why `distributor.py` needs bootstrap-on-demand at all.

## Why this cannot start yet

Step 1 below is the same write-through mechanism [009](../../009-config-state-authority/)
Phase 5 builds for task execution state. Building it twice, once for ticks and once for
routing decisions, is the mistake this spec exists to avoid.
