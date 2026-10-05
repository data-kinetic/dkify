# Planted violations and red-first runs — 017-run-v3-context-mode `[GATENEG]`

Each new check is shown failing before it is trusted (FR-016, FR-041). A planted violation is
an uncommitted change. Its output is quoted here, and it is reverted before the task's gate.

## T004 — byte identity, red first (FR-016)

**Test**: `tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged`
(v1, v2, `scrub_run`) and
`tests/test_execution_worker.py::test_hosted_run_is_byte_identical_under_the_new_run_fields`
(the worker's hosted `run`, wire v1 and v2: `retained_run` → `Ledger.save` → `load` →
`project_sync_run`, as `execute` builds it).

**Record**: `v3_record_pair()`. A real `Run(...).to_dict()`, plus `tokens.cache_read`/`cache_write`,
`compactions`, `extensions`, `agent_profile` and `result.usage_source`, compared with the same record without them.
The comparison is `canonical_bytes` (RFC 8785).

**Tree**: unchanged, at `66c0ea97`. No `TokenUsage` or `Run` field and no projection change yet.

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_run_sync.py tests/test_execution_worker.py \
    -k "byte_identical or new_run_fields"
E           ValueError: run.tokens.cache_read: not permitted; run.tokens.cache_write: not permitted
E           ValueError: run.tokens.cache_read: not permitted; run.tokens.cache_write: not permitted
E       TypeError: TokenUsage.__init__() got an unexpected keyword argument 'cache_read'
E       TypeError: TokenUsage.__init__() got an unexpected keyword argument 'cache_read'
FAILED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[v1]
FAILED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[v2]
FAILED tests/test_execution_worker.py::test_hosted_run_is_byte_identical_under_the_new_run_fields[1]
FAILED tests/test_execution_worker.py::test_hosted_run_is_byte_identical_under_the_new_run_fields[2]
PASSED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[scrub_run]
4 failed, 1 passed, 56 deselected in 3.46s
```

The observed run matches the expectation in tasks.md:

| Surface | Observed | Committed as | Turns green at |
|---|---|---|---|
| v1 projection | `run.tokens.cache_read: not permitted` | `xfail(strict=True)` | T007 (per-version `tokens` rebuild) |
| v2 projection | `run.tokens.cache_read: not permitted` | `xfail(strict=True)` | T007 |
| `scrub_run` | green (`_project_tokens` already rebuilds the three keys) | unmarked | — |
| worker hosted `run`, v1 and v2 | `TypeError` at `TokenUsage(**…)` in `retained_run` | `xfail(strict=True)` | T006 (fields), after T007 |

The stripped half of the worker case was checked separately on the same tree. It reaches
`project_sync_run` and yields a valid `dk.run.v2` projection, so the red comes from the new
fields and not from the harness.

The markers are strict, so a case that turns green without its marker being removed fails the
gate. T007 removes the v1/v2 markers and T006 removes the worker marker.

After marking, `tests/test_run_sync.py tests/test_execution_worker.py`:
`54 passed, 3 skipped, 4 xfailed`.

## T007 — per-version `tokens` rebuild (FR-016, FR-041)

**Change**: `project_sync_run` rebuilds `tokens` from the target version's schema, keeping only
the keys that version's `tokens` object permits. For v1/v2 that is `prompt`/`completion`/`thinking`,
and only the ones present. On a record that carries only those keys, the rebuild changes nothing.
The `xfail` markers on the v1/v2 cases from T004 are removed in this commit.

**With the rebuild** (committed tree):

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_run_sync.py tests/test_execution_worker.py \
    -k "byte_identical or new_run_fields" -rA
PASSED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[v1]
PASSED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[v2]
PASSED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[scrub_run]
XFAIL tests/test_execution_worker.py::test_hosted_run_is_byte_identical_under_the_new_run_fields[1] - FR-016 red first; green at T007/T006
XFAIL tests/test_execution_worker.py::test_hosted_run_is_byte_identical_under_the_new_run_fields[2] - FR-016 red first; green at T007/T006
3 passed, 56 deselected, 2 xfailed in 0.35s
```

**Planted violation** (uncommitted): the rebuild line replaced with `pass`. The rest of the tree was unchanged.

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_run_sync.py -k "new_run_fields" -rA
E           ValueError: run.tokens.cache_read: not permitted; run.tokens.cache_write: not permitted
FAILED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[v1]
FAILED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[v2]
PASSED tests/test_run_sync.py::test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged[scrub_run]
2 failed, 1 passed, 11 deselected in 74.70s (0:01:14)
```

The rebuild was restored afterwards (`git diff` shows only the committed change). The worker cases are
still strict-`xfail`. They fail at `TokenUsage(**…)` before projection, and T006 turns them green.
