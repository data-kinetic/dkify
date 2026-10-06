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

## T042 — one "files read" set (FR-012, FR-041) `[NODUP]`

**Change**: `files_read(log: ToolLog) -> frozenset[str]` sits beside `ToolLog` in
`src/dkify/agents/runtime.py`. It holds every `ToolCall.read` path, every `shell_reads` path and
every `shell_partial` path, with spans dropped. `score_run` now sets `EfficiencyScore.files_read`
to `len(files_read(log))`, and its inline `reads | partial` set is gone. `duplicate_reads` still
counts `(path, span)` pairs, so it is unchanged. The DKOSPLAT-87 score tests pass unmodified.

**Test**: `tests/test_tags.py::test_ctxbg_counts_the_one_files_read_set`. The log holds `Read`
a.py, `cat` b.py, `sed -n '1,9p'` c.py, `cat d.py | grep x`, `Grep`, `Glob` and `Edit`. The helper
must hold exactly a, b, c and d, and `score_run(...).files_read == len(files_read(log))`.

**With the helper** (committed tree):

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_tags.py tests/test_agent_runtime.py
165 passed, 1 skipped in 72.43s (0:01:12)
```

**Planted violation** (uncommitted): `score_run` given an inline set that drops `shell_partial`,
`files_read=len({path for path, _span in reads})`. The rest of the tree was unchanged.

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_tags.py \
    -k "files_read_set or shell_reads_count" -rA
E       AssertionError: a, src/b, d
E       assert (2, 2) == (3, 2)
E       AssertionError: assert 3 == 4
E        +  where 3 = EfficiencyScore(duplicate_reads=0, files_read=3, tool_calls=7, shell_calls=3, shell_reads=3, shell_unclassified=0, source='claude session log', unmeasured=None, notes=[]).files_read
E        +  and   4 = len(frozenset({'/w/a.py', '/w/b.py', '/w/c.py', '/w/d.py'}))
FAILED tests/test_tags.py::test_plain_shell_reads_count_and_close_the_lower_bound
FAILED tests/test_tags.py::test_ctxbg_counts_the_one_files_read_set - Asserti...
2 failed, 80 deselected in 87.23s (0:01:27)
```

The helper call was restored afterwards. `git diff` shows only the committed change.

## T015 — the compaction reader (FR-010…FR-014, FR-041)

**Change**: `read_compactions(events_path, transcript_paths, started_at)` and
`count_rereads(integration, record, project_root, boundaries)` in
`src/dkify/runtime/compaction.py`. The reader returns `CompactionCapture(compactions, summary,
dropped)`. `dropped` holds `(file, line)` pairs, which T017 turns into `compaction_event_dropped`
notes. `count_rereads` intersects `files_read` of `tool_calls` cut at each boundary. The module has
no `tool_use` parser, and a test checks that.

**With the reader** (committed tree):

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_compaction_capture.py
36 passed in 77.93s (0:01:17)
```

**Planted violation 1** (uncommitted): `PreCompact` counted as a completed compaction, with
`"completed": attempts` in the summary. The rest of the tree was unchanged.

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_compaction_capture.py \
    -k "attempts or hooks_only or bailed" -rA
E           summary: {'attempts': 3, 'completed': 3, 'source': 'transcript'} != {'attempts': 3, 'completed': 2, 'source': 'transcript'}...
E         {'completed': 3} != {'completed': 2}
E         At index 1 diff: {'attempts': 1, 'completed': 1, 'source': 'hooks'} != {'attempts': 1, 'completed': 0, 'source': 'hooks'}
FAILED tests/test_compaction_capture.py::test_completed_compactions_not_attempts
FAILED tests/test_compaction_capture.py::test_hooks_only_pairs_each_completion_with_the_trigger_before_it
```

Acceptance 5 (`test_completed_compactions_not_attempts`) fails, and so do the hooks-only and
bailed-attempt cases.

