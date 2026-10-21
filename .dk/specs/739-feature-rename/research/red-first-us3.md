# Red-first run: US3 records tests (T004)

Command, against the merged head of 678-merged-head-gates plus T001 to T003 (`src/` unchanged):

```
uv run --frozen pytest -rx tests/acceptance/test_feature_rename_records.py
uv run --frozen pytest --runxfail tests/acceptance/test_feature_rename_records.py
```

Result: 4 xfailed. Each carries `xfail(strict=True, raises=AssertionError, reason="red until T008: …")`.

With `--runxfail`, each of the four fails at its first `feature rename` call, with the same `AssertionError`: `dkify feature rename 003-x 004-x -> 2`, argparse `invalid choice: 'rename' (choose from 'new', 'use', 'show')`. Everything before that call passes, so the setup is sound: a verified T001, a red T002 (attempt 1), a planted `blocked` attempt for T003 that holds it (`states()["T003"] == "held"` is asserted before the rename), a planted foreign feature's attempt, a planted full-gates run, a `merged` manifest and an `unverified` manifest.

The four tests: `test_done_when_task_verify_works_under_the_new_name`, `test_records_follow_and_others_stay`, `test_merged_head_and_unverified_swarm_flags_follow` and `test_a_second_checkout_moves_only_its_records`. T007 adds the command without the records, so these stay red until T008 carries them over.
