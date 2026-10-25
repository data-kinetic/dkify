# Feature specification: Operator signals

**Feature**: `826-operator-signals`   **Branch**: `826-operator-signals`   **Created**: 2026-10-21 (renumbered from 823 on 2026-10-23)
**Input**: two feedback incidents filed by `dkify feedback send` from dkify 3.8.1, unowned until Philipp took them into the dkify lane on 2026-10-21.

- data-kinetic/dkify#757: `dkify stage status` gives an operator-sign-off stage only its static Next action. It does not surface time-based open items recorded in `verification/*.md` (a 24 h re-check due 2026-10-20 05:40Z), nor that `build-plan.md` is older than `tasks.md`. Expected: list due dates and stale-plan warnings in stage status. Triage (2026-10-21): needs a defined machine-readable reminder and staleness contract, with planted overdue and fresh fixtures.
- data-kinetic/dkify#758: `dkify check` fails closed on the tags leg ("no active error-severity tag") in a repository where no tag was ever added, while init and sync render "No principle tags are active" in AGENTS.md as a normal state, and `/dk-build` ran six stages to close without surfacing it. Expected: init or `/dk-constitution` prompts for a first tag. Triage (2026-10-21): the fail-closed zero-tag behaviour is intentional and tested; fix the guidance and add an early preflight, keeping `check.require_tags` and the zero-tag failure.

## User scenarios

### US1 — Stage status lists the dated items a person still owes (P1)

An operator, or a build lead resuming a feature, runs `dkify stage status` while a stage waits on a sign-off. Next to the Next action it lists every open dated item the feature's verification notes hold, oldest first, and marks the overdue ones.

**Why this priority**: the re-check in #757 was due and nobody saw it: the only place it lived was prose in a verification note, and the one command everyone reads at a stop point did not look there.

**Independent test**: In a scratch feature with `verification/T002.md` holding `- [ ] Due 2020-01-01T00:00Z — re-check the log` and `- [ ] Due 2099-01-01 — read the 7-day numbers` and a ticked `- [x] Due 2020-01-02T00:00Z — done`, `dkify stage status` lists the first as overdue and the second as due, and not the third; `--json` carries the same in a `due` list; the exit code and the Next action line are unchanged.

**Acceptance scenarios**:

1. **Given** a verification note with open due lines, **When** `dkify stage status` runs, **Then** it lists each with its task id, time and text, the overdue ones marked, before the Next action line.
2. **Given** a due line whose time cannot be read, **When** status runs, **Then** it is listed with its text and marked unreadable, not dropped.
3. **Given** due lines in notes of tasks outside the current stage (a re-check after an earlier stage closed), **When** status runs, **Then** they are listed too.
4. **Given** any of the above, **When** status runs, **Then** its exit code is what it would have been without them, and the JSON result stays the last line of `--json` output.

### US2 — Stage status says when the build plan or the stage file is behind tasks.md (P1)

When `tasks.md` gains rows that `build-plan.md` does not name, or that no stage's task range contains (a review row added mid-build, as `/dk-build` does), `dkify stage status` names those rows and the command that catches up.

**Why this priority**: #757's second observation. A build plan that misses a row assigns it no lane and no review; a row outside every stage is never checked by any stage close (reproduced: the new row did not appear in `stage status` at all).

**Independent test**: With `build-plan.md` naming T001 and T002, a stage range `T001-T002` and a new row T003 in `tasks.md`, `dkify stage status` says the build plan does not name T003 (fix: `/dk-analyze --for-build`) and that T003 is in no stage (fix: `/dk-stage replan`); with T003 named in both, it says neither.

**Acceptance scenarios**:

1. **Given** `build-plan.md` exists and `tasks.md` has a task id it does not name, **When** status runs, **Then** it names those ids and the fix.
2. **Given** no `build-plan.md`, **When** status runs, **Then** it says nothing about a build plan (features built without `/dk-build` have none).
3. **Given** a task id that no stage's task range contains, **When** status runs, **Then** it names it and the fix.
4. **Given** only ticks changed in `tasks.md` since the build plan was written, **When** status runs, **Then** it does not call the plan stale.

### US3 — A project with no enforcing tag hears it before `dkify check` fails (P1)

A developer who has just run `dkify init`, or has every tag inactive, is told in the agent context and by `dkify doctor` that `dkify check` fails its tags leg until an error-severity tag is active, with the two ways out: add one, or set `check.require_tags = false` on purpose.

**Why this priority**: #758. The context said the opposite of what check does; the first anyone heard of it was a red CI check after six stages of work.

**Independent test**: In a fresh `dkify init` project, AGENTS.md's principle-tag section and `dkify doctor` both name the failing tags leg and both fixes; with `check.require_tags = false` neither does; with one active error-severity tag neither does; `dkify check` still fails its tags leg on the fresh project.