**Planted violation 2** (uncommitted): per-call reads after the boundary are summed when their
path was read before, in place of `len(before & after)`.

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_compaction_capture.py -k rereads -rA
E       assert [3] == [2]
E       assert [2, 2] == [1, 2]
FAILED tests/test_compaction_capture.py::test_rereads_after_counts_distinct_files_read_on_both_sides
FAILED tests/test_compaction_capture.py::test_rereads_after_two_boundaries_each_count_their_own_window
2 failed, 3 passed, 31 deselected in 0.11s
```

Acceptance 8a gives 3, because a.py is read twice after the boundary. The two-boundary case fails
as well. After each plant the module was restored from a copy, and `cmp` confirmed it matched.

## T043 — `dk.run.v3` golden vectors (FR-042, FR-015, FR-017, FR-019)

**Test**: `tests/test_dk_run_v3_vectors.py` against `fixtures/contracts/dk-run-v3/v1.json`. Four
valid vectors (pre-v3, Claude with every field, non-Claude with null cache counts, observed
none) and nine invalid documents. Each valid vector is built as a `Run`, projected with
`project_sync_run(run, version=3)`, and compared by RFC 8785 bytes and `content_hash` in one
assertion, so a drift reports both. No frozen file and no `PINNED` entry changed (`[FROZN]`).

**With the vectors** (the uncommitted task diff, fixture regenerated):

```
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_dk_run_v3_vectors.py
18 passed in 0.08s
```

**Planted violation** (uncommitted): the v3 projection emits `tokens` without `cache_write`.

```
$ git diff src/dkify/run_sync.py | grep '^[-+] '
-        result["tokens"] = {k: tokens.get(k) for k in _TOKEN_KEYS[version]}
+        result["tokens"] = {k: tokens.get(k) for k in _TOKEN_KEYS[version] if k != "cache_write"}
$ uv run … python -m pytest -q -p no:cacheprovider tests/test_dk_run_v3_vectors.py -vv
E       assert {'canonical':...3dff39c07195'} == {'canonical':...a6bbbe9ce54c'}
E         Differing items:
E         {'canonical': '{"agent":"claude","agent_profile":null,"agent_session_id":null,"attempt":1,"command":"dk-implement","co..._id":"T001","tokens":{"cache_read":null,"completion":420,"prompt":180
E         {'sha256': 'sha256:7ef4e8074f6ffcc1b61914c6894901702be292ac18002d77e4d03dff3...
E       assert {'canonical':...37f213b22591'} == {'canonical':...fee712585d6f'}
E         {'canonical': '{"agent":"claude","agent_profile":"main","agent_session_id":null,"attempt":1,"command":"dk-implement","...":"T002","tokens":{"cache_read":184000,"completion":900,"prompt":2400
E         {'sha256': 'sha256:c13080613a981d1f5844f523b95e30db346216a847d69475627e37f21...
FAILED tests/test_dk_run_v3_vectors.py::test_the_file_is_what_the_projection_builds
FAILED tests/test_dk_run_v3_vectors.py::test_each_valid_vector_matches_its_bytes_and_digest[0]
FAILED tests/test_dk_run_v3_vectors.py::test_each_valid_vector_matches_its_bytes_and_digest[1]
FAILED tests/test_dk_run_v3_vectors.py::test_each_valid_vector_matches_its_bytes_and_digest[2]
FAILED tests/test_dk_run_v3_vectors.py::test_each_valid_vector_matches_its_bytes_and_digest[3]
FAILED tests/test_dk_run_v3_vectors.py::test_a_pre_v3_record_without_the_keys_projects_to_the_same_bytes
========================= 6 failed, 12 passed in 0.12s =========================
```

Every vector fails on bytes and digest together, and so do the whole-file drift check and the
legacy-shape check. The schema checks stay green, as they should: a `tokens` without
`cache_write` is still a valid v3 document, which is why bytes are pinned and not only the
schema. Reverted with `git checkout src/dkify/run_sync.py`; the file then passed 18 of 18 again.

## T044 — remove the inert opt-in (FR-041, FR-043)

Removed what T023 and T024 added: the `claude.context_mode` registry field and its orphan-key
exemption, `InvocationSpec.context_mode`, `Capabilities.context_mode`, Claude's
`context_mode=True`, the refusal in `supports()`, the `docs/tech/agents.md` paragraph, and the
six tests that held them. `test_the_golden_argv_with_context_mode_off` is now
`test_the_golden_argv`. Two new tests hold the removal:
`test_config_registry.py::test_claude_declares_no_context_mode_key` and
`test_agent_runtime.py::test_context_mode_is_gone_from_the_invocation_contract`.
`result.context_mode*` stay as planted hostile keys in `tests/test_telemetry_projection.py`.

**Proof**: no `context_mode` left in `src`.

```
$ git grep -n context_mode -- src; echo "git grep exit=$?"
git grep exit=1
```

**Focused tests** (worktree `src` on `PYTHONPATH`, a sibling worktree's `.dk/.venv`; this
worktree has none):

```
$ python -m pytest -q -p no:cacheprovider -n 3 tests/test_no_orphan_config_keys.py \
    tests/test_agent_runtime.py tests/test_config_registry.py tests/test_claude_run_model.py \
    tests/test_telemetry_projection.py
187 passed, 1 skipped in 109.26s (0:01:49)
```

**Planted violation** (uncommitted): the registry field put back, with no reader and no
exemption.

```
$ git diff src/dkify/config/registry.py | grep '^[-+] '
+        "context_mode": Field(Bool(), default=False, doc="planted"),
$ python -m pytest -q -p no:cacheprovider tests/test_no_orphan_config_keys.py
E       AssertionError: these keys are declared in the registry and nothing reads them. Wire a reader, delete the declaration, or add it to ALLOWED with a reason (T042, FR-011):
E           .dk/config.yaml  claude.context_mode
E       assert not [('.dk/config.yaml', 'claude.context_mode')]

tests/test_no_orphan_config_keys.py:160: AssertionError
FAILED tests/test_no_orphan_config_keys.py::test_every_declared_config_key_has_a_reader - AssertionError: these keys are declared in the registry and nothing...
1 failed, 9 passed in 0.85s
```

Reverted by restoring the file. `git grep -n context_mode -- src` again printed nothing and
exited 1.
