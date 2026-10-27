# Feature specification: swarm mirror keeps links as links and never writes through one

**Feature**: `840-swarm-mirror-links`   **Branch**: `840-swarm-mirror-links`   **Created**: 2026-10-27
**Input**: data-kinetic/dkify#847 (feedback incident, 2026-10-21, from this repo's own 821 work; lesson `L-20261021-swarm-scratch-fixture-links`): "Swarm mirror() dereferences symlinks while copying all lane .dk/runs scratch directories into lead runs. A captured legacy environment fixture lost bin/python aliases and then failed its strict ownership proof after mirror. Preserve link identity or limit mirrored inputs." Triage of 27 Oct reproduced it and found it worse: when the lead's `.dk/runs/` already holds a link at the same path, the copy writes through it, to a file outside the repository. Neither spec number nor issue number is the other: this is spec 840, not issue #840.

## User scenarios

### US1 — A lead's tree, and what its links point at, are safe from a lane's mirror (P1)

**Acceptance scenarios**:

1. **Given** a lane's run directory holds a link (`bin/python -> python3.14`), **When** the lead mirrors the lane, **Then** the lead's copy is a link with the same target, not a regular file.
2. **Given** a lane's run directory holds a dangling link, **Then** the lead's copy is the same dangling link; it is not silently dropped.
3. **Given** the lead's `.dk/runs/<run>/…` already holds a link to a file outside the repository at a path the lane also has, **When** the lead mirrors the lane, **Then** the outside file is byte-identical afterwards and the lead's entry at that path is the lane's entry.
4. **Given** the lead's `.dk/runs/<run>/…` holds a link to a directory outside the repository where the lane has a directory, **Then** nothing is written into the outside directory.

### US2 — Only run records come back (P1)

1. **Given** a lane's `.dk/runs/` holds run-id directories (`YYYYMMDDTHHMMSS-xxxxxx`, the form `runlog.new_run_id` makes) and other directories (a worker's scratch fixture, `watch/`, `backup/`), **When** the lead mirrors it, **Then** only the run-id directories are copied. `ops/` and `current` are never copied, as today.

### Edge cases

- A read-only file copied by an earlier mirror is replaced on the next mirror without a `PermissionError`, and a nested `.git` is never copied, as today.
- A path where the lead has a directory and the lane has a file is left as it is (no error), as today.
- `tasks.jsonl` and `events.jsonl` are appended exactly as today.

## Requirements

- **FR-001**: `swarm.mirror` MUST copy a link as a link (same target text), dangling or not. *(US1)*
- **FR-002**: `swarm.mirror` MUST NOT write through a link that already exists in the lead's tree, to a file or to a directory; it replaces the lead's entry instead. *(US1)*
- **FR-003**: `swarm.mirror` MUST copy only directories whose names are run ids. *(US2)*
- **FR-004**: Existing behaviour kept: `.git` skipped, read-only files tolerated, offsets for the two logs unchanged. No configuration key, no doctor code, no dependency; `src/dkify` within `CORE_LINES` (estimate +8). *(all)*

## Success criteria

- **SC-001**: Tests for FR-001 to FR-003 fail on main (through assertions) and pass with the change; the outside file in FR-002's test is compared byte for byte.
- **SC-002**: The existing mirror tests (`test_swarm_units.py`, `test_seam.py`, `test_worktree_connection.py`) pass, with their directories named as run ids.
- **SC-003**: The full gate passes.

## Clarifications

### Session 2026-10-27

- Q: Skip a lead-side link with a warning, or replace the entry? → A: Replace the entry (copy beside it, then `os.replace`): the lane's record is the newer one, and replacing a directory entry never touches the link's target. (source: assumption)
- Q: Mirror `watch/`? → A: No. A lane does not watch PRs or CI, and copying it whole overwrote the lead's same-named watch logs. (source: assumption)
