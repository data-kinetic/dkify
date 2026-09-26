# Task 5C implementation [NOLOG]

Authorized by the hygiene-batch controller and task-5c-brief.md.

1. Trace all planned and late writers; add RED regressions for unknown seed provenance, merge contributions, tombstones and inventory.
2. Centralize safe recording, complete core ownership inventory, and route remaining output through planned operations.
3. Run scoped scaffold/upgrade/pack/doctor tests; inspect intended snapshot diffs and record RED/GREEN evidence and limitations in task-5c-report.md.

## Review fix round 1 (4037f0e)

1. Reproduce invalid Claude settings and ignored init/pack refusal outcomes at CLI boundaries.
2. Refuse invalid settings, invalidate rejected merge provenance only on apply, and fail incomplete setup after saving successful write receipts; provide repair/retry diagnostics.
3. Run scoped refusal/preservation tests and ordinary init/upgrade/doctor golden comparison; append evidence to task report.
