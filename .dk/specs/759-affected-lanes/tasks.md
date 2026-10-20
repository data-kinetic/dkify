# Tasks: `759-affected-lanes`

**Coordination Issue**: [data-kinetic/dkify#759](https://github.com/data-kinetic/dkify/issues/759)

## Phase 1 — Affected-test lanes (US1)

- [x] T001 [US1] [kind:code] [model:mid] Add the `<gate>:affected` lane scope: the changed tests plus the tests named for each changed file, the whole gate when a changed or deleted file has none, "nothing to check" when nothing checkable changed, `[affected tests]` in `gates list`, and the `[gates] lane` explanation (FR-001–FR-004, SC-001) — `src/dkify/gates.py`, `src/dkify/share/config.defaults.toml`, `tests/unit/test_gates.py`, `tests/acceptance/test_gate_lanes.py`
