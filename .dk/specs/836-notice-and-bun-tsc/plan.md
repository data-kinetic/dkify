# Implementation plan: NOTICE in declared files, and a working bun typecheck gate

**Feature**: `836-notice-and-bun-tsc`   **Spec**: `spec.md`   **Date**: 2026-10-26

## Summary

`tasks.py`: add `NOTICE` to `BARE_FILES`; in `declared_files` and `looks_like_path`, drop a leading `./` from a candidate before judging it and return the normalised path. `gates.py`: the node preset uses `bun x` for the typecheck gate when the runner is bun. About +5 core lines.

## The budget question

None: +5 against the 20,000 cap.

## Technical context

| | |
|---|---|
| Language | Python ≥ 3.12 stdlib |
| Testing | `tests/unit/test_tasks.py`-style parse tests (find the existing declared-files tests), `tests/unit/test_gates.py::test_node_preset_*` |
| Constraints | `looks_like_path` keeps refusing commands, options, variables and absolute paths |

## Principles check

- **2 Verify before done**: tests fail on main first. **5 Consumer contracts**: declared files gain `NOTICE` and lose a `./` prefix; no existing valid declaration changes meaning.

## Project structure

```
src/dkify/tasks.py     BARE_FILES, looks_like_path, declared_files
src/dkify/gates.py     node preset typecheck command
tests/unit/...         parse and preset tests
CHANGELOG.md, capabilities.toml
```

## Design

`looks_like_path` strips one leading `./` (only when something follows) before the existing checks; `declared_files` appends the stripped form. The node preset builds the exec form as `"bun x"` if `runner == "bun"` else `f"{runner} exec"`.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261026-notice-dotslash-bun-x: NOTICE is a bare file, `./path` is a path in the declaration clause, bun's typecheck is `bun x tsc` | the three reported failures | a configurable bare-file list (a knob for one name) |

## Risks

- A row that meant `./script` as a command inside the declaration clause would now be a declared file: such spans have no spaces and no suffix rule beyond `looks_like_path`, and a declaration clause lists files by convention.
