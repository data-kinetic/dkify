# Red first: 825 shared-tree ownership

## T002 — swarm and nudge tests (FR-008–FR-011, SC-003)

Written against `59e34769` (no src change), uv 0.12.23, serial (no `-n`). Each test carries
`@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: ...")`; T003 removes the markers.

### Why each is red (run with `--runxfail`, every failure is an `AssertionError`)

| Test | Assertion that fails today |
|---|---|
| `test_prepare_leaves_foreign_work_in_place` | `notes.md changed`: prepare stashed the tracked edit |
| `test_merge_lands_lanes_beside_foreign_work_and_commits_none_of_it` | `notes.md changed` right after prepare |
| `test_a_lane_that_would_overwrite_foreign_work_is_kept[3 cases]` | `'left alone' in reason`: git's refusal is recorded as `merge_failed`, branch kept, path named, but the outcome does not say the paths are uncommitted work left alone |
| `test_a_conflict_abort_keeps_unrelated_foreign_edits` | `notes.md changed` right after prepare |
| `test_full_gates_refuse_a_dirty_tree` | merge exits 0: the full gates ran over the dirty tree and passed (`build.out` touched) |
| `test_an_older_runs_stash_is_named_not_restored[merge\|abort\|status]` | no `git stash apply <sha>` in the output (merge and abort restore the stash instead; status only says it is stashed) |
| `test_swarm_stash_events_never_reach_the_packet` (tests/unit/test_nudge.py) | `['swarm.stash', 'incident'] == ['incident']` |

Controls that pass today stay unmarked: `test_conflict_aborts_that_lane_and_keeps_its_branch` and the prepare-refusal tests.
The overwrite cases plant the foreign work after prepare (prepare refuses a dirty declared file), so git's own refusals
already hold today; only the outcome wording is red.

### The red run

`uv run --frozen pytest -rx -o addopts="" -q <the seven test ids>`:

```
11 xfailed in 7.85s
```

(7 test functions, 11 cases: 3 overwrite cases, 3 older-run commands.)

### Both files, markers in place

`uv run --frozen pytest tests/acceptance/test_swarm.py tests/unit/test_nudge.py -rfEX -q`: exit 0, 10 xfailed in
test_swarm.py plus 1 in test_nudge.py, no failures, no unexpected passes.
