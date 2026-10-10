# Tasks: 003-plugin-exec-json

<!-- Row grammar: see `dkify path templates/tasks.md`. One task, one PR. -->

## Phase 1 — US1 and US2: the separator

- [ ] T001 [US1] [kind:code] [model:mid] In `cli.main`, read and strip `--json` only before the first literal `--`, so `dkify plugin exec <name> -- <args>` starts the entry with `<args>` as written and a `--json` there does not switch dkify to NDJSON; a `--json` before the `--`, or on a line without one, keeps its meaning. Test the four command lines of the spec through `cli.main`, name the test in the ledger, and record D007 (FR-001, FR-002, FR-003, FR-004) — `src/dkify/cli.py`, `tests/unit/test_harness_plugin.py`, `capabilities.toml`, `.dk/memory/decisions.md`
