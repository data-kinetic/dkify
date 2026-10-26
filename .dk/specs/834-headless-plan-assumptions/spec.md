# Feature specification: Headless /dk-plan answers open markers as assumptions

**Feature**: `834-headless-plan-assumptions`   **Branch**: `834-headless-plan-assumptions`   **Created**: 2026-10-26
**Input**: data-kinetic/dkify#802 (DKOSPLAT-122), review question "Headless `/dk-plan`": in all six note-writing runs of the grounding comparison `/dk-plan` ended successfully with no `plan.md`, because step 2 stops and names open `[NEEDS CLARIFICATION]` markers and nobody can answer. `/dk-auto` already answers them as recorded assumptions. Owner ruling, Philipp, 2026-10-25 (K2, question UI): headless `/dk-plan` answers open markers as recorded assumptions, as `/dk-auto` does, instead of ending with no plan; dkify #809 (the feature rename) stays as merged. Skill text only: no `src/dkify` change.

## User scenarios

### US1 — A headless /dk-plan with an open marker still writes the plan (P1)

A planning run started with `claude -p "/dk-plan"` (or any run with no person to ask) finds `[NEEDS CLARIFICATION]` in `spec.md`. Today it names the markers, stops, and the run ends "successfully" with no `plan.md`. It should answer each marker with the recommended reversible option, record it, and plan.

**Why this priority**: a successful exit with no plan is a silent failure for every automated planning run (#802 saw it six times of six).

**Independent test**: a scratch project with a spec holding one open marker; run `/dk-plan` headless; read the directory and the last output line.

**Acceptance scenarios**:

1. **Given** a spec with an open marker that is ordinary and reversible and a run with no person to answer, **When** `/dk-plan` runs, **Then** `plan.md` exists, the marker is gone from `spec.md`, and `## Clarifications` holds an entry for it ending `(source: assumption)` with a one-line rationale.
2. **Given** an open marker that needs facts only a person has (scope, security or UX that cannot be reversed cheaply, or a decision that is irreversible or outside the spec), **When** it runs headless, **Then** it does not answer it and does not write `plan.md`: the item stays `Pending` in `## Clarifications`, and the output ends with a `Stopped:` line naming the marker and why a person is needed, exactly as `/dk-auto` step 7 stops. Ordinary markers answered earlier in the same run stay recorded.
3. **Given** an interactive run (a person can answer), **When** a marker is open, **Then** the behaviour is unchanged: it stops and names them for `/dk-clarify`.
4. **Given** any headless run that answered markers, **When** it ends, **Then** its output says how many assumptions it made and where they are listed.

### US2 — The behaviour is checked, not trusted (P1)

**Why this priority**: the failure was invisible; the fix must be provable by a run that would have failed before.

**Acceptance scenarios**:

1. **Given** `scripts/headless_plan_check.py`, **When** it runs `claude -p "/dk-plan"` in a fresh scratch project with an open marker, **Then** it exits 0 only if `plan.md` exists, no open marker remains answered-away unrecorded, and every answered marker has an assumption entry; on main's `dk-plan` it exits 1 with "no plan.md".
2. **Given** planted failures (no plan with no `Stopped:` reason, plan without the assumption record, marker still open and plan written, a Pending item answered as an assumption, a plan written while a person-only item is Pending), **When** the check's `check()` runs on them, **Then** each fails with its own message.

### Edge cases

- The run has a person available but chose a headless flag anyway: the skill cannot tell, so "no person to answer" means the harness gives no way to ask (no question tool, or `-p`/`exec` mode); when in doubt a run asks.
- `## Clarifications` missing from `spec.md`: the section is created.
- `[NEEDS RESEARCH]` markers (plan's own, step 4) are unchanged: research resolves them.
- `spec.md` is otherwise never changed by `/dk-plan`; only `## Clarifications` may gain entries.

## Requirements

### Functional requirements

- **FR-001**: `/dk-plan` step 2 MUST, when no person can answer, answer each open ordinary `[NEEDS CLARIFICATION]` marker with the recommended reversible option, record it under `## Clarifications` with `(source: assumption)` and a one-line rationale, remove the marker, and continue. *(US1)*
- **FR-002**: It MUST NOT answer a marker that needs facts only a person has: it leaves it `Pending`, writes no `plan.md`, and ends its output with a `Stopped: <the marker and why a person is needed>` line, the way `/dk-auto` step 7 and `/dk-plan` step 2 stop today. *(US1)*
- **FR-003**: Interactive behaviour (stop, name the markers, `/dk-clarify` first) MUST be unchanged. *(US1)*
- **FR-004**: `/dk-plan`'s output MUST report the assumption count when it made any, and the Rules MUST allow `## Clarifications` entries as the one `spec.md` edit. *(US1)*
- **FR-005**: `scripts/headless_plan_check.py` MUST provide a pure `check(project_dir) -> list[str]` and a live runner that refuses to start without `--live` and a cost cap, and MUST read only counts and file presence from the run's output. *(US2)*
- **FR-006**: No `src/dkify` change, no doctor code, no configuration key; the rendered `dk-plan` body stays within the 9 KiB command-body budget; `/dk-auto` and `/dk-clarify` text is unchanged. *(all)*

### Key entities

- **Open marker**: a `[NEEDS CLARIFICATION]` text in `spec.md` or a `Pending` clarification that changes scope, security or UX.
- **Recorded assumption**: a `## Clarifications` entry `Q: … → A: … (source: assumption) rationale`.

## Success criteria

- **SC-001**: the live check on this feature's head exits 0 (plan.md and the assumption record); on f87126ed's `dk-plan` it exits 1 with "no plan.md" (`research/live-before.log`, `research/live-after.log`).
- **SC-002**: the guidance tests pass and fail on the pre-change body; the planted-failure tests of `check()` each fail for their own reason.
- **SC-003**: `src/dkify` unchanged (`git diff origin/main -- src/dkify` empty); the full gate passes.

## Assumptions

- Headless means the harness offers no way to ask. The skill text states the test as "no tool to ask a person, or a `-p`/`exec` run"; the live check uses `claude -p`.
- The live runs cost about $1 to $3 each on Sonnet and are made once before and once after, with a cap; they are the proof row's, not the gate's.

## Clarifications

### Session 2026-10-26

- Q: Answer, or exit non-zero, when headless `/dk-plan` meets open markers? → A: Answer them as recorded assumptions, as `/dk-auto` does (Philipp, K2, 2026-10-25). (source: owner)
- Q: Which markers does it not answer, and what then? → A: Those needing facts only a person has, as `/dk-auto` leaves them `Pending`; the run stops with an explicit `Stopped:` line and no plan, as `/dk-auto` step 7 does. (source: owner) Philipp's ruling was "like `/dk-auto`"; `/dk-auto` stops for these, so a plan built around an unanswered person-only question would drift from it. The silent "success" with no plan is what changes: the stop is now named.
- Q: Where does the proof live? → A: A script outside `src/dkify` (like `scripts/ground_cost.py`) with a pure `check()` under unit test and a live runner used once before and once after in the proof row. (source: assumption) A headless model run is too slow and costly for the gate.
