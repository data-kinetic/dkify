# Implementation plan: `759-affected-lanes`

**Feature**: `759-affected-lanes`   **Issue**: data-kinetic/dkify#759

- `gates.lane_gates`: scope `affected` sets `changed_only = "affected"` (the field already takes a bool or a suffix list).
- `gates.affected(project, changed) -> list[str] | None`: the affected tests, or None for "run whole". Test names by basename glob (`TEST_NAMES`); a test's subject stem strips `test_`, `_test`, `.test`, `.spec`; the candidates are `git ls-files`.
- `gates.run_one`: for `"affected"`, None runs the command unchanged; [] is "nothing to check"; a list is appended or substituted for `{files}`, like `:changed`.
- Docs: the `[gates] lane` comment in `config.defaults.toml`, the module docstring, the `gates list` scope label.
- Tests: unit (`affected` mapping and fallbacks) and acceptance (a lane verify in a temp repo, SC-001).
- Budget: about +15 core lines of the 50 left under 15,100.
