# Red-first record: T003 (FR-005, FR-006)

Tests: `tests/acceptance/test_unclosed_brief.py`. Run on the tree before T005 (no `src/` change).

Command: `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_unclosed_brief.py`

## Normal run

`x.`: 0 failed, 1 xfailed (`test_the_session_brief_names_an_unclosed_stage`, strict, `raises=AssertionError`),
1 passed (the unmarked control `test_the_brief_reads_no_task_state_without_a_candidate`).

## With `--runxfail`

`test_the_session_brief_names_an_unclosed_stage` fails with an `AssertionError`: `'Stage 1' in context` is False; the
brief is the feature line, `**Next action**: Run /dk-swarm for Stage 2.` and the principles line. No KeyError or
IndexError. The control still passes (1 failed, 1 passed).

## Notes

- The control unticks T001: with the fixture exactly as is, Stage 1 has every row landed and would be a candidate.
- Today's brief runs no `git` at all, so the control passes now and guards T005: the shim is proven live on the same
  `PATH` first (`git --version` is logged), then the log is cleared and the brief must add no `rev-list`.
- The brief is compared with the same brief run without the shim, and must not say "not closed".
