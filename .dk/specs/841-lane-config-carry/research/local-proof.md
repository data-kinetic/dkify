# T005: local proof (2026-10-27)

Head: `938b9df5` (T001 to T004 landed). Merge base with `origin/main`: `aac4d8c5`.

## Full gate

The full-gate result is the verify of this row (T005), which the lead queues. It was not run here.

## Core line budget

- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_budgets.py` (includes `test_core_line_budget`): 7 passed.
- `src/dkify` non-blank Python lines on this head: 18565. On aac4d8c5: 18542 (T001).
- Delta against the merge base: +23 (plan estimate +12 to +16). Cap 20,000; headroom 1,435.
- Why above the estimate: the three-case brief bullet `_local_config_bullet` added in T003 (one function, three branches), which the plan costed as three lines inside `brief_text`.
- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_swarm.py`: 34 passed (27 existing, 7 new, no xfail left).

## T002's tests fail on aac4d8c5 and pass here

The seven tests (`test_a_lane_reads_the_leads_local_gate_settings`, `test_a_lane_without_a_local_file_is_unchanged`,
`test_the_carried_file_is_a_copy_never_a_link`, `test_a_link_tracked_in_head_is_replaced_by_the_copy_not_written_through`,
`test_an_unreadable_local_file_skips_the_carry_and_warns`, `test_verify_and_merge_never_commit_the_carried_file`,
`test_a_later_edit_in_the_lead_does_not_reach_a_prepared_lane`) were selected with `-k` on this head's `tests/acceptance/test_swarm.py`.
The suite starts dkify as `python -m dkify` with `PYTHONPATH` removed, so `PYTHONPATH=<extract>/src` would not reach it. Instead
`git archive aac4d8c5 | tar -x` went into `/Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify-rs/841-proof/extract`, this head's
`test_swarm.py` was copied over the extract's, and `uv run --frozen` ran inside the extract, which installs the extract's own `src`.

- Extract: `import dkify` gives `.../841-proof/extract/src/dkify/__init__.py`. Result: 6 failed, 1 passed (the unmarked control `test_a_lane_without_a_local_file_is_unchanged` passes on both, as designed). Failures are assertions (for example `assert (wt / LOCAL).is_file()`).
- This head: `import dkify` gives `.../worktrees/841-lane-config-carry/src/dkify/__init__.py`. Result: 7 passed.

## Files the row must not change

`git diff origin/main -- src/dkify/config.py src/dkify/taskrun.py src/dkify/gates.py`: empty (0 lines).

## Real `swarm prepare` with a lead local config

Script (outside the repository): `/Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify-rs/841-proof/repro.py`. It reuses `make_repo` from the
acceptance tests to build a scratch repository under `841-proof/scratch`, writes the lead's `.dk/config.local.toml`
(`[gates] lane = ["ok"]`, `budget = 3`, `budget_timeout_s = 7`), runs the real `dkify swarm prepare --task T001`, then
`dkify --json config get` inside the lane worktree.

```
dkify from: .../.claude/worktrees/841-lane-config-carry/src/dkify
lane gates.lane = ['ok']
lane gates.budget = 3
lane gates.budget_timeout_s = 7
lead gates.lane = ['ok']
lane local_config: copied | verify_timeout_ms: 87000
lane file is regular: True
- Local config: `.dk/config.local.toml` copied from the lead at prepare (a snapshot: later edits in the lead's tree do not reach this lane)
```

On main (T001 baseline) the same lane read `[]`, `0` and `3600`, and its own verify timeout was the 600000 cap. Here 87000 =
(20 + 60 + 7) * 1000 matches the brief.

## The dropped chmod-000 case

An unreadable `.dk/config.local.toml` already fails every dkify command in `config.load` before `prepare` creates a lane, so the carry never sees it (T002 note); the `skipped` branch stays as defence.
