# Feature specification: skills follow the project's own id format; ordinary prompts never import nudge

**Feature**: `844-small-fixes-ids-prompt`   **Branch**: `844-small-fixes-ids-prompt`   **Created**: 2026-10-27
**Input**: data-kinetic/dkify#878 (friction, 2026-10-23; #850 is its duplicate for `L-` ids) and #826 (hook_slow in `hook prompt`, 2026-10-19). Two unrelated small fixes in one PR, as #915 paired #838 and #839. Neither spec number nor issue number is the other: this is spec 844, not issue #844.

## User scenarios

### US1 — A new decision or lesson id matches the file it lands in (P1)

**Acceptance scenarios**:

1. **Given** a project whose `.dk/memory/decisions.md` headings read `## D148 — title (date)` and whose own gate enforces that form, **When** `/dk-plan`, `/dk-constitution`, `/dk-stage` or `/dk-build` records a decision, **Then** the skill tells the agent to use the next free `D###`, not `D-YYYYMMDD-<slug>`. The same holds for lessons (`L###`) in `/lessons-learned`.
2. **Given** a file with no ids yet, or with date ids, **Then** the skills still say `D-YYYYMMDD-<slug>` (`L-YYYYMMDD-<slug>`), so parallel branches stay collision-free (#706).
3. **Given** a project seeded by `dkify init`, **Then** `decisions.md` and `lessons.md` still show the date form in their example, and their header text states the rule.

### US2 — An ordinary prompt never pays for `dkify.nudge` (P1)

**Acceptance scenarios**:

1. **Given** a UserPromptSubmit payload whose prompt is not `/dk-build` or `$dk-build`, **When** `hook prompt` runs, **Then** it returns 0 without `dkify.nudge` being imported.
2. **Given** a `/dk-build` or `$dk-build` prompt with a session id, **Then** behaviour is unchanged: `.dk/runs/nudge.auto` is claimed for the session.

### US3 — The heal tests do not fail on a loaded machine (P2)

**Acceptance scenarios**:

1. **Given** a `dkify` subprocess that keeps emitting events for longer than the old fixed 120 s, **When** the `red` fixture or a heal test runs it, **Then** the test waits for it and does not raise `TimeoutExpired`.
2. **Given** a subprocess that is silent for longer than the guard, **Then** the helper still kills it and raises `TimeoutExpired`: a real hang is still caught.

### Edge cases

- A decision log with mixed ids (old `D###`, new date ids) follows the form of its newest heading; an existing id is never renumbered.
- A project that merges branches that each took "the next free number" renumbers on merge, as dk-web-v3 and dkav3 already do.

## Requirements

- **FR-001**: The four skills that record decisions, `/lessons-learned`, the two memory seeds and the stage-status template MUST say a new id follows the format the file's existing headings use (`D###`/`L###` with the next free number), and `D-YYYYMMDD-<slug>`/`L-YYYYMMDD-<slug>` when the file has no ids or has date ids. *(US1)*
- **FR-002**: The memory seeds' example heading stays on the date form. *(US1)*
- **FR-003**: `hooks.prompt` MUST test the `/dk-build` pattern before importing `dkify.nudge`, and the pattern MUST be one definition shared with `nudge.on_prompt`. *(US2)*
- **FR-004**: No code parses decision or lesson ids; no doctor code, no configuration key, no dependency; `src/dkify` within `CORE_LINES` (estimate +4). Every skill body stays within the 9 KiB lint budget. *(all)*
- **FR-005**: The `tests/unit/test_heal.py` subprocess helper bounds a run by the time it is silent (no new output), not by its total duration; the guard is larger than the longest silent phase dkify bounds itself (the fixture gate's `timeout_s = 60`). Test-side only: no `src/dkify` change, no core lines. *(US3)*

## Success criteria

- **SC-001**: A test requires the rule phrase in every one of the eight bodies and fails on main.
- **SC-002**: A test shows `dkify.nudge` absent from `sys.modules` after an ordinary prompt, and present after a `/dk-build` prompt; the first part fails on main.
- **SC-003**: `test_prompt_p95_latency` holds the 80 ms budget with `SLACK`; it may pass on main on a warm machine (it guards the budget, the `sys.modules` test is the red-first proof).
- **SC-004**: The full gate passes.
- **SC-005**: A test with a stub that emits for 3 s against a 1 s silence guard passes through the helper, and a silent stub is killed at the guard; the first part fails by assertion on main (no such helper). The `test_heal.py` tests no longer hold a 120 s total cap.

## Clarifications

### Session 2026-10-27

- Q: Should dkify detect the project's id format in code? → A: No: no code parses ids; the agent reads the file it appends to, which the guidance now says. (source: triage of #878)
- Q: Close #826? → A: No: "Refs #826". Closing waits for spec 837's numbers (the hook_slow record then states ms and load). (source: triage)
- Q: Change the lesson ids in the shipped lessons seed to numbers? → A: No: seeds keep the date form (FR-002). (source: triage)
