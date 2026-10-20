# Feature specification: `759-affected-lanes`

**Feature**: `759-affected-lanes`   **Issue**: [data-kinetic/dkify#759](https://github.com/data-kinetic/dkify/issues/759) (C2, lane fix)   **Hub**: data-kinetic/dk-alchemy-v3#24

## Why

A swarm lane runs the gates `[gates] lane` names. `test:changed` hands the test gate every changed file, and `test:.py,.pyi` every changed file with those suffixes. In a `src/` + `tests/` layout a source-only task hands pytest `src/app/foo.py`: it collects 0 tests and trips `forbid_output` ("collected 0 items"), so the lane fails a correct task. dk-alchemy-v3 keeps its lanes on the full gate because of it, and its cluster staging waits on a dkify release with this fix (owner, 2026-10-20).

## User story

**US1 — a lane runs the tests a task affects.** A lead sets `[gates] lane = ["pytest:affected"]`. A worker's `task verify` runs pytest on the changed test files plus the tests named for each changed source file; when any changed or deleted file has no test of its own, it runs the whole gate. It never passes a non-test file to the test command.

## Requirements

- **FR-001**: A lane entry `<gate>:affected` runs that gate on the affected tests: every changed file whose name is a test (`test_*`, `*_test.*`, `*.test.*`, `*.spec.*`), plus every tracked test named for a changed file's stem (`foo.py` → `test_foo.py`, `foo_test.go`, `foo.test.ts`, `foo.spec.ts`).
- **FR-002**: When a changed or deleted file is not a test and no tracked test is named for it (`conftest.py`, config, a renamed module), the gate runs whole, without files: never a false green.
- **FR-003**: No checkable change at all (only deletions of tests): the gate is green, "nothing to check", as for `:changed`.
- **FR-004**: `:changed` and suffix scopes are unchanged; a configured gate may set `changed_only = "affected"` too, and `dkify gates list` shows it as `[affected tests]`; `[gates] lane`'s explanation names `affected`.

## Success criteria

- **SC-001**: In a temp repo with `src/app/foo.py` and `tests/test_foo.py`, a lane `pytest:affected` on a task changing only `src/app/foo.py` runs `pytest tests/test_foo.py` and passes; changing `tests/conftest.py` runs the whole gate.
- **SC-002**: Full suite green; `CORE_LINES` ≤ 15,100.

## Out of scope

`dkify check --changed`, `proven_by`, template modes and verdicts (the rest of C2 and C3) are later features under #759.