**Acceptance scenarios**:

1. **Given** no active error-severity tag and `check.require_tags` not false, **When** sync renders the AGENTS block, **Then** the principle-tag section says `dkify check` fails until one is active, and how to add one or opt out.
2. **Given** tags configured but none active, **When** sync renders, **Then** the section says no tag is active instead of showing an empty table.
3. **Given** only warn-severity tags active, **When** sync renders, **Then** the table is kept and the same sentence follows it.
4. **Given** the same condition, **When** `dkify doctor` runs, **Then** it reports one warning with both fixes.
5. **Given** any project, **When** `dkify check` runs, **Then** its tags leg behaves exactly as today (FAIL on zero tags with `require_tags` true, SKIP with false).

### US4 — The skills write and read the signals (P2)

`/dk-stage defer … operator-sign-off` records a time-based re-check as a due line; `/dk-build` checks the tags leg before any code, reports due items and stale signals at a sign-off stop, and re-runs the build plan when status says it is stale; `/dk-constitution` says what happens when it ends with no enforcing tag.

**Why this priority**: the CLI can only list what is written in its grammar, and #758's build ran for six stages because no step looked.

**Independent test**: The skill bodies name the due-line grammar (`/dk-stage`), the tags preflight and the status signals (`/dk-build`), and the zero-tag consequence with both fixes (`/dk-constitution`); every body stays within the 9 KiB lint.

**Acceptance scenarios**:

1. **Given** an operator-sign-off deferral with a time-based follow-up, **When** an agent follows `/dk-stage defer`, **Then** the verification note gets a `- [ ] Due <UTC time> — <what>` line.
2. **Given** a project whose `dkify check` fails its tags leg for want of a tag, **When** `/dk-build` starts, **Then** it stops before any code and asks.
3. **Given** `/dk-constitution` ends with no active error-severity tag, **When** it reports, **Then** it says `dkify check` will fail and offers both fixes.

### Edge cases

- A due line in a verification note of a task that is no longer in `tasks.md`: listed with its file's task id (the note still exists).
- A date-only due (`2026-10-20`): due at the end of that UTC day.
- A due time with an offset (`+02:00`): read as written and compared in UTC.
- `- [X]` (capital) counts as done.
- No `verification/` directory, no due lines, no `build-plan.md`: status output is exactly today's.
- `build-plan.md` mentions an id in prose that `tasks.md` no longer has: not a staleness signal (only ids missing from the plan count).
- `build-plan.md` names a range (`T010-T017`, as `/dk-stage` ranges are written): every id in it counts as named.
- `tasks.md` with no stage-status.md: unchanged (status already exits 3).
- Tags present with `active = false` on all, or only `severity = "warn"`: treated as zero enforcing tags, as `check`'s tags leg already does.
- `check.require_tags = false`: no AGENTS sentence, no doctor warning, check's leg SKIPs (unchanged).

## Requirements

### Functional requirements

