# T001: baseline (2026-10-27)

The branch was planned on f87126ed; origin/main aac4d8c5 was merged in (40f5330b) before this row began.

- `src/dkify` non-blank Python lines: 18,542 on this branch's head and 18,542 at `git merge-base HEAD origin/main`
  (aac4d8c5). The plan's 18,397 was f87126ed; #900, #902, #905 and #908 added 145 since. The +2 estimate is unchanged.
- `uv run --frozen pytest tests/unit/test_gates.py tests/unit/test_budget.py tests/acceptance/test_gate_budget.py -q`:
  54 passed (34 s wall).
- `research/repro_uncapped.py` on this head still prints the uncapped grant and the starved gate:

  ```
  configured: e2e workers=None, docs workers=1, budget=4
  e2e (no workers) holds 4 of 4 slots
    waiting for gate budget: docs needs a slot, and all 4 are held by pid 78484 (e2e)
  docs (workers = 1): TimeoutError: no slot in the machine's gate budget (4) within 2s; held by pid 78484 (e2e)
  ```

- #906 is not on origin/main: `budget._ancestor` does not exist (PR #906 is open). The test the plan skips until
  #906 is on the branch stays skipped.
- `uv run --frozen dkify --json gates list`: this repository's one gate, `pytest`, has `"workers": null`.
