# T002: red-first run (2026-10-27)

Head: b0c6cdb2 (origin/main aac4d8c5 merged in). New tests in `tests/unit/test_gates.py`:

- `test_a_gate_without_workers_asks_for_a_bounded_share[1..16]` carries
  `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T004: ...")`.
- `test_a_declared_request_is_kept_even_above_the_share` is a control, unmarked, green on this head.

## Without --runxfail

`uv run --frozen pytest -p no:cacheprovider tests/unit/test_gates.py`: 29 passed, 16 xfailed (the new parametrized test), no failures.

## With --runxfail (each case fails through an assertion, never TypeError/AttributeError)

`... --runxfail`: 16 failed, 29 passed (the control and the older tests).

- Budgets 1, 7-16: `assert isinstance(workers, int)` fails, `e2e asks for None` (extra gate without workers asks for every slot).
- Budgets 2-6: the extra gate is `None` too, but the pytest gate is checked first and fails on the value:
  `pytest asks for 2 on budget 2, want 1`, `3 on 3 want 2`, `4 on 4 want 2`, `4 on 5 want 3`, `4 on 6 want 3`.
  On budget 1 the pytest gate already asks 1 (= share), so only the extra gate is red there.
