# Local proof (T007), 2026-10-25, head after T006

- Gates: `dkify task verify T007` runs the project's gates on this head through the verify-slot wrapper; rows T001-T006 passed the same gates. T004's first verify was red on `test_a_task_with_no_slot_is_env_failed_and_keeps_its_work`: the test's repository inherited the real gate's `DK_GATE_SLOT_PID`, which is now an ancestor's grant, so the verify under test ran instead of timing out. The test now removes that variable from its repository's environment (tests/acceptance/test_gate_budget.py); the second verify was green.
- Core lines: 18436 non-blank Python lines in `src/dkify` (18,397 on f87126ed): delta +39 (T004 +23, T005 +16) against the estimate +24. The estimate was low: the ancestor walk and the parent map (`_parents`, `_ancestor`) took +23 alone. CORE_LINES 20,000 unchanged.
- `git diff f87126ed -- src/dkify/doctor.py src/dkify/config.py`: empty.
- `research/repro_785.py` copied to `tests/unit/test_repro_785.py`, run, deleted by name: .                                                                        [100%] (before: `TimeoutError`).
