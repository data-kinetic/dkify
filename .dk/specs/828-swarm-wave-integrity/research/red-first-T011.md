# Red-first record: T011 (nudge wave tests)

File: `tests/unit/test_nudge.py` (appended section "#783", helper `_wave`). Two behaviour tests carry
`RED_T012 = xfail(strict=True, raises=AssertionError, reason="red until T012: ...")`; each fails through an assertion
(a `check`/packet value compared, `.get` on dicts), never an AttributeError, KeyError or IndexError.

Three tests pass on main as written, so they are unmarked controls (a strict xfail on them would fail the gate):
`test_a_finished_wave_does_not_hold` (no `wave` rail exists yet), `test_a_silent_lane_past_the_quiet_limit_does_not_hold`
(the normal rails hand off), `test_no_swarm_run_keeps_the_rails`. The first two keep guarding T012: they must still pass once the rail exists.

## Run 1: marked (as committed)

`uv run --frozen pytest -rx -q -p no:cacheprovider tests/unit/test_nudge.py`

    all passed, 2 xfailed (test_a_live_wave_is_not_a_stall, test_the_packet_leaves_wave_rows_out_of_runnable_and_shows_the_wave), 0 unexpected passes

## Run 2: `--runxfail`

Both FAILED with AssertionError only; the three controls PASSED:
- `test_a_live_wave_is_not_a_stall`: `check` returns `('handoff', '3 nudges or no-change holds in a row without progress (max_consecutive=3)', 'stalled')`, expected a `hold` with rail `wave`.
  The later assertions (nudge history unchanged, `notify` not called, no `nudge.handoff` event, `decide` status `hold`) are not reached on main.
- `test_the_packet_leaves_wave_rows_out_of_runnable_and_shows_the_wave`: `runnable` still holds `{'T002', 'T003'}`.
  (`counts["in_wave"]` and `packet["wave"]` follow, not reached.)

## Notes

- `_wave` writes `swarm.json` (`created` is epoch seconds), a `board.jsonl` with a `prepared` line per lane (the `worktree` path and the line's `ts` are the lane's sign of life) and T002's `done` attempt in its lane's `tasks.jsonl`, plus three stalled nudge history lines.
- T003's lane state is asserted only as "not `done`" with 0 attempts; T012 chooses the state word.
