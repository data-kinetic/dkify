# Red-first records

## T002: the control (green on `f6212585`, by design)

`uv run pytest -v -p no:xdist tests/acceptance/test_merged_head_gates.py` on unchanged code: 6 passed.
`test_no_false_alarms[...]` for six shapes, each ending with no `NOT VERIFIED` in `dkify tasks` and `merged_head` absent from `dkify --json tasks`:
`spec_only`, `main_advanced`, `sibling_merge`, `lane_merge`, `fast_forwarded`, `amended`. No `xfail` marker: it passes before and after the feature (FR-007, SC-003).
