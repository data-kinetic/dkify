# Feature specification: Swarm wave integrity

**Feature**: `828-swarm-wave-integrity`   **Branch**: `828-swarm-wave-integrity`   **Created**: 2026-10-25
**Input**: Three feedback incidents Nick's escalation routed to Philipp on 2026-10-24, planned against origin/main f87126ed (dkify 3.10.1): data-kinetic/dkify#787 (nothing stops or warns a lead who commits to the feature branch or edits `tasks.md` while a wave runs; Nick asked for a recorded wave base plus a hook warning or block, `dkify swarm amend --task T --add-file <path>`, and a tick-plus-declaration `tasks.md` conflict that merges on its own), #873 (swarm merge drops a lane's lead-approved edit to its own row, seen on 008 T077, T080, T088 in waves 49–51), and #783 (the stop-hook nudge handed a live wave back to a human as "three nudges have not moved T170 to T173 (attempts still 0)" while all four lanes were working and two had reported done). no product change (this repository has no `.dk/model/`).

## User scenarios

### US1 — The lead cannot silently break a running wave (P1)

A lead agent prepared a wave and dispatched its workers. While they work, the lead edits a file a lane owns, commits a fix to the feature branch, or edits `tasks.md`. Today nothing says anything; the merge later conflicts, or a lane verifies against a base the lead has moved (#787, dk-alchemy-v3 L014).

**Why this priority**: it is the incident with the widest blast radius: a wrong merge or a lane that verified something other than what lands.

**Independent test**: prepare a wave in a throwaway repository, then call the edit hook as the lead's agent would.

**Acceptance scenarios**:

1. **Given** a prepared wave whose lane T001 declares `a.py`, **When** the lead's agent edits `a.py` in the lead checkout, **Then** the edit is blocked and the message names T001, the run and what to do instead.
2. **Given** the same wave, **When** the lead's agent runs `git commit` (or merge, cherry-pick, rebase, reset, revert, am, pull) in the lead checkout, **Then** the command runs and the agent is told once per session that swarm run R is in flight on this branch from base B and what that means.
3. **Given** the same wave, **When** the lead's agent edits the feature's `tasks.md`, **Then** the edit runs and the agent is told once per session how the merge treats `tasks.md` and that `dkify swarm amend` is the way to change a lane's declaration.
4. **Given** the same wave, **When** a worker edits files inside its own lane worktree, or the lead edits a file no lane declares, **Then** nothing is blocked or said.
5. **Given** the wave has merged or been aborted, **When** the lead edits `a.py`, **Then** nothing is blocked.

### US2 — An approved declaration change survives the merge (P1)

A lane needs a file its row does not declare. The lead approves it. Today the lane edits its own row; the merge keeps the target's `tasks.md`, re-applies the tick and drops the lane's edit with a warning (#873), and there is no command to record the approval (#787 item 2).

**Why this priority**: Nick restores the row by hand after every single-task wave of dk-alchemy-v3 (39 waves, comment on #873); a dropped declaration makes the merged `tasks.md` lie about what a task changed.

**Independent test**: prepare, amend T001, defer another row in the lead, let both lanes finish, merge.

**Acceptance scenarios**:

1. **Given** a prepared wave, **When** the lead runs `dkify swarm amend --run R --task T001 --add-file tests/test_a.py`, **Then** the lane's row declares the file, the run records the amendment, and the lead's edit guard covers the new file.
2. **Given** an amendment would add a file another lane of the run declares, **When** the lead runs amend, **Then** it refuses (exit 2), names that lane and changes nothing.
3. **Given** a recorded amendment and a lead commit that defers T004 mid-wave, **When** the wave merges, **Then** T001's merged row is ticked and declares `tests/test_a.py`, the deferral of T004 is kept, and the tree is clean.
4. **Given** a lane that edited only its own row by hand and a lead that did not touch that row, **When** the wave merges, **Then** the lane's row text is adopted with the tick and the merge output says it adopted it.
5. **Given** a lane and the lead that both changed the same row, **When** the wave merges, **Then** the target's row is kept, recorded amendments are still applied to it, and the lane's other changes are named in a warning, as today.

### US3 — The nudge sees the wave (P1)

During a wave the lead ends its turn while workers run. The stop-hook nudge reads attempts only from the lead checkout, so the wave's rows look untouched: after three nudges it hands back to a human as stalled (#783).

**Why this priority**: a false handoff notifies a person and stops an unattended build that was working.

**Independent test**: a feature with a prepared run, one lane done and one lane still working, and three nudges in its history without progress.

**Acceptance scenarios**:

1. **Given** a prepared wave with an unfinished lane that showed activity within the quiet limit, **When** the stop hook runs, **Then** the nudge holds without a model call, does not count the hold toward `max_consecutive`, and notifies nobody.
2. **Given** the same wave, **When** the nudge packet is built (for a nudge after the wave or `dkify nudge --dry-run`), **Then** no row of the wave is listed as runnable, and the packet shows each lane's state and attempts.
3. **Given** every lane of the wave has finished but the wave is not merged, **When** the stop hook runs, **Then** the wave rail does not hold, so the nudge may tell the lead to merge.
4. **Given** an unfinished lane silent for longer than the quiet limit, **When** the stop hook runs, **Then** the wave rail does not hold and the normal rails decide, so a dead worker still reaches a human.

### US4 — Leads and workers know the rule (P2)

The swarm guidance says what the lead may do during a wave, how a lane's declaration is changed, and what the merge does with `tasks.md`.

**Independent test**: the rendered `dk-swarm` body states the three rules; a planted body without them fails the guidance test.

**Acceptance scenarios**:

1. **Given** the rendered `dk-swarm` command, **When** a lead reads it, **Then** it says not to edit lane files or commit to the lead branch mid-wave, to use `dkify swarm amend` for an approved declaration, and that the merge adopts a lane's own-row edit only when the lead left that row alone.

### Edge cases

- A run prepared by an older dkify has no active-wave record: the guard is silent for it, as today.
- The active-wave record names a run whose `swarm.json` is no longer `prepared` (a crash between merge and clearing the record): the guard treats it as gone and removes the entry.
- The lead checkout switched to another branch mid-wave: the guard applies only while the lead branch is checked out.
- Two features each have a prepared wave: each run's lanes are guarded independently.
- A lane renamed or deleted `tasks.md`: unchanged (the merge keeps that lane, #390).
- `swarm amend` for a lane whose worktree is gone or a task not in the run: exit 2, nothing changed.
- `swarm amend` adding a file the row already declares: nothing changes, exit 0, said so.
- A lane that finished with `done` before it was amended: the amendment is still applied at merge, from the run's record.
- The nudge runs on a feature without stage-status or without any swarm run: unchanged.

## Requirements

### Functional requirements

- **FR-001**: While a wave of a feature is prepared and not merged or aborted, the edit hook MUST block an edit, in the lead checkout on the lead branch, to a path that overlaps a path any lane of that wave declares (including amended paths), naming the task, the run and the remedy. *(US1)*
- **FR-002**: In the same state, the edit hook MUST let a history-changing git command (commit, merge, cherry-pick, rebase, reset, revert, am, pull) and an edit of the feature's `tasks.md` run, and MUST tell the agent once per session per run, naming the run, its base and the consequence. *(US1)*
- **FR-003**: The guard MUST NOT act on edits inside a lane worktree, on paths no lane declares, on another branch, or once the wave is merged or aborted. *(US1)*
- **FR-004**: The guard MUST stay within the hook latency budget: when no wave is active it MAY cost one file-existence check and nothing more. *(US1)*
- **FR-005**: `dkify swarm amend --run R --task T --add-file P` (repeatable `--add-file`) MUST add P to T's declaration in the lane worktree's `tasks.md`, record the amendment in the run, and extend the guard to P; it MUST refuse (exit 2, nothing changed) a task not in the run, a run not prepared, a missing lane worktree, or a path that overlaps another lane's declared paths. *(US2)*
- **FR-006**: The wave merge MUST apply every recorded amendment of a merged task to the target's row, idempotently, in the tick commit. *(US2)*
- **FR-007**: When a lane changed its own row and the target's copy of that row is unchanged since the wave's base, the merge MUST adopt the lane's row text (keeping the tick) and say so; otherwise it MUST keep the target's row and warn with the lane's changes, as today. *(US2)*
- **FR-008**: Lane edits to rows other than its own MUST still be dropped with the existing warning. *(US2)*
- **FR-009**: While a prepared wave of the active feature has an unfinished lane whose last sign of life is within the quiet limit, the nudge MUST hold without a model call, MUST NOT log the hold toward `max_consecutive`, and MUST NOT notify a human. *(US3)*
- **FR-010**: The nudge packet MUST NOT list a row of a prepared, unmerged wave as runnable, and MUST include the wave's run, number and per-lane state and attempt count. *(US3)*
- **FR-011**: When every lane has finished, or every unfinished lane has been silent beyond the quiet limit, the wave rail MUST NOT hold. *(US3)*
- **FR-012**: The `dk-swarm` guidance MUST state the lead's mid-wave rule, the amend command and the merge's own-row rule, within the 9 KiB command-body budget. *(US4)*
- **FR-013**: The change MUST add no doctor code, no configuration key and no new dependency, and MUST keep `src/dkify` within `CORE_LINES`. *(all)*

### Key entities

- **Active-wave record**: per prepared run, the lead branch, base commit, feature, `tasks.md` path and each lane's declared paths; created by prepare, extended by amend, removed by merge and abort.
- **Amendment**: a path added to a lane task's declaration by the lead, recorded in the run.
- **Lane sign of life**: the newest of the run's creation, the lane's board lines and the lane's attempt records.

## Success criteria

- **SC-001**: In the reproduction of #787, a lead edit to a lane's file is blocked (exit 2 naming the task), and a lead commit mid-wave is warned (the run id appears in the hook output); today both are silent (research/repro-787.log).
- **SC-002**: In the reproduction of #787/#873, an amended declaration and a lead deferral both survive the merge with a clean tree; today amend does not exist and the lane's declaration is dropped.
- **SC-003**: In the reproduction of #783, a live wave produces no handoff and no wave row is runnable in the packet; today it hands off as stalled with both rows runnable at 0 attempts (research/repro-783.log).
- **SC-004**: `src/dkify` stays at or below `CORE_LINES` (20,000) and the hook paths still import no YAML; the full configured gate passes on the final head.

## Assumptions

- The guard blocks only edits to lane-declared paths and warns on everything else. Blocking all lead commits would also block the legitimate deferral in the reproduction; warning keeps the lead free and informed.
- Lane workers keep their current brief. The amend command is for the lead; the own-row rule is the safety net for lanes that edit their row by hand, which Nick's lanes already do.
- The quiet limit is one hour since a lane's last sign of life (a fixed constant, no configuration key, FR-013). A worker that has not verified, reported or been prepared within an hour is the case a human should hear about.
- Verify-result reuse when the merged tree equals the verified tree (#787's wider ask) and lane gate concurrency (#870, #846, #832) are not part of this feature.

## Clarifications

### Session 2026-10-25

- Q: Block or warn a lead commit mid-wave? → A: Warn once per session per run; block only edits to paths a lane declares. (source: assumption) A commit to unrelated files (a deferral, a lessons entry) is legitimate mid-wave; an edit to a lane's file always becomes a conflict.
- Q: Where does the hook learn the wave? → A: From one small record under `.dk/runs/` written at prepare and removed at merge and abort, validated against `swarm.json` only when it would act. (source: assumption) Globbing every run directory on each hook call does not fit 80 ms on a repository with dozens of runs.
- Q: Should merge adopt a lane's own-row edit without an amend? → A: Yes, when the target's copy of that row is unchanged since base, and say so in the output. (source: assumption) That is the three-way rule git would apply to the row; it closes #873 without changing what workers do.
- Q: Which stage goes first? → A: Stage 1 = #787 and #873 (guard, amend, merge rule); Stage 2 = #783 (nudge). (source: assumption) Stage 1 is the larger risk and Nick's most frequent hit; Stage 2 is independent code (`nudge.py`) and stacks cleanly.
- Q: How long may a silent lane hold the nudge? → A: One hour since its last sign of life. (source: assumption) Long enough for a premium task between verifies, short enough that a dead worker reaches a human the same session.
