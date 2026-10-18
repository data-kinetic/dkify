# Red-first proof, US2 (T003)

Unchanged code. `uv run pytest --runxfail tests/unit/test_feature_numbers_unfetched.py`: 3 failed (marked), 2 passed (the unmarked controls). Assertion lines:

```
E       AssertionError: assert 0 == 1
E       assert (0 == 1)
E       AssertionError: assert ('git fetch origin' in '---\nname: dk-specify\ndescription: Write a feature specification (what and why, not how) from a brief or a descripti...s: <n>   Open questions: 
FAILED tests/unit/test_feature_numbers_unfetched.py::test_an_unfetched_head_is_named
FAILED tests/unit/test_feature_numbers_unfetched.py::test_the_unfetched_warning_carries_the_names_in_json
FAILED tests/unit/test_feature_numbers_unfetched.py::test_dk_specify_fetches_before_feature_new
```

The two warning tests are marked until T007, the guidance test until T008.
