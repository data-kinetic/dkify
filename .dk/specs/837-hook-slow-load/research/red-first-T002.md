# Red-first record (T002), 27 Oct 2026, on f87126ed + T001

Command: `uv run --frozen pytest tests/unit/test_feedback.py -q -k hook_slow`

| Test | Result | Failing point |
|---|---|---|
| `test_hook_slow_message_and_detail_carry_ms_budget_and_load` | FAILED (assertion) | summary is `hook brief took over -1 ms`; the regex `took \d+ ms \(budget -1 ms\), 1-minute load 3\.1$` finds nothing |
| `test_hook_slow_without_a_load_average_says_unknown` | FAILED (assertion) | `'load unknown' in 'hook brief took over -1 ms'` is False |
| `test_hook_slow_fingerprint_is_unchanged` (control) | passed | fingerprint equals the live `feedback.fingerprint("hook_slow", "hook brief", "", "", "")` |

Both failures are assertions, not errors. T003 turns them green.

Both red tests carry `xfail(strict=True, raises=AssertionError)` until T003; the file run: 2 xfailed, rest passed.
