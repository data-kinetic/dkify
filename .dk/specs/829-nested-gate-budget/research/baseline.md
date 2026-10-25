# Baseline (T001)

Branch head 5bf78bf6 on origin/main f87126ed, 2026-10-25.

- `src/dkify` non-blank Python lines: 18397 (CORE_LINES 20000).
- `pytest tests/unit/test_budget.py tests/acceptance/test_gate_budget.py -q`: passed.
- `research/repro_785.py` copied to `tests/unit/test_repro_785.py`, run, deleted by name: raises the `TimeoutError` ("no slot in the machine's gate budget (1) within 2s"), as `repro-785.log` shows.
