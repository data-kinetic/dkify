# Quickstart — 009-config-state-authority

## The two sentences

`.dk` has sixteen config files and no layer that knows what a value *is*, so a
command rename broke a pipeline and both validators passed clean. Task state
lives in committed markdown, run state lives in git-ignored SQLite, and the join
between them is a batch reprojection with two call sites.

## Reproduce the config defect in five minutes

```sh
# in any dkify project on >= 2.5.0
sed -i'' -e 's/^  - command: dk-/  - command: dk./' .dk/pipelines/auto.yaml
dkify check     # 120/120 checks passed — all good!
dkify doctor    # 0 to fix, 0 to look at
```

`pipeline/auto.py:149` took that value raw; `:358` then hands specify
`feature or ""` instead of your brief. Nothing reports it.

## Reproduce the state defect

```sh
# tick a task by hand
sed -i'' -e 's/- \[ \] T014/- [x] T014/' .dk/specs/<feature>/tasks.md
dkify implement status   # still counts T014 pending until you run:
dkify store ingest       # the only thing that calls ingest_work()
```

## Read in this order

1. [memory/context.md](memory/context.md) — why, and the measurements
2. [memory/decisions.md](memory/decisions.md) — D101-D112, locked
3. [spec.md](spec.md) — scenarios and requirements
4. [data-model.md](data-model.md) — the registry and the authority split
5. [plan.md](plan.md) — seven phases with gates
6. [research.md](research.md) — full evidence, with line numbers

## The one decision to understand

**D106.** The authority is split by *kind*, not by store. `tasks.md` owns what a
task **is**; SQLite owns what **happened** to it. The checkbox stays in the
committed file — a human reading a diff needs it — but it is rendered from
`work_items`, not read as truth. A hand tick is an input event, recorded as an
audited operator verdict, never silently adopted and never silently overwritten.
