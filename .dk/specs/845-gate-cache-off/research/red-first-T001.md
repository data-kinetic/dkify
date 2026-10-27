# Baseline and red run (T001), origin/main aac4d8c5

- `src/dkify` non-blank Python lines: 18,542 (budget 20,000).
- `tests/unit/test_gates.py` before the new tests passes; with them: 29 passed, 3 xfailed (`uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_gates.py`).
- Reproduction on main (`--runxfail`, tests `-k cache`): the three marked tests fail through an assertion, none through an error:
  - `test_a_turbo_gate_does_not_pass_on_a_cache_replay`: `assert ('pass', 0) == ('fail', 1)`
  - `test_an_nx_gate_does_not_pass_on_a_cache_replay`: `assert ('pass', 0) == ('fail', 1)`
  - `test_an_inherited_cache_setting_is_overridden`: `assert 'pass' == 'fail'`
  The fake `turbo`/`nx` print `FULL TURBO (30 cached)` and exit 0 because `gate_env` sets neither variable: the gate is green on a replay.
- Control `test_a_gate_can_turn_its_own_cache_back_on` (`TURBO_FORCE=false turbo run test`) passes on main, unmarked.
