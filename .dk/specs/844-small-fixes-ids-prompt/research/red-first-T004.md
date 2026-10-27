# T004 red-first run (2026-10-27, head 2fe73d72 plus T004's test file)

Two tests added to `tests/unit/test_heal.py`, both through `run_bounded(argv, *, silent_s, **kw)` (the signature T005 adds), each asserting `hasattr(module, "run_bounded")` first:
- `test_a_slow_run_that_keeps_emitting_is_no_failure`: stub prints a line every 0.2 s for 3 s, `silent_s=1`; expects returncode 0 and the last line in stdout.
- `test_a_silent_run_is_still_killed`: stub sleeps 5 s silently, `silent_s=1`; expects `subprocess.TimeoutExpired` in under 4 s.

Both carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T005: ...")`.

## Runs
- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_heal.py`: 7 passed, 2 xfailed (the seven existing heal tests are untouched and pass).
- `... --runxfail -k "slow_run or silent_run" tests/unit/test_heal.py`: 2 failed, each `AssertionError: run_bounded is the silence-bounded runner the heal tests use` (`assert False where False = hasattr(_THIS, 'run_bounded')`). Failure is by assertion, not by import or NameError, so `raises=AssertionError` holds.

T005 adds `run_bounded` and `SILENT_S = 300` and removes both markers. SC-005: the first part fails by assertion on this head (no helper); the 120 s total cap is removed by T005.
