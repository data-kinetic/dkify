# Red-first records

## T002: the control (green on `f6212585`, by design)

`uv run pytest -v -p no:xdist tests/acceptance/test_merged_head_gates.py` on unchanged code: 6 passed.
`test_no_false_alarms[...]` for six shapes, each ending with no `NOT VERIFIED` in `dkify tasks` and `merged_head` absent from `dkify --json tasks`:
`spec_only`, `main_advanced`, `sibling_merge`, `lane_merge`, `fast_forwarded`, `amended`. No `xfail` marker: it passes before and after the feature (FR-007, SC-003).

## T003: unit tests, red until T004

Unchanged `gates.py` (`f6212585`). `uv run pytest -rx --runxfail tests/unit/test_gates.py -p no:xdist`: the 7 new tests fail, each with `AttributeError` (the marker pins `raises=AttributeError`, so a typo or an import error is not mistaken for red); the 23 existing tests pass:

```
E       AttributeError: module 'dkify.gates' has no attribute 'record_full'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
FAILED tests/unit/test_gates.py::test_record_full_appends_one_line_per_run - ...
FAILED tests/unit/test_gates.py::test_merged_head_rule_table - AttributeError...
FAILED tests/unit/test_gates.py::test_merged_head_other_shapes_of_history - A...
FAILED tests/unit/test_gates.py::test_merged_head_fast_forward_and_a_branch_inside_main
FAILED tests/unit/test_gates.py::test_merged_head_red_run_is_named_and_the_newest_decides
FAILED tests/unit/test_gates.py::test_merged_head_ignores_a_red_swarm_run_and_undecisive_runs
FAILED tests/unit/test_gates.py::test_merged_head_without_a_default_branch_or_a_merge_base_or_runs
```
