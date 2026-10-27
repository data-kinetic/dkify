# Tasks: 840-swarm-mirror-links

**Issues**: refs data-kinetic/dkify#847 (closes it once merged: the reported loss and the write-through are both fixed).

<!--
Planned on 2026-10-27 against origin/main aac4d8c5 (dkify 3.10.1). Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. The baseline and its reproduction are recorded with the red-first tests (T001), so the stage
pays one gate run less. Lanes: tests and code on mid with premium as the fallback; docs on fast; the proof on mid.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T002: …")`.
Core lines: estimate +8 on 18,542. Never edit `tests/acceptance/test_budgets.py`. No doctor code, no configuration key.

Gate: `uv run --frozen dkify task verify <T>` through the solo-run wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Red-first tests

- [x] T001 [US1] [US2] [kind:test] [model:mid] [fallback:premium] Write the tests, red first, in `tests/unit/test_swarm_units.py` next to `test_mirror_skips_nested_git_and_tolerates_read_only_files`: `test_mirror_keeps_a_lane_link_a_link` (a relative link and a dangling link in a lane run directory arrive as links with the same `os.readlink` text), `test_mirror_never_writes_through_a_lead_link` (a lead-side link to a file outside both trees keeps that file byte-identical and the lead entry becomes the lane's file; a lead-side link to an outside directory leaves that directory empty), `test_mirror_copies_run_ids_only` (a run-id directory is copied; `scratch-fixture/` and `watch/` are not). Run ids are `runlog.new_run_id()`'s form. Rename the arbitrary run directories of the two existing mirror tests to that form (`att` in `test_swarm_units.py`, `r1-T001` in `test_worktree_connection.py`); they keep passing on main. Record the baseline (core 18,542; the three test files pass on main) and the red run in `research/red-first-T001.md` (FR-001–FR-004) — `tests/unit/test_swarm_units.py`, `tests/unit/test_worktree_connection.py`, `.dk/specs/840-swarm-mirror-links/research/red-first-T001.md`

## Phase 2 — Code

- [x] T002 [US1] [US2] [needs:T001] [kind:code] [model:mid] [fallback:premium] Mirror safely (plan.md, Design; D-20261027-mirror-links-as-links, D-20261027-mirror-run-ids-only): add `RUN_ID` to `runlog.py` next to `new_run_id`; replace `_copy_quiet` and the `copytree` loop in `swarm.mirror` with `_mirror_tree` and the run-id filter. Remove T001's markers. Record the core count in the commit message (FR-001–FR-004) — `src/dkify/runlog.py`, `src/dkify/swarm.py`, `tests/unit/test_swarm_units.py`

## Phase 3 — Docs and proof

- [x] T003 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (swarm mirroring copies a lane's links as links, never writes through a link already in the lead's `.dk/runs/`, and brings back only run-id directories, so a worker's scratch and `watch/` stay in the lane; #847); `capabilities.toml` a `[swarm-mirror-links]` row (status green, stage L13) with T001's three test ids — `CHANGELOG.md`, `capabilities.toml`
- [ ] T004 [needs:T002,T003] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: the row's own verify is the full gate; `test_core_line_budget` and the measured delta; the reproduction of plan.md run against this head (links kept, outside file and directory untouched, scratch not copied) and against an extract of aac4d8c5 (all five faults), with both outputs — `.dk/specs/840-swarm-mirror-links/research/local-proof.md`
