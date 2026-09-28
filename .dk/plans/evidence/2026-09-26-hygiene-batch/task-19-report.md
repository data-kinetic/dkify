# Task 19 plan and report

Plan (written before edits):
1. Add failing focused tests for actual index.jsonl projection across imported attempt, child, repeat, conflict, and repair, plus graph feature resolution cases.
2. Add a reusable SQLite-first import/projection path and connect every worktree import call site; reuse implement feature inference in graph adopt.
3. Run focused tests with isolated environment, review the owned diff, and record exact results and limitations here.

Status: implemented; awaiting controller review. No staging or commit.

Owned product/test paths:
- `src/dkify/ledger/store.py`
- `src/dkify/pipeline/implement.py`
- `src/dkify/graph_cli.py`
- `tests/test_task19_worktree_projection.py`

Changes:
- `Ledger.import_payload` commits to SQLite and projects the reloaded normalized row to `run.json` and the on-disk `index.jsonl`. Projection OSError warns; SQLite receipt survives. It intentionally does not enqueue operational delivery or export telemetry.
- All worktree import paths use it: superseded attempts and reviewer children, final workers and task children, and conflict outcome updates. Existing source labels remain; the index replaces existing run IDs.
- `graph adopt` uses implement's existing `_feature` resolution, retaining explicit override and ambiguity refusal.

Verification:
- RED command: `env -u PYTHONPATH DK_NO_REFRESH=1 DKIFY_UPDATE_HOME=/tmp/dkify-task19-update GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false .dk/.venv/bin/pytest -q -p no:cacheprovider tests/test_task19_worktree_projection.py --basetemp=/tmp/dkify-task19-red` → 5 failed, 1 passed. Failures were the missing import/projection helper and required `graph adopt --feature`.
- First GREEN command: same env, `.dk/.venv/bin/pytest -q -p no:cacheprovider tests/test_task19_worktree_projection.py tests/test_ledger_authority.py --basetemp=/tmp/dkify-task19-green` → 14 passed.
- Engine command: same env, `.dk/.venv/bin/pytest -q -p no:cacheprovider tests/test_engine_escalation.py -k 'gate_failed_task_escalates or reviewer_rejection_is_rolled_back or ctrl_c_during_the_retry or off_in_config_gives_one_attempt' --basetemp=/tmp/dkify-task19-engine` → 5 passed, 92 deselected.
- Final command after tightening canonical conflict and absent-feature assertions: same env, `.dk/.venv/bin/pytest -q -p no:cacheprovider tests/test_task19_worktree_projection.py tests/test_ledger_authority.py tests/test_engine_escalation.py -k 'task19 or ledger_authority or gate_failed_task_escalates or reviewer_rejection_is_rolled_back or ctrl_c_during_the_retry or off_in_config_gives_one_attempt or worktree_runs_reach_index_jsonl or failed_projection_keeps_sqlite_receipt or graph_adopt' --basetemp=/tmp/dkify-task19-final` → 20 passed, 92 deselected.
- `git diff --check` → clean.

Self-review: The test reads physical `index.jsonl`, confirms run archive equals canonical SQLite row, existing history and source labels survive, repeated imports retain one line, contradictory incoming command/feature do not override canonical projections, conflict replaces success, failed projection keeps the receipt until repair, and branch/single/override/ambiguous/absent inference. The existing worktree escalation integration tests pass. The four owner deletions and DK-OS plan were untouched. Full CI and installed-wheel checks are controller gates.
