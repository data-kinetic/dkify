# Red-first proof, #704 Done-when (T005)

Unchanged code, through the binary with --json. `uv run pytest --runxfail tests/acceptance/test_feature_numbers_refs.py`: 2 failed (Done-when 1 marked until T006, Done-when 2 until T007). Assertion lines:

```
E       AssertionError: assert '001-mine' == '008-mine'
E       assert (0 == 1)
FAILED tests/acceptance/test_feature_numbers_refs.py::test_done_when_one_topic_x_holding_007_picks_008
FAILED tests/acceptance/test_feature_numbers_refs.py::test_done_when_two_an_unfetched_head_is_named
```
