# Red-first record, T002 (FR-001 to FR-005)

Run on the worktree head before any change to `src/` (no `_parents`, `_ancestor` or ancestor reuse in `budget.py`).

## Default run (xfail markers active)

`uv run --frozen pytest -p no:cacheprovider -q tests/unit/test_budget.py tests/acceptance/test_gate_budget.py`

Result: `....................xxxxxxxx......x`, no failures, no strict XPASS. 8 xfailed in `tests/unit/test_budget.py`, 1 xfailed in `tests/acceptance/test_gate_budget.py`; every older test passes (controls `test_a_stale_slot_pid_never_bypasses_the_budget` and `test_a_nested_gate_runs_inside_its_live_holders_grant` unchanged and green).

## With `--runxfail` (the real red)

Same command plus `--runxfail`: 9 failed, all `AssertionError` (none `AttributeError`, `TypeError` or an uncaught `TimeoutError`):

| Test | Failing assertion |
|---|---|
| `test_a_nested_gate_inside_a_live_ancestors_grant_never_queues` | "queued instead of running inside the ancestor's grant: no slot in the machine's gate budget (1) within 2s; held by pid N (T9 vitest)" (the `TimeoutError` of #785, chained) |
| `test_an_ancestor_grant_caps_workers[None-1, x-1, 0-1, 3-2]` (4) | same queued-instead-of-granted `AssertionError` |
| `test_the_parent_map_knows_this_process` | `budget._parents does not exist yet` |
| `test_unknown_parents_wait` | `budget._parents does not exist yet` |
| `test_the_common_path_never_lists_processes` | `budget._ancestor does not exist yet` |
| `test_a_dkify_run_inside_a_gate_with_another_home_runs_inside_that_gates_grant` | outer `gates: pass` assertion fails: the inner dkify queues behind the other home's holder and the outer gate fails |

The `TimeoutError` is converted to `AssertionError` in the helper `_grant_of_ancestor`, so `raises=AssertionError` holds for the queueing red.

## Notes

- `test_unknown_parents_wait` and the common-path test would pass for the wrong reason on main without their `hasattr` asserts; the asserts keep them red until T004.
- Markers carry `reason="red until T004: ..."`; T004 removes them.
