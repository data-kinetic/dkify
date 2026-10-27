# T001 baseline and red-first run (2026-10-27, origin/main aac4d8c5, dkify 3.10.1)

## Baseline
- `src/dkify` non-blank Python lines: 18,542 (`tests/acceptance/test_budgets.py -k core` passes; budget 20,000).
- Before T001: `tests/unit/test_memory_ids.py` passes. `tests/acceptance/test_hooks.py` passes except the timing tests on a loaded machine (below).
- Body size: `dk-build.md` 8,995 bytes of the 9,216 allowed by `tests/unit/test_skill_lint.py`, so T002's edit there stays under +200 bytes.
- Hard-coded date-id guidance found by grep beyond the triage list: `commands/lessons-learned.md` (lines 28 and 34, the #850 duplicate). Eight bodies, not seven; `UPGRADING.md:184` is history and stays.

## Red-first run (all fail by AssertionError on main, as the strict xfail demands)
- `tests/unit/test_memory_ids.py::test_every_id_writer_states_the_format_rule[...]`: 8 cases xfail (`AssertionError: commands/dk-plan.md`, `dk-constitution.md`, `dk-stage.md`, `dk-build.md`, `lessons-learned.md`, and the three seed/template files).
- `tests/acceptance/test_hooks.py::test_an_ordinary_prompt_never_imports_nudge`: with `--runxfail`, `assert ('0', True) == ('0', False)`, so `hooks.prompt` returns 0 but has imported `dkify.nudge`.
- Controls that pass on main: `test_the_seeds_keep_the_date_example`, `test_a_dk_build_prompt_still_claims_the_session[/dk-build 012-x]` and `[  $dk-build]`.
- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_memory_ids.py tests/acceptance/test_hooks.py -k "rule or date_example or prompt or claims"` gives 9 xfailed, 5 passed (the p95 test passed in that run).

## `test_prompt_p95_latency` on main
It is a guard, not the red proof. At load 14-25 (shared machine) on main it measured p95 80.5 ms with runs from 67.7 ms up (budget 80 ms x SLACK 1.0), and failed; in an earlier run at lower load it passed. `test_plan_gate_p95_latency` failed in the same loaded file run (`tests/acceptance/test_hooks.py:237`), so this is machine load, not the new test. CI runs `-m timing` alone.
