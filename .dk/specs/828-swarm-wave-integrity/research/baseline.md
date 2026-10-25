# Baseline (T001)

Branch head 2700ace6 on origin/main f87126ed, 2026-10-26.

- `src/dkify` non-blank Python lines: 18397 (CORE_LINES 20000).
- `pytest tests/acceptance/test_swarm.py tests/unit/test_swarm_units.py tests/unit/test_nudge.py tests/acceptance/test_hooks.py tests/unit/test_skill_lint.py tests/acceptance/test_budgets.py::test_core_line_budget -q`: passed.
- `research/repro_787.py` copied to `tests/acceptance/test_repro_787.py`, run, deleted by name: 3 failed (test_a_lead_edit_to_a_file_a_live_lane_owns_is_blocked, test_a_lead_commit_on_the_feature_branch_mid_wave_is_warned, test_an_amended_declaration_and_a_lead_tasks_edit_both_survive_the_merge), as `repro-787.log` shows.
- `research/repro_783.py` copied to `tests/unit/test_repro_783.py`, run, deleted by name: 2 failed (test_a_live_wave_is_not_a_stall, test_the_packet_does_not_call_a_lane_runnable_with_no_attempts), as `repro-783.log` shows.
- Rendered `dk-swarm` body (`render.for_agent`): claude 7461 bytes, codex 7814 bytes; the raw file is 8332 bytes; lint cap 9216 bytes.
