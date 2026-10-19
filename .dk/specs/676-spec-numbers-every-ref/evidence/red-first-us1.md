# Red-first proof, US1 (T002)

Base f6212585 behaviour (unchanged code). `uv run pytest --runxfail tests/unit/test_feature_numbers.py`: 6 failed, 4 passed (the 3 #523 tests and the control). Assertion lines:

```
E       AssertionError: assert '001-mine' == '008-mine'
E       AssertionError: assert '001-mine' == '012-mine'
E       AssertionError: assert '001-mine' == '1001-mine'
E       AssertionError: assert '001-mine' == '010-mine'
E       assert 0 == 60
E       AssertionError: assert 'checked against branch names only' in ('feature 013-mine: .dk/specs/013-mine (no branch; recorded as the active feature)\n' + '')
FAILED tests/unit/test_feature_numbers.py::test_a_spec_on_a_remote_tracking_branch_without_a_number_is_counted
FAILED tests/unit/test_feature_numbers.py::test_a_spec_on_a_local_branch_is_counted
FAILED tests/unit/test_feature_numbers.py::test_a_spec_number_of_four_digits_counts
FAILED tests/unit/test_feature_numbers.py::test_a_held_live_tip_outside_every_branch_is_read
FAILED tests/unit/test_feature_numbers.py::test_thirty_branches_cost_a_fixed_number_of_git_calls
FAILED tests/unit/test_feature_numbers.py::test_unreadable_objects_are_warned
```

Each failing test carries `xfail(strict=True, reason="#704: red until T006")`; T006 removes the markers.
