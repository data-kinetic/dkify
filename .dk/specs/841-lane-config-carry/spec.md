# Feature specification: a swarm lane reads the lead's local settings

**Feature**: `841-lane-config-carry`   **Branch**: `841-lane-config-carry`   **Created**: 2026-10-27
**Input**: data-kinetic/dkify#846 (dkav3 feature 008, 21 Oct: `swarm prepare` resolved the lead's `gates.lane = [ruff, pytest:affected]`, but each prepared lane read `gates.lane = []`, so docs-only lanes ran the full serial and parallel pytest gates) and #832 (feature 823 T002, 22 Oct: the lead's local `gates.budget = 14` and pytest `workers = 6` were absent in the lane: packaged budget 0, workers unset, one shared slot and a 600 s full-suite timeout). Owner ruling (Philipp, 25 Oct): "carry the lead's local gate settings into swarm lane worktrees", shipped with #832 in one PR. This is spec 841, not issue #841.

## User scenarios

### US1 — A lane runs on the lead's local settings (P1)

**Acceptance scenarios**:

1. **Given** a lead checkout whose `.dk/config.local.toml` sets `[gates] lane = ["ruff"]` and `budget = 3`, **When** `dkify swarm prepare` creates a lane, **Then** `dkify --json config get gates.lane` and `gates.budget` run inside the lane return the lead's values (on main: `[]` and the packaged `0`).
2. **Given** the lead has no `.dk/config.local.toml`, **Then** the lane has none either and every setting reads as before (control).
3. **Given** the lead's local file sets a gate timeout, the budget wait or `gates.lane`, **Then** the `verify_timeout_ms` that `prepare` prints and puts in the brief is the one the lane's own `task verify` computes from the settings it reads.

### US2 — The carried file stays on this machine (P1)

**Acceptance scenarios**:

1. **Given** a lane that has the carried file, **When** its worker runs `task verify` and the lane merges, **Then** no commit contains `.dk/config.local.toml`, in the lane's branch or in the lead's, and the lead's own file is unchanged.
2. **Given** the lead's file is a symlink, **Then** the lane gets a regular file with the same content, never a link; the link's target and the lead's link are unchanged. **Given** HEAD itself tracks a link at that path, **Then** the lane's copy replaces the link and writes nothing through it.
3. **Given** the file cannot be read (a dangling link, a permission error), **Then** `prepare` warns, creates the lane without it and records `skipped`; it does not fail.

### US3 — The carry is recorded (P2)

**Acceptance scenarios**:

1. **Given** any prepare, **Then** the run manifest says whether the lead had a local file, each lane's entry in the result says `copied`, `absent` or `skipped: <why>`, and the lane's brief names the file and says it is a copy taken at prepare.

### Edge cases

- The lead edits its local file after `prepare`: the lane keeps what it copied; the file is copied once, at prepare, and the brief says so. A later wave copies the file again.
- The file holds only keys the lane cannot use (for example `nudge.*`): copied all the same; the lane reads the same effective config as the lead.
- A lane whose `.dk/` is itself a link in HEAD gets no copy (`skipped`): nothing is written through a link.

## Requirements

- **FR-001**: Right after a lane's worktree is created, `swarm prepare` MUST copy the lead's `.dk/config.local.toml` to the same path in the lane, when it is a readable file. *(US1)*
- **FR-002**: The copy MUST be a regular file with the content read through any link, written by write-temp-then-replace so a link already at the lane's path is replaced, never written through. *(US2)*
- **FR-003**: A missing file changes nothing; an unreadable file, or a lane whose `.dk/` is a link, warns and records `skipped: <why>` and does not fail `prepare`. *(US1, US2)*
- **FR-004**: The file MUST NOT be committed, saved to an attempt ref or merged by any swarm step; it remains under `taskrun.LOCAL_ONLY`. *(US2)*
- **FR-005**: The manifest (`local_config`: whether the lead had the file), each lane's result entry (`local_config`: `copied|absent|skipped: …`) and the brief MUST record the carry; the brief says the copy is taken once at prepare. *(US3)*
- **FR-006**: The lane's `task verify` timeout and the one `prepare` computes MUST come from the same settings. *(US1)*
- **FR-007**: No new configuration key, doctor code or dependency; `src/dkify` stays inside `CORE_LINES`; the change lives in `swarm.prepare` and one helper. *(all)*

## Success criteria

- **SC-001**: A black-box swarm test reads `gates.lane`, `gates.budget` and `gates.budget_timeout_s` inside a prepared lane and finds the lead's values; the same test fails on main.
- **SC-002**: A lane verified and merged leaves `git ls-files` and every commit of both branches without `.dk/config.local.toml`.
- **SC-003**: The control, the symlink cases, the unreadable case and the after-prepare edit each have a test; the full gate passes.

## Clarifications

### Session 2026-10-27

- Q: Copy the whole file, or only `[gates]` keys? → A: The whole file. (source: assumption, D-20261027-lane-config-whole-file)
- Q: Keep the lane's copy in step with the lead's file? → A: No: copy once at prepare. (source: assumption)
- Q: Is a changed `.dk/config.toml` (project layer, uncommitted) also carried? → A: No: `prepare` already refuses an uncommitted project marker, and the project layer is tracked, so the lane reads HEAD's. Out of scope. (source: assumption)
