# Feature specification: Unclosed stage signal

**Feature**: `830-unclosed-stage-signal`   **Branch**: `830-unclosed-stage-signal`   **Created**: 2026-10-25
**Input**: data-kinetic/dkify#824 (feedback incident, dkify 3.8.1, 2026-10-21): `stage-status.md` showed Stages 9, 10 and 11 as ⏳ although every task row in them was ✅; neither `dkify stage status` nor the SessionStart brief flagged it, so a cold session could not tell a stage waiting on its exit-gate evidence from one that was never closed. Assessed on origin/main f87126ed (dkify 3.10.1). no product change (this repository has no `.dk/model/`).

## User scenarios

### US1 — `stage status` names a stage that finished but never closed (P1)

An operator or a cold session runs `dkify stage status`. Today it shows the current stage's rows and the dashboard glyphs; an earlier stage whose tasks all landed but whose heading is still ⏳ looks exactly like one in progress.

**Why this priority**: it is the command a cold session and `/dk-stage resume` read first.

**Independent test**: a feature whose Stage 1 tasks all landed, Stage 1 still ⏳, pointer on Stage 2.

**Acceptance scenarios**:

1. **Given** that feature, **When** `dkify --json stage status` runs, **Then** its result has `unclosed` listing Stage 1 with its title, exit gate type, whether a `**Closed by**` evidence line exists, and what still blocks `stage close` (nothing, or the reasons close would give).
2. **Given** the same, **When** `dkify stage status` runs for a person, **Then** one line per such stage says every task landed, it is not closed, and either "ready: `dkify stage close --stage 1 …`" or what it waits on (its exit-gate evidence, an operator sign-off).
3. **Given** a feature whose open stages all have unlanded tasks, **When** status runs, **Then** `unclosed` is empty and the output is as today.
4. **Given** any of the above, **When** status runs, **Then** its exit code is what it is today.

### US2 — The session brief says it too (P1)

A new session starts on the feature branch. Today the brief names the feature and the Next action only.

**Why this priority**: a cold session reads the brief before anything else; the stale ⏳ is invisible there.

**Independent test**: the same feature; run the SessionStart hook.

**Acceptance scenarios**:

1. **Given** Stage 1 unclosed with every task landed and the pointer on Stage 2, **When** a session starts, **Then** the brief has one line naming Stage 1 and pointing at `dkify stage status`.
2. **Given** a feature whose stages before the pointer are all ✅ and whose open stages have no all-✅ row list, **When** a session starts, **Then** the brief is as today and costs no git call.

### US3 — The stage skill says what to do (P2)

`/dk-stage` and `/dk-build` say that a stage `stage status` lists as unclosed is closed with `--stage N` (with its evidence) or has the reason it waits written on its Exit gate line.

**Independent test**: the rendered `dk-stage` body names the unclosed signal and `--stage`; a planted body without them fails the guidance test.

### Edge cases

- A stage with no task range rows (a Stage 0 planning stage): never unclosed (close refuses a stage with no rows).
- A stage whose only non-landed rows are tag-deferred (`⏸ … scope-split:`): unclosed when every other row landed; an `operator-sign-off` deferral without a filled `verification/<T>.md` is named as what it waits on.
- No `stage-status.md`: unchanged (exit 3, no brief line).
- `stage-status.md` unreadable as stages: unchanged behaviour of the brief (no extra line, never a failed hook).

## Requirements

### Functional requirements

- **FR-001**: `dkify stage status` MUST report, under `unclosed`, every stage that is not ✅, has at least one row in its task range, and whose rows have all landed or are deferred with a valid tag. *(US1)*
- **FR-002**: Each `unclosed` entry MUST carry the stage number, title, exit gate type, whether a `**Closed by**` line with CI success exists, and the reasons `stage close --stage N` would refuse (empty when it would close). *(US1)*
- **FR-003**: The human output MUST add one line per unclosed stage before the Next action, and MUST NOT change the exit code. *(US1)*
- **FR-004**: The landed-or-deferred rule MUST be the one `stage close` applies, from one shared function. *(US1)*
- **FR-005**: The SessionStart brief MUST name the unclosed stages in one line when it finds any. *(US2)*
- **FR-006**: The brief MUST read task state (and run git) only when `stage-status.md` alone shows a candidate: a non-✅ stage before the pointer, or a non-✅ stage whose listed rows are all ✅ or ⏸. *(US2)*
- **FR-007**: `/dk-stage` and `/dk-build` MUST state what to do with an unclosed stage, within the 9 KiB command-body budget. *(US3)*
- **FR-008**: No doctor code, no configuration key, `src/dkify` within `CORE_LINES`. *(all)*

### Key entities

- **Unclosed stage**: a stage not ✅ whose work is done by close's own rule.

## Success criteria

- **SC-001**: The reproduction (`research/repro_824.py`) passes: `unclosed == [Stage 1]` and the brief names Stage 1; on f87126ed both fail (`research/repro-824.log`).
- **SC-002**: The existing stage tests pass unchanged, including the exit codes of `stage status` and `stage close`.
- **SC-003**: The brief adds no `git rev-list` call on a feature with no candidate (asserted with a logging `git` shim).
- **SC-004**: `src/dkify` within `CORE_LINES`; the full configured gate passes.

## Assumptions

- "Landed" is the task state `stage close` uses (`state.view`: a done attempt whose commit is in HEAD), not the `tasks.md` checkbox: a landed row can be unticked (the reproduction's T002) and a ticked row's commit can be off HEAD.
- The current stage is included when all its work is done: the Stop hook already holds for its close; status and brief now say so as well.
- `dkify stage close --stage N` already closes an earlier stage and keeps the pointer on the first later open stage; no close change is needed.

## Clarifications

### Session 2026-10-25

- Q: Should `stage status` exit non-zero when a stage is unclosed? → A: No. (source: assumption) Its exit codes are a consumer contract (D-20261021 operator signals kept them); a signal line and a JSON key are additive.
- Q: How does the brief stay inside the 80 ms hook budget? → A: It parses `stage-status.md` first and reads task state only for a candidate stage. (source: assumption) `state.view` costs an import of about 11 ms and one `git rev-list HEAD`; the normal flow (earlier stages ✅) pays nothing.
- Q: Should the signal also cover a stage whose rows show ✅ in `stage-status.md` but have not landed? → A: No; status already shows each row's real state for the current stage. (source: assumption) The incident is the reverse case.
