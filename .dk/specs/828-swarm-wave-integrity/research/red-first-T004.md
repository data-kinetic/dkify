# Red-first record: T004 (guard tests)

Files: `tests/unit/test_wave_guard.py` (new), `tests/acceptance/test_hooks.py` (`test_plan_gate_p95_latency_with_an_active_wave`).
Sixteen xfail cases (eleven functions; `test_a_lead_edit_to_a_lane_file_is_blocked` has five agents, `test_after_merge_or_abort_nothing_is_blocked`
two) share `RED_T007 = xfail(strict=True, raises=AssertionError, reason="red until T007: ...")`. The latency test is an unmarked control.

Every pass-through test (`lane_worktree_edits_pass`, `undeclared_path_passes`, `another_branch_passes`, `after_merge_or_abort...`,
`plan_gate_off...`) first asserts the guard is live (a lane file is blocked, exit 2 naming T001). Without that step they would pass on main
vacuously, and strict xfail would fail the gate. `test_a_stale_entry_is_dropped` and `test_two_runs_are_guarded_independently` first assert
the record holds the run(s). The amend-using test (`test_an_amended_path_is_guarded`) also depends on T006's `swarm amend`.

## Run 1: marked (as committed)

`uv run --frozen pytest tests/unit/test_wave_guard.py tests/acceptance/test_hooks.py -k "wave_guard or active_wave or p95_latency" -q -rx`

    unit file: xxxxxxxxxxxxxxxx   (16 xfailed, 0 unexpected passes)
    test_hooks.py -k p95_latency: ...   (3 passed incl. the new control)

## Run 2: `--runxfail`

`uv run --frozen pytest tests/unit/test_wave_guard.py --runxfail -n 4`: all 16 FAILED with AssertionError, nothing else:
- 14 at the guard precondition or the block assertion: `assert 0 == 2` (hook exit 0, silent, on main).
- `test_an_amended_path_is_guarded`: `repo.dk("swarm","amend",...)` expect=0 gets 2 (`invalid choice: 'amend'`), red until T006 too.
- `test_a_stale_entry_is_dropped`, `test_two_runs_are_guarded_independently`: `.dk/runs/swarm-active.json` absent after prepare (`{}`).
- `test_a_lead_commit...` / `test_a_lead_tasks_edit_is_told_once`: exit 0 but the run id is not in stdout.

## Notes

- Not checked: no reference implementation, so satisfiability of the tests is argued from the contracts. The Bash-with-`cd <lane>` case relies on `shell_targets` already resolving `cd` (checked: `['/tmp/wt/a.py']`).
- `test_two_runs...` creates `002-other` from the current HEAD and prepares there, so the record holds two entries.
- The unit file imports the `make_repo` helper from `tests/acceptance/test_swarm.py` via a `sys.path` insert.
