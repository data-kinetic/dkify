# Red-first record: T003 (amend and merge tests)

File: `tests/acceptance/test_swarm.py` (appended section "#787 / #873"). Thirteen xfail cases (eight test functions; `test_amend_refuses` has six parameters) share one marker,
`RED_T006 = xfail(strict=True, raises=AssertionError, reason="red until T006: ...")`. Every one reaches its failing point through an
assertion (`repo.dk(..., expect=0)` asserts the exit code; the refusal test asserts the message before the exit code), so the red is an
AssertionError and never an AttributeError, KeyError or IndexError. The unmarked control `test_lane_edits_to_other_rows_are_still_dropped`
passes on main as written.

## Run 1: marked (as committed)

`uv run --frozen pytest tests/acceptance/test_swarm.py -q -p no:cacheprovider`

    ...........................xxxxxxxxxxxxx.   (27 passed incl. the control, 13 xfailed, 0 unexpected passes)

## Run 2: `--runxfail`

All 13 FAILED with AssertionError, nothing else:
- `test_amend_extends_the_lane_row_the_run_and_the_record`, `test_amend_of_a_declared_path_changes_nothing`,
  `test_an_amendment_after_the_lane_finished_still_lands`, `test_an_amended_declaration_and_a_lead_tasks_edit_both_survive_the_merge`,
  `test_both_sides_changed_the_row_keeps_the_target_and_applies_amendments`: `repo.dk("swarm", "amend", ...)` asserts exit 0 but gets 2
  (`invalid choice: 'amend'`).
- `test_amend_refuses[unknown-task|aborted-run|removed-worktree|absolute-path|dotdot-path|overlap]`: the message names no cause (argparse usage).
- `test_a_lane_own_row_edit_is_adopted_when_the_lead_left_it_alone`: the merged T001 row lacks `tests/test_a.py` (main drops the lane's edit).
- `test_prepare_writes_and_merge_and_abort_clear_the_active_record`: `.dk/runs/swarm-active.json` is absent after prepare.

An earlier draft of the `dotdot-path` case passed by accident (argparse's usage text contains `..`); it now also requires the message to
echo `../x`.

## Notes

- `test_amend_refuses` accepts any of a few cause words per case (the contract fixes exit 2 and "names the cause", not the wording);
  the overlap case requires both `b.py` and `T002`.
- Not checked: no reference implementation was built, so satisfiability is argued from the contracts, not run (T006 is the proof).
