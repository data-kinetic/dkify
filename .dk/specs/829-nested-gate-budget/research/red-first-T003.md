# Red-first record, T003 (FR-006)

Run on the worktree head before any change to `src/` (no `budget.snapshot`, `run_one` appends no budget block).

## Default run (xfail markers active)

`uv run --frozen pytest -p no:cacheprovider -q tests/unit/test_budget_snapshot.py`

Result: `xxx.`, no failures, no strict XPASS. 3 xfailed (the behaviour tests), 1 passed (the control
`test_a_failing_gate_logs_no_budget_block`, unmarked, green on main).

## With `--runxfail` (the real red)

Same command plus `--runxfail`: 3 failed, all `AssertionError` (none `AttributeError`):

| Test | Failing assertion |
|---|---|
| `test_snapshot_lists_holders_and_waiters` | `budget.snapshot does not exist yet` (`hasattr` is False) |
| `test_snapshot_of_an_unreadable_directory_is_one_line` | `budget.snapshot does not exist yet` |
| `test_a_timed_out_gate_logs_the_budget` | the gate really times out (`outcome == "timeout"` holds, one slot kept by a protocol holder); the log after `TIMEOUT after 1s` is empty, so `pid N (T9 vitest)` is not in it |

## Notes

- The two snapshot tests would fail with `AttributeError` without their `hasattr` asserts; the asserts keep `raises=AssertionError` true.
- The third test is red for the real reason (no block in the log), not because the gate did not time out.
- Markers carry `reason="red until T005: ..."`; T005 removes them.
