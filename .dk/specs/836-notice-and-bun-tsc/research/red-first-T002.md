# Red-first run for T002

Command: `uv run --frozen pytest tests/unit/test_graph.py tests/unit/test_gates.py -q -p no:cacheprovider`

## Normal run

3 xfailed (strict, `raises=AssertionError`), all other tests pass, no failures:
`test_notice_is_a_declared_bare_file`, `test_a_leading_dot_slash_is_dropped_from_a_declared_path`,
`test_node_preset_typecheck_per_runner`. The control `test_commands_options_and_absolute_paths_are_still_not_declared` is unmarked and passes.

## With `--runxfail` (`-k "notice or dot_slash or per_runner or still_not"`)

All three fail on an assertion (AssertionError):

- `test_notice_is_a_declared_bare_file`: `assert [] == ['NOTICE']`
- `test_a_leading_dot_slash_is_dropped_from_a_declared_path`: `assert [] == ['NOTICE', 'src/a.py']`
- `test_node_preset_typecheck_per_runner`: pnpm/yarn/npm parts pass; bun fails at index 1: `'bun exec tsc --noEmit' != 'bun x tsc --noEmit'`
- control test: passes.
