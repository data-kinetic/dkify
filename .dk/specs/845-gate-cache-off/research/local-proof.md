# T004: local proof (2026-10-27)

Head: `da84f7c7` (T001 to T003, T005 and T006 landed). Merge base with `origin/main`: `aac4d8c5` (`git merge-base HEAD origin/main`; every diff and delta below is against it). Go: `go version go1.27.3 darwin/arm64`, put first on PATH from `~/.local/share/dk-chief-of-staff/tools/go1.27.3/bin` for every command here. No system change.

## Full gate

The full-gate result is the verify of this row (T004), which the lead queues with go 1.27.3 first on PATH. It was not run here.

## Core line budget

- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_budgets.py` (includes `test_core_line_budget`): 7 passed.
- `src/dkify` non-blank Python lines (`core_count.py`): 18,545 on this head, 18,542 on aac4d8c5. Delta +3 (plan estimate +4). Cap 20,000; headroom 1,455.

## Files the change must not touch

`git diff aac4d8c5 -- src/dkify/doctor.py src/dkify/config.py`: empty (0 lines). No doctor code, no configuration key.

## This head: `tests/unit/test_gates.py`

`uv run --frozen pytest -p no:cacheprovider -o addopts="" -rs tests/unit/test_gates.py` with go 1.27.3 on PATH: 36 passed, 0 skipped, 0 xfailed. The real-go case `test_a_real_go_test_is_not_replayed_from_its_cache` ran on go1.27.3 and passed (no skip line). Same count T006 recorded.

## The new tests fail on aac4d8c5 and pass here

Tests: T001's `test_a_turbo_gate_does_not_pass_on_a_cache_replay`, `test_an_nx_gate_does_not_pass_on_a_cache_replay`, `test_an_inherited_cache_setting_is_overridden`; T005's `test_a_go_gate_does_not_pass_on_a_cached_test_result`, `test_a_projects_own_goflags_are_kept`, `test_a_real_go_test_is_not_replayed_from_its_cache`. The suite starts dkify as `python -m dkify` with `PYTHONPATH` removed, so a `PYTHONPATH` trick would not reach it. As for spec 841, `git archive aac4d8c5 | tar -x` went into `~/.local/share/dk-chief-of-staff/scratch/dkify-rs/845-proof/extract`, this head's `tests/unit/test_gates.py` was copied over the extract's, and `uv run --frozen pytest` ran inside the extract (it installs the extract's own `src`). The markers are gone on this head, so the tests run plainly on both.

- Extract: `import dkify` gives `.../845-proof/extract/src/dkify/__init__.py`; core count there 18,542. Result: 6 failed, 30 passed. The six failures are exactly the six tests above, each through an assertion, none through an error:
  - turbo, nx, go cached result: `AssertionError: assert ('pass', 0) == ('fail', 1)`
  - inherited setting: `AssertionError: assert 'pass' == 'fail'`
  - own GOFLAGS: `AssertionError: assert '-mod=vendor' == '-mod=vendor -count=1'`
  - real go (go1.27.3): `AssertionError: assert '(cached)' not in <gate log>`; the log holds `ok  probe (cached)`, so the warmed real cache is replayed on aac4d8c5.
  - the two controls (`test_a_gate_can_turn_its_own_cache_back_on`, `test_a_go_gate_can_turn_its_own_test_cache_back_on`) pass on both (`-k turn_its_own`: 2 passed).
- This head: `import dkify` gives `.../worktrees/845-gate-cache-off/src/dkify/__init__.py`. Result: 36 passed.

## Not tested

Turbo 1.x honouring `TURBO_FORCE` was not tested: the tests use a fake `turbo` and `nx` that read the variable. Only the real `go` case uses the real tool.

## Facts from earlier rows (checked)

- T006 extended T003's CHANGELOG bullet; no new bullet was added.
- T005's test ids are in the `[gate-caches-off]` row of `capabilities.toml`.