- **FR-001**: `dkify stage status` MUST read every `verification/*.md` in the feature directory and list each open due line (`- [ ] Due <time> — <text>`) with its task id (the file's stem), the time as written, the text and whether it is overdue; done lines (`- [x]`/`- [X]`) are not listed. *(US1)*
- **FR-002**: A due line whose time is not an ISO 8601 date or date-time MUST be listed as unreadable, not dropped. *(US1)*
- **FR-003**: The due list MUST appear in `--json` (`due`) and in the human output before the Next action line, which stays the last line. *(US1)*
- **FR-004**: When `build-plan.md` exists in the feature directory, status MUST name every task id in `tasks.md` that `build-plan.md` does not mention, singly or inside a range (`build_plan_missing`), with the fix `/dk-analyze --for-build`; with no `build-plan.md` it MUST say nothing about one. *(US2)*
- **FR-005**: Status MUST name every task id in `tasks.md` that no stage's task range contains (`unstaged`), with the fix `/dk-stage replan`. *(US2)*
- **FR-006**: None of FR-001–FR-005 MAY change `stage status`'s exit code, its existing JSON fields, or make anything but the result the last line of `--json` output. *(US1, US2)*
- **FR-007**: When no active error-severity tag exists and `check.require_tags` is not false, the AGENTS block's principle-tag section MUST say that `dkify check` fails its tags leg until one is active, and name both fixes (`/dk-constitution` or `dkify constitution recommend`; `dkify config set check.require_tags false` when the project has none on purpose); with tags configured but none active it MUST say so instead of rendering an empty table. *(US3)*
- **FR-008**: `dkify doctor` MUST report one warning in the FR-007 condition, with the same fixes, as a typed `Finding` with the stable code `doctor.tags-unenforced` (warning, requires-choice). `doctor.collect()` returns it and prints nothing. A guided upgrade must not mark a tag-less consumer project `failed` because of it (handling per N1, Nick's decision). *(US3)*
- **FR-009**: `dkify check`'s tags leg MUST keep its behaviour (FAIL on zero enforcing tags with `require_tags` true, SKIP with false). *(US3)*
- **FR-010**: `/dk-stage`'s defer mode MUST tell the agent to record a time-based follow-up of an operator-sign-off as a due line in the FR-001 grammar, and the stage-status template's comment MUST name that grammar. *(US4)*
- **FR-011**: `/dk-build` MUST, before any code, stop and ask when `dkify --json check`'s tags leg fails for want of a tag; at an operator-sign-off stop, report status's due items and stale signals; and re-run its build plan when status names rows the plan does not. *(US4)*
- **FR-012**: `/dk-constitution` MUST, when it ends with no active error-severity tag, say that `dkify check` fails its tags leg and offer both fixes. *(US4)*
- **FR-013**: The feature MUST fit `CORE_LINES` = 18,350 at every commit (it nets about +28; funded per N2 of the 2026-10-23 re-baseline: its base carries the shared trim PR, and it has no payback row), and every skill body stays within 9 KiB. *(all)*

### Key entities

- **Due item**: one open line in a feature's verification note: task id, time (as written and as UTC), text, overdue flag.
- **Stale signal**: a task id the build plan does not name, or that no stage contains, with the command that catches up.
- **Enforcing tag**: an active tag with severity `error` (what `check`'s tags leg runs).

## Success criteria

- **SC-001**: #757's situation (an overdue re-check in `verification/T002.md`, a review row added after `build-plan.md`) is reported by `dkify stage status` in both human and JSON output, pinned by an acceptance test with a planted overdue and a planted future item.
- **SC-002**: #758's situation (fresh `dkify init`, no tag) gets the failing-leg sentence in AGENTS.md and one doctor warning; adding one error-severity tag or setting `check.require_tags = false` removes both; `dkify check` still fails the fresh project.
- **SC-003**: The plane plugin's stage-status contract test and the existing stage, check and doctor tests pass unchanged.
- **SC-004**: `src/dkify`'s non-blank Python line count stays at or below `CORE_LINES` = 18,350 (18,324 on `427a8b4e`; record the measured count); every skill body is at most 9,216 bytes.

## Assumptions

- The feedback text of both issues is cut at about 300 characters; the rest of each expectation is read from the triage comments and the reproductions (research.md R0).
- `/dk-analyze --for-build` names every task in `build-plan.md` (its body says the plan holds each task's starting lane), so a task id missing from the plan is a reliable staleness signal.
- Agents write verification notes; dkify only reads them. Notes written before this feature have no due lines and are listed as nothing.

## Clarifications

### Session 2026-10-21

- Q: What marks a dated item in a verification note? Options: (A) a checkbox line `- [ ] Due <ISO time> — <what>`, ticked when done; (B) one `**Due**:` field per note; (C) find dates in free text. → A: (A) (source: assumption) — a note can hold several follow-ups (24 h, 7 days), each needs a done state, and checkbox rows are the grammar `tasks.md` already uses; (B) holds one date and no done state; (C) cannot tell a deploy time from a due time (#757's note has both).
- Q: Which notes are read? → A: every `verification/*.md` in the feature (source: assumption) — a post-deploy re-check usually outlives the stage that deferred it.
- Q: How is "build-plan.md is older than tasks.md" decided? Options: (A) task ids in `tasks.md` that `build-plan.md` does not mention; (B) last-commit time; (C) file mtime. → A: (A) (source: assumption) — every `task verify` commits the tick in `tasks.md`, so (B) calls every plan stale after the first task; (C) changes on checkout and clone. Edits to an existing row's lane are not caught; recorded in research.md R3.
- Q: Do the signals change `stage status`'s exit code? → A: no (source: assumption) — `/dk-build`, the plane plugin's stage view and its contract test read status and expect exit 0 on a valid file; the signals are information for the reader.
- Q: Does #758 change `dkify check`? → A: no (source: assumption, matching the 2026-10-21 triage) — zero-tag fail-closed is intended and tested (`tests/unit/test_check.py`); the fix is the context text, a doctor warning and the skill preflights.
- Q: Is the doctor finding a warning (doctor exits 1) or an info note? → A: a warning (source: assumption) — the condition makes `dkify check` fail, which is at least as serious as doctor's existing "no workflow runs `dkify check`" warning; a project that opted out (`require_tags = false`) never sees it.
- Q: Does `dkify init`'s closing line change? → A: no (source: assumption) — it already says "Next: /dk-constitution"; the AGENTS block and doctor carry the consequence, and `scaffold.py` is being changed by feature 824.
