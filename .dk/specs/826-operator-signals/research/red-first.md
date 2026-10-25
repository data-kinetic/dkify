## T003: stage-status tests, red run

Command: `uv run --frozen pytest -rx tests/unit/test_stage.py tests/acceptance/test_tasks_graph_stage.py -q`

Result: the six new tests XFAIL (strict); every existing test in both files passes; no XPASS.

```
..............xx..........xxxx                                           [100%]
=========================== short test summary info ============================
XFAIL tests/unit/test_stage.py::test_due_lines_open_done_and_unreadable - red until T004: stage.due_items does not exist
XFAIL tests/unit/test_stage.py::test_due_items_are_sorted_and_marked_overdue_against_now - red until T004: stage.due_items does not exist
XFAIL tests/acceptance/test_tasks_graph_stage.py::test_stage_status_lists_due_items_and_stale_signals - red until T004: stage status has no due, build_plan_missing or unstaged
XFAIL tests/acceptance/test_tasks_graph_stage.py::test_a_range_in_the_build_plan_names_every_id_in_it - red until T004: stage status has no due, build_plan_missing or unstaged
XFAIL tests/acceptance/test_tasks_graph_stage.py::test_stage_status_signals_change_no_exit_code_and_stay_before_the_result - red until T004: stage status has no due, build_plan_missing or unstaged
XFAIL tests/acceptance/test_tasks_graph_stage.py::test_stage_status_without_notes_or_plan_is_unchanged - red until T004: stage status has no due, build_plan_missing or unstaged
```
