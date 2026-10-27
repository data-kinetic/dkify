# Red first: T002 (head 04cdfe15, on aac4d8c5 plus T001)

Seven new tests in `tests/acceptance/test_swarm.py` (section "841"), six marked
`@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: ...")`, one unmarked control.

## Without `--runxfail`
`uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_swarm.py`: whole file, no failures; the 6 new red tests xfail, 27 passed (the control and the existing tests), 6 xfailed.
(`-k` run of the new tests: `x.xxxxx`.)

## With `--runxfail` (each fails on an assertion, not an exception)
| test | first failing assertion on this head |
|---|---|
| `test_a_lane_reads_the_leads_local_gate_settings` | lane `gates.lane == ["ok"]` -> `[]` (#846); the following `gates.budget`/`budget_timeout_s`/`verify_timeout_ms` checks (lane 0 / 3600 / 600000 vs 3 / 7 / 87000) sit behind it |
| `test_the_carried_file_is_a_copy_never_a_link` | `copy.is_file() and not copy.is_symlink()`: no file in the lane |
| `test_a_link_tracked_in_head_is_replaced_by_the_copy_not_written_through` | the lane holds the checked-out link, not a regular file |
| `test_an_unreadable_local_file_skips_the_carry_and_warns` (dangling link) | lane entry has no `local_config` key (`None`) |
| `test_verify_and_merge_never_commit_the_carried_file` | `(wt / LOCAL).is_file()`: the lane has none |
| `test_a_later_edit_in_the_lead_does_not_reach_a_prepared_lane` | `(wt / LOCAL).is_file()`: no copy |
| `test_a_lane_without_a_local_file_is_unchanged` (control) | passes on this head; its `local_config` checks use `.get(..., default)` because the key is new in T003 |

## Deviation from the row
The row's chmod-000 case is not written. On this head `dkify swarm prepare` exits 2 before any lane exists, because
`config.load` in the lead raises `Permission denied` on the unreadable `.dk/config.local.toml`
(`{"event": "error", "message": ".../.dk/config.local.toml: Permission denied"}`). `_carry_local_config`'s `skipped` branch is therefore
unreachable for that cause, and a test could only be red for that reason, and could not go green inside `swarm.py`.
The dangling-link case (no file, `prepare` exits 0) is the reachable "unreadable" test. The `skipped` branch remains defence against a race or a `.dk/` link in the lane.
