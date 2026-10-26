# Feature specification: NOTICE in declared files, and a working bun typecheck gate

**Feature**: `836-notice-and-bun-tsc`   **Branch**: `836-notice-and-bun-tsc`   **Created**: 2026-10-26
**Input**: data-kinetic/dkify#838 (feedback incident, dkify 3.10.1, 2026-10-22): "tasks.md silently omits the root NOTICE file from declared paths; ./NOTICE is also rejected. Expected the standard Apache notice filename to be accepted alongside LICENSE." and #839 (3.10.0, 2026-10-22): "node preset's tsc gate is `bun exec tsc --noEmit` but `bun exec` runs a shell script, not a package binary, so it fails `command not found: tsc`. Correct is `bun x tsc --noEmit`." Owner instruction (Philipp, 26 Oct): one small PR for both. Neither spec number nor issue number is the other: this is spec 836, not issue #836.

## User scenarios

### US1 — A row can declare NOTICE (and a leading `./`) (P1)

A row ending ``— `NOTICE` `` or ``— `./NOTICE` `` today drops the file from the row's declared files (and, for the `./` form, reports it as not a path), so the file is not owned by the task and verify later calls the edit undeclared.

**Acceptance scenarios**:

1. **Given** a row `… — \`NOTICE\``, **When** tasks.md is parsed, **Then** `NOTICE` is a declared file, as `LICENSE` is.
2. **Given** `… — \`./NOTICE\``, `\`./src/a.py\``, **Then** the declared files are `NOTICE` and `src/a.py` (the leading `./` is dropped), and neither is reported as rejected.
3. **Given** backticked spans that are commands or options (`./gradlew test`, `-v`, `$HOME/x`, `VAR=1`, `/abs/path`), **Then** they are still not declared files.

### US2 — The bun typecheck gate runs (P1)

**Acceptance scenarios**:

1. **Given** a project with `tsconfig.json` and a bun lockfile, **When** the node preset is built, **Then** the typecheck gate command is `bun x tsc --noEmit`.
2. **Given** pnpm, yarn or npm projects, **Then** the gate is `pnpm exec`, `yarn exec` and `npm exec` `tsc --noEmit` exactly as before.

### Edge cases

- `NOTICE.md` and `NOTICE.txt` already pass (they have a suffix).
- A `./` alone, `.` and `..` are not files.
- Other runners' `lint` and `test` gates are unchanged (`bun run --if-present lint`, `bun test`).

## Requirements

- **FR-001**: `NOTICE` MUST be a bare file name accepted in a row's declaration clause. *(US1)*
- **FR-002**: A leading `./` on a backticked path in the declaration clause MUST be accepted and dropped from the declared file; options, variables, absolute paths and commands MUST still be refused. *(US1)*
- **FR-003**: The node preset's typecheck gate MUST be `bun x tsc --noEmit` for bun and `<runner> exec tsc --noEmit` for the others. *(US2)*
- **FR-004**: No doctor code, no configuration key, no dependency; `src/dkify` within `CORE_LINES` (estimate +5). *(all)*

## Success criteria

- **SC-001**: Tests for FR-001 to FR-003 fail on main and pass here; the node preset test covers bun, pnpm, yarn and npm.
- **SC-002**: The full gate passes.

## Assumptions

- Only `NOTICE` is added to the bare-name list (the issue's ask); other standard names stay out until asked.

## Clarifications

### Session 2026-10-26

- Q: Accept `./` everywhere or only in the declaration clause? → A: Only in the declaration clause's backticked paths, where `looks_like_path` is used. (source: assumption) Elsewhere a `./cmd` is a command.
