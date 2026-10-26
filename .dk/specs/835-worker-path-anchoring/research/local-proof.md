# Local proof (T006), 2026-10-26, head 1f5fea50 (T001-T005 landed)

- Gates: `dkify task verify T006` runs the project's gate on this head through the verify-slot wrapper; its result is this row's commit. Rows T001-T005 passed the same gate.
- Core lines: 18554 non-blank Python lines in `src/dkify` against #910's head 18,534: delta +20 (T003 +2, T004 +18) against the estimate +12. T004's warning helper, its status call and the message wrapping took more than planned. `CORE_LINES` 20,000 unchanged.
- `git diff 4feedc43 -- src/dkify/doctor.py src/dkify/config.py`: empty.
- Reproduction: `tests/unit/test_worker_paths.py` (7 tests) copied into a scratch extract of #910's head 4feedc43 and run with that extract's own environment: the 4 behaviour tests fail (block message lacks the worker path and the relative-path rule; no leak warning; brief and skill texts lack the rule) and the 3 controls pass. On this branch all 7 pass. The scratch extract was deleted afterwards.
- By hand: the T003 worker built a prepared wave in a scratch repo, sent the hook a relative-path Edit payload with the lead cwd, and read the message: it named `<root>/.dk/runs/<run>/worktrees/T001/a.py` exactly as `swarm.prepare` records the lane's worktree.
