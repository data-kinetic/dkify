# T003: red-first run (2026-10-27)

Head: b66b9948 (origin/main aac4d8c5 merged in; T001, T002 landed). New tests in `tests/acceptance/test_gate_budget.py`,
inserted after `test_two_sessions_share_the_budget`:

- `test_two_sessions_whose_gates_declare_no_workers_run_side_by_side`: xfail strict, `red until T004`.
- `test_an_undeclared_gate_inside_a_larger_grant_runs_with_its_share`: xfail strict, `red until T004`.
- `test_an_undeclared_gate_in_another_home_runs_with_its_share_inside_its_ancestors_grant`:
  `skipif(not hasattr(dkify.budget, "_ancestor"), reason="needs #906's ancestor grant")` and xfail strict, `red until T004`.
- `test_gates_list_names_each_gates_slot_request`: xfail strict, `red until T005`.

## Without --runxfail

`uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_gate_budget.py`: 6 passed, 3 xfailed, 1 skipped
(11 s wall). The skip is the other-home test: #906 is not on this branch (`budget._ancestor` does not exist).

## With --runxfail (each fails through an assertion, never TypeError, KeyError or a hang)

`... --runxfail`: 3 failed, 6 passed, 1 skipped.

- Two sessions: `assert '4' == '2'` on session a's grant: the undeclared gate holds every slot. Session b is never
  started; the `finally` released both marks and reaped a (no gate loop left afterwards, checked with `ps`).
- Nested, same home: the outer passes, its log names the grant of 4 slots and no wait; it fails on
  `assert 'inner got 2' in ...` with the inner log saying `inner got 4`, the whole grant.
- `gates list`: `  docs         true  (timeout 180s)  [extra]` does not end with `  1 of 4 slots`.
- Other home: skipped on this head. In a throwaway export of this head with `829-nested-gate-budget`'s (cda9dd23)
  `budget.py` and `gates.py`, it runs and xfails; under `--runxfail` it passes its ancestor-grant and no-wait
  assertions and fails on `inner got 4`, the ancestor's whole grant.

## The tests can go green (scratch export, nothing committed, removed afterwards)

- With the plan's T004 change sketched in `configured()` (`min(4, (size + 1) // 2)` for the preset test gate,
  `workers or share` for the extra gates), the three T004 tests pass and the list test still fails (T005). The three
  older tests T004 makes explicit fail as the plan says: `test_pytest_n_auto_starts_exactly_the_granted_workers`,
  `test_a_dkify_run_inside_a_gate_runs_inside_that_gates_grant`, and
  `test_a_second_session_waits_visibly_until_the_first_gives_the_budget_back`, which blocks on b's `readline()` until
  b's gate times out (180 s), since b no longer waits.
- With a `cmd_list` sketch for T005 and those three tests given T004's explicit `workers`: 10 passed. The four new
  tests passed five runs in a row, and the whole file twice under `-n 4` (load average 10-14).

## Machine load

No assertion depends on timing: each step waits for a file a gate wrote or for a process to end. Every DKIFY_HOME is
the test's own, so no other process can take its slots; the turnstile notice a busy machine may print is not asserted,
only "needs a slot", which needs a held slot. The red run of the two-session test leaves no process behind.
