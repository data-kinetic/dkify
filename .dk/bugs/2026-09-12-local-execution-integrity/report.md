# Local execution ownership and installation drift [NOLOG]

A live DK-ops deferred task commit included a tracked `.dk/config.yaml` telemetry preference changed before dispatch. `implement_task` captured only preexisting untracked paths; `diff HEAD`, unscoped done commits, and a blanket tracked reset treated prior user changes as task-owned. Diff inspection itself reset staging. Separately, detached export invoked bare `dkify`, selecting an older PATH installation and leaving deliveries pending.

Plan: snapshot dirty tracked working/index state; exclude unchanged prior work from attribution, commits and rollback; refuse overlapping edits without discarding anything; test actual Git outcomes and index preservation. Launch detached flush through the current Python installation and exercise a real CLI child with a hostile PATH.
