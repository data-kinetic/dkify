# Fixture: the intents folder of 2026-11-04 in miniature

`tree/` is a project as the hub stood on 2026-11-04 at `89f6fb3` (the table in `.dk/intents/023-intent-lifecycle.md`
§ Current state): the thirteen intent files are byte copies of the real ones with `status:` and `features:` set to that
day's values; the feature folders are stubs with that day's tick counts (`tasks.md` rows, held rows with their
reasons, `stage-status.md` where the real feature had one, one active blocker under 001); `_attic/roadmap.md` and
`common/parked-items.md` are copies. `onref/023-intent-lifecycle/` is committed by the test builder on a branch of
that name only, so a `main` checkout sees it through the refs, as the allocator does. `test_intent_sweep.build()`
turns the tree into a git repository with `main` as the fake default branch.
