# 012 — One Routing Decision

A task's model is decided three times, with markdown as the transport between the
first two.

**Start:** [memory/context.md](memory/context.md)

Decisions: [memory/decisions.md](memory/decisions.md) (D401–D409).

**Blocked on** [009-config-state-authority](../009-config-state-authority/) Phase 5.
D403 is the same write-through mechanism; building it twice is the mistake this spec
exists to avoid.

> Grew out of [`.dk/plans/routing-consolidation-investigation.md`](../../plans/routing-consolidation-investigation.md),
> which corrected an earlier, wrong reading of this code as "three routers". There is
> one decision function with three consumers. What needs consolidating is narrower, and
> named in D403/D404.
