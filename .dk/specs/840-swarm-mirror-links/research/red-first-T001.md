# T001: baseline and red-first run (2026-10-27)

## Baseline on aac4d8c5

- `src/dkify` non-blank Python lines: 18542 (`tests/acceptance/test_budgets.py` counting; cap 20,000).
- `tests/unit/test_swarm_units.py`, `tests/unit/test_worktree_connection.py` and `tests/unit/test_seam.py` pass.

## Reproduction on main (scratch, outside the repository)

A lane `.dk/runs/<run>/T001/` with `env/bin/python -> python3.14`, a dangling link and `logs/a.log`; a lane
`.dk/runs/scratch-fixture/`; a lead with `env/bin/python3.14 -> <outside>/python3.14` and `logs -> <outside dir>`.
`swarm.mirror` on aac4d8c5 printed:

```
python is link: False
dangling present: False
outside file now: lane-bytes
outdir now: ['a.log']
scratch copied: True
```

Five faults: the link became a file, the dangling link was dropped (`shutil.Error`, swallowed), the outside file
took the lane's bytes, the outside directory took the lane's log, and a worker's scratch directory was copied.

## Red run

The two existing mirror tests now name their run directory in `runlog.new_run_id()`'s form
(`20261027T100000-abc123`); they pass on main. The three new tests are `xfail(strict=True, raises=AssertionError)`:

```
$ uv run --frozen pytest -q -p no:cacheprovider -rxX tests/unit/test_swarm_units.py tests/unit/test_worktree_connection.py tests/unit/test_seam.py
.............xxx............                                             [100%]
XFAIL tests/unit/test_swarm_units.py::test_mirror_keeps_a_lane_link_a_link - red until T002: mirror dereferences links (#847)
XFAIL tests/unit/test_swarm_units.py::test_mirror_never_writes_through_a_lead_link - red until T002: mirror dereferences links (#847)
XFAIL tests/unit/test_swarm_units.py::test_mirror_copies_run_ids_only - red until T002: mirror dereferences links (#847)
```

Each fails at its first assertion on main: `is_symlink()` is false; the outside file holds `lane bytes`; `scratch-fixture/`
exists in the lead. The plan's design, applied in memory (not in the tree), passes all three and the read-only test.
