# Verification: 676-spec-numbers-every-ref

## T001 baseline (dfa55780, dkify 3.8.1, this checkout's `.venv/bin/dkify`)

- Non-blank lines of `src/dkify` (all `*.py`): **13,399**. CORE_LINES = 13,500.
- `uv run pytest tests/unit/test_feature_numbers.py`: 3 passed.
- Quickstart steps 1-5 (unchanged dkify), each in a fresh throwaway repo: every step issues `002-mine`, exit 0, no warning
  (step 1 should be 008, step 2 should warn about `topic/y`, step 3 010, step 4 012, step 5 021).
