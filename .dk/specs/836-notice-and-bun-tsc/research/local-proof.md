# Local proof (T005), 2026-10-26, head 1d39adc5 (T001-T004 landed)

- Gates: `dkify task verify T005` runs the project's gate on this head through the verify-slot wrapper; its result is this row's commit. Rows T001-T004 passed the same gate.
- Core lines: 18,400 non-blank Python lines in `src/dkify` (18,397 on f87126ed): delta +3 against the estimate +5. `CORE_LINES` 20,000 unchanged.
- `git diff origin/main -- src/dkify/doctor.py src/dkify/config.py`: empty. No configuration key.
- Reproduction: `tests/unit/test_graph.py` and `tests/unit/test_gates.py` from this branch copied into an extract of f87126ed and run with that extract's own environment: `test_notice_is_a_declared_bare_file`, `test_a_leading_dot_slash_is_dropped_from_a_declared_path` and `test_node_preset_typecheck_per_runner` fail; the control `test_commands_options_and_absolute_paths_are_still_not_declared` and every other test pass. On this branch all pass. The extract was deleted afterwards.
