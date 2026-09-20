# 012 — One Routing Decision

A task's model is decided three times, with markdown as the transport between the
first two.

**Start:** [memory/context.md](memory/context.md)

Decisions: [memory/decisions.md](memory/decisions.md) (D401–D409).

**Unblocked** 2026-09-20. The block was [009-config-state-authority](../009-config-state-authority/)
Phase 5, which merged in [#209](https://github.com/data-kinetic/dkify/pull/209). D403 is the same
write-through mechanism, and building it twice was the mistake this spec exists to avoid — so the
mechanism D403 needs now EXISTS and is not to be rebuilt: `record_transition`, `detect_drift` and
`reconcile_task` in `src/dkify/store/work.py`. D407's sequencing is satisfied, not withdrawn.

There is no `tasks.md` here yet; `/dk-tasks` is the next step.

> Grew out of [`.dk/plans/routing-consolidation-investigation.md`](../../plans/routing-consolidation-investigation.md),
> which corrected an earlier, wrong reading of this code as "three routers". There is
> one decision function with three consumers. What needs consolidating is narrower, and
> named in D403/D404.
