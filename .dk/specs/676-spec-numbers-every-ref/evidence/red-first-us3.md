# Red-first proof, US3 (T004)

Unchanged code. `uv run pytest --runxfail tests/unit/test_feature_numbers_worktrees.py`: 1 failed (marked until T009), 1 passed (control). Assertion lines:

```
E       AssertionError: assert '001-mine' == '021-mine'
FAILED tests/unit/test_feature_numbers_worktrees.py::test_an_uncommitted_spec_in_another_worktree_is_counted
```
