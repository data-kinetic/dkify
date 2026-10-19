# Verification: 676-spec-numbers-every-ref

## T001 baseline (dfa55780, dkify 3.8.1, this checkout's `.venv/bin/dkify`)

- Non-blank lines of `src/dkify` (all `*.py`): **13,399**. CORE_LINES = 13,500.
- `uv run pytest tests/unit/test_feature_numbers.py`: 3 passed.
- Quickstart steps 1-5 (unchanged dkify), each in a fresh throwaway repo: every step issues `002-mine`, exit 0, no warning
  (step 1 should be 008, step 2 should warn about `topic/y`, step 3 010, step 4 012, step 5 021).

## T011 final verification (2026-10-18)

- No `xfail` marker is left in the four new or changed test files (grep: none).
- Core lines: **13,415** (baseline 13,399): **+16**, within +20 and under CORE_LINES = 13,500, which is untouched.
- Whole suite: `pytest -n auto -m "not timing" -x` at 2 workers is green in every row's gate.
- Timing tests, serially (`pytest -m timing -p no:xdist`, solo, load ~3): 3 fail, `test_plan_gate_p95_latency`, `test_branch_rule_p95_latency`,
  `test_changed_budget`. The same 3 fail identically on the base commit f6212585 in a throwaway detached worktree
  (removed after), so they are not caused by this feature; none touches `feature new`.
- Quickstart steps 1-5 with this branch's dkify: 008 (step 1); 008 plus one warning naming `topic/y` and `fetch to check it`, exit 0 (step 2);
  010 with no warning after `git fetch` (step 3); 012 (step 4); 021 (step 5). Unchanged dkify gave 002 in all five (T001).
- Step 6 on dkify's own clone (153 refs): `taken_numbers` returns 678 in 1.58 s wall, against 1.63 s for `git ls-remote --heads origin`
  alone (network-bound): no measurable cost beyond ls-remote. The call count (at most 7) is held by
  `test_thirty_branches_cost_a_fixed_number_of_git_calls`.
