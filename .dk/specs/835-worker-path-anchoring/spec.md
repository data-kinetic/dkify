# Feature specification: Swarm workers' edits stay in their worktree

**Feature**: `835-worker-path-anchoring`   **Branch**: `835-worker-path-anchoring`   **Created**: 2026-10-26
**Input**: data-kinetic/dkify#840 (feedback incident, dkify 3.10.0, 2026-10-22): "swarm workers' edit/write tools resolve basename/relative paths against the lead checkout instead of the worktree, so worker edits leak into main (git shows main deleted/modified) while the worktree reports 0 changed files." Owner instruction (Philipp, 26 Oct): reproduce first, then fix, and check the interplay with #910's wave guard. Stacked on 828 Stage 1 (#910).

## What the reproduction shows

A worker is told its absolute worktree path, but a file tool called with a relative path or a bare file name resolves it against the session's working directory, which for a subagent is the lead's checkout. dkify cannot change how the tool resolves. After #910, the plan gate blocks that edit when the file is one a lane declares (the hook resolves a relative path against the payload's cwd, as the tool does), but:

1. the block message is written for a lead ("a lead edit here conflicts at merge ... wait for the merge"), so a worker that hits it is told nothing about the path that would have worked;
2. an edit to a file no lane declares is not blocked and leaves the worker's worktree untouched (0 changed files) and the lead's checkout modified;
3. nothing at report or merge notices that a lane reported done with an empty diff while the lead's tree changed a file that lane declares.

## User scenarios

### US1 — A blocked worker is told where its file is (P1)

**Acceptance scenarios**:

1. **Given** a live lane that declares `src/a.py` and a PreToolUse payload whose cwd is the lead checkout and whose path is `src/a.py`, **When** the plan gate runs, **Then** it blocks (exit 2) as today, and the message also gives the absolute path `<lane worktree>/src/a.py` and says a relative path or bare file name resolves against the lead's checkout.
2. **Given** the same edit with the lane's absolute worktree path, **Then** nothing is blocked (unchanged).

### US2 — A leak is noticed at report time (P1)

**Acceptance scenarios**:

1. **Given** a lane that reports `done` with no changed file in its worktree while the lead's checkout has an uncommitted change to a file that lane declares, **When** `swarm report` runs, **Then** it still records the report and prints one warning naming the file and saying the edit landed in the lead checkout, with the command to see it (`git status`) and the lane's worktree path.
2. **Given** a lane whose worktree has changes, or a lead tree with no change to the lane's declared files, **Then** no warning.

### US3 — Workers are told to use absolute paths (P1)

**Acceptance scenarios**:

1. **Given** `swarm prepare`, **When** a brief is written, **Then** it states that file tools must be given the absolute path inside the worktree because a relative path or bare file name resolves against the lead's checkout.
2. **Given** `dk-worker.md` and `dk-swarm.md`, **Then** each states the same rule in one sentence, within the 9 KiB command-body cap.

### Edge cases

- The guard stays silent on any error; the report warning never changes the report's exit code or what is recorded.
- A file the lead changed on purpose before the wave (committed) is not a leak: only uncommitted changes to a declared file count.
- Codex and OpenCode workers: the same absolute-path rule applies; the hook path resolution already honours a payload `workdir`.

## Requirements

- **FR-001**: The wave guard's block message MUST include the absolute path of the declaring lane's worktree for the blocked file and the relative-path rule. *(US1)*
- **FR-002**: `swarm report` MUST warn, once per report, when the lane's worktree has no changed file and the lead checkout has an uncommitted change to a file the lane declares; it MUST NOT change the recorded outcome or exit code. *(US2)*
- **FR-003**: The worker brief, `dk-worker.md` and `dk-swarm.md` MUST state the absolute-path rule. *(US3)*
- **FR-004**: No doctor code, no configuration key, no new dependency; `src/dkify` within `CORE_LINES`; interactions with #910's active-wave record are read-only (no schema change). *(all)*

## Success criteria

- **SC-001**: T002's tests fail on #910's head (their markers removed) for the message, the report warning and the brief, and passes on this branch.
- **SC-002**: Estimate +12 core lines; the feature stays within `CORE_LINES` with the queue.
- **SC-003**: The full gate passes.

## Assumptions

- The hook cannot tell a worker from a lead (the payload carries no agent role), so the message speaks to both: it keeps the lead wording and adds the worker's path.
- An edit to an undeclared file cannot be blocked without knowing the actor; the report-time warning is the detection (US2).

## Clarifications

### Session 2026-10-26

- Q: Fix the tool's path resolution? → A: No, dkify does not own the tools; it makes the right path obvious at the moment of failure, in the brief, and notices the leak. (source: assumption)
- Q: Block lead-checkout edits to undeclared files during a wave? → A: No: it would block the lead's own legitimate work and the hook cannot tell the actor. (source: assumption)
