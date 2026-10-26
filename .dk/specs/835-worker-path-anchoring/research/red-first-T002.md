# Red-first record for T002

Command: `uv run --frozen pytest tests/unit/test_worker_paths.py -q -rxX` (head 2026-10-26, before T003-T005).

## Marked run (default)

Result: `x.x..xx` -- 3 passed (controls), 4 xfailed, 0 failed, 0 xpassed.

| Test | Marker | State |
|---|---|---|
| test_a_blocked_relative_path_names_the_worker_worktree_path | red until T003 | xfail |
| test_the_absolute_worktree_path_is_not_blocked | none (control) | pass |
| test_report_warns_when_the_edit_landed_in_the_lead_checkout | red until T004 | xfail |
| test_no_warning_when_the_lane_changed_files | none (control) | pass |
| test_no_warning_without_a_lead_change | none (control) | pass |
| test_the_brief_states_the_absolute_path_rule | red until T004 | xfail |
| test_worker_and_swarm_texts_state_the_absolute_path_rule | red until T005 | xfail |

## `--runxfail` run

`uv run --frozen pytest tests/unit/test_worker_paths.py -q --runxfail`: 4 failed, 3 passed. Every failure is an
`AssertionError` (markers use `raises=AssertionError`, so any other error would fail the marked run):

- message test: the BLOCKED text for relative `a.py` does not contain `<worktree>/a.py`.
- report-warning test: `len([]) == 1`, no warning on stderr.
- brief test: the brief lacks "absolute path".
- text test: gaps are all four (dk-worker, dk-swarm) x (claude, codex).
