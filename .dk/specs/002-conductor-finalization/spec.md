# Feature: conductor-finalization

## Summary

Finalize the `dk.conductor` command into dkify's command catalog so it can be trusted
to run a real feature end-to-end. This ships the six harness gaps (G1–G6) observed
while running the conductor on the `009-prod-api-reconciliation` delivery — work-loss
on deferred tasks, lost blocker notes, false "done" results, stale deferral reasoning,
confusing batch interruption, and untrustworthy swarm scheduling — and registers the
command with the profile/check tooling.

## User Scenarios & Testing

### US-1: Preserve completed work when a task is deferred or blocked (P1)

**As a** conductor operator running a long feature,
**I want** the code half of a deferred/blocked task to survive in the repo,
**so that** completed work is not re-done in a later session.

**Acceptance Scenarios:**

```gherkin
Given a task whose outcome is "deferred" or "blocked"
And the agent produced a real diff (e.g. files changed, tests passing)
When the outcome is recorded and any scoped rollback runs
Then the real diff remains committed to the branch
And the task is recorded as deferred/blocked with a commit sha
And the task is NOT marked done and does NOT tick its task row

Given a task whose outcome is "deferred" or "blocked"
And the agent produced no real diff (nothing changed)
When the outcome is recorded
Then no empty commit is created
```

**Edge Cases:**
- Task text bundles a branch-time deliverable with an externally-gated second half
  (live verify, credential/switchover). The code half must be preserved and the gate
  carried as a sub-blocker rather than discarding the whole task.
- The preserved commit must still carry correct author attribution and the Dkify
  trailer block.

### US-2: Persist blocker notes across rollback (P1)

**As a** conductor operator,
**I want** the blocker notes an agent writes to `memory/blockers.md` to survive a
scoped rollback,
**so that** I do not have to re-derive blockers from result JSON.

**Acceptance Scenarios:**

```gherkin
Given an outcome of "deferred" or "blocked" that records a blocker
When the task's scoped rollback runs
Then memory/blockers.md still contains the recorded blocker entry
And the blocker is referenced by its identifier (e.g. B001)
```

### US-3: Reject a "done" result with no implementation (P1)

**As a** conductor operator,
**I want** a code task that only touched pipeline/task files to be treated as NOT done,
**so that** an empty "done" cannot pollute the ledger or pass gates vacuously.

**Acceptance Scenarios:**

```gherkin
Given a code task reports "done"
And the only files touched are pipeline/task files (tasks.md, conductor-status.md, memory/*)
When the result is recorded
Then the task is NOT recorded as done
And it is flagged for a retry or corrected outcome

Given a task declares a specific file it is expected to write
And that file is absent from the result
When the result is recorded
Then the task is NOT recorded as done
```

**Edge Cases:**
- Genuinely doc-only tasks may be whitelisted; the whitelist must be explicit and
  narrow so it cannot be used to launder a code task.

### US-4: Ground deferral decisions in ledger state (P2)

**As a** task agent deciding whether to defer,
**I want** the current task-state summary (which sibling tasks are done/deferred) in my
context,
**so that** a deferral is decided against ground truth, not stale task text.

**Acceptance Scenarios:**

```gherkin
Given a task whose sibling was completed in a prior session (committed and ticked)
When the agent evaluates whether to defer
Then the agent's context reflects the sibling as done
And the agent does not cite the sibling as still-pending

Given a task whose dependency is genuinely not landed
When the agent evaluates whether to defer
Then the agent's context reflects the dependency as not done
And deferral is justified against that state
```

### US-5: Make batch interruption resumable and documented (P2)

**As a** conductor operator running a multi-task batch,
**I want** an interrupted batch to read as resumable, not failed,
**so that** I can safely re-run the same command and have landed tasks skipped.

**Acceptance Scenarios:**

```gherkin
Given a batch of tasks is interrupted mid-run
When the parent record is written
Then the parent outcome is "interrupted" (not "no_result")
And an explicit resume line is shown (run the same command; completed tasks are skipped)

Given an interrupted batch is re-run with the same --task list
When it completes
Then already-landed tasks are skipped and only pending tasks execute
And no task is executed twice
```

**Edge Cases:**
- The recommended long-run flag (e.g. `--keep-going`) is named in the conductor's
  delegation documentation.

### US-6: Support declared task dependency edges for waves (P3)

**As a** conductor operator deciding between sequential and swarm execution,
**I want** tasks to be able to declare semantic dependencies beyond file conflicts,
**so that** graph waves reflect plan ordering and swarm is trustworthy.

**Acceptance Scenarios:**

```gherkin
Given tasks declare a dependency (task A must land before task B)
When waves are computed
Then A is scheduled in an earlier wave than B
And a dependency-invalidating wave (e.g. verify-before-trigger, test-before-code)
is not proposed

Given a feature declares no dependencies
When waves are computed
Then current behavior is unchanged
```

### US-7: Register the conductor in the command catalog (P1)

**As a** dkify user,
**I want** `dk.conductor` listed by the profile/check tooling,
**so that** the command is discoverable and its recipe regeneration passes checks.

**Acceptance Scenarios:**

```gherkin
Given the conductor command body is added to the catalog
When `dkify profile show` runs under the dev profile
Then dk.conductor is listed

Given the command is registered
When the recipe regeneration check runs
Then the check passes without error
```

## Requirements

### Functional Requirements

- **FR-001**: A deferred or blocked task whose agent produced a real diff preserves
  that diff as a committed change (no task tick) and records the outcome with a commit
  sha. ("Real diff" = at least one touched file outside the shared pipeline-path
  predicate, per Clarifications Q1; the commit excludes pipeline/task files and gates are
  not run on this path, per Q2.)
- **FR-002**: A deferred or blocked task with no real diff produces no commit.
- **FR-003**: A task that bundles a branch-time deliverable with an externally-gated
  second half may report the code half as complete and carry the gated half as a
  sub-blocker, without discarding the completed half.
- **FR-004**: Blocker notes written by an agent survive a scoped rollback and are
  referenced by their blocker identifier.
- **FR-005**: A code task whose result touches only pipeline/task files is not recorded
  as done; the pipeline flags it for retry or correction. (Rejected BEFORE tick/commit:
  a non-done `rejected` outcome is recorded and `rollback_scoped` runs — Q5.)
- **FR-006**: A code task that declares an expected output file is not recorded as done
  unless that file is present in the result.
- **FR-007**: Doc-only tasks may be explicitly whitelisted from FR-005. (Whitelist is
  declared per-task via an explicit `[docs]` marker in the tasks.md row — Q5.)
- **FR-008**: A task agent's context includes a current task-state summary of which
  sibling tasks are done/deferred, sourced from the ledger.
- **FR-009**: An interrupted batch is recorded with outcome "interrupted" and displays
  an explicit resume instruction (run the same command; completed tasks are skipped).
- **FR-010**: Re-running an interrupted batch's task list skips already-landed tasks
  and does not execute any task twice. ("Already-landed" is read from the LEDGER, not
  the `[x]` tick: a task is landed iff the ledger holds a recorded outcome
  (`done`/`deferred`/`blocked`) for it in this feature — Q3.)
- **FR-011**: A task may declare explicit dependency edges (e.g. `depends_on` /
  `blocked_by`) that constrain wave scheduling; absent declarations, wave computation
  is unchanged. (Edges are declared via the existing `[needs:…]` marker in tasks.md;
  a declared edge that would force an invalid order is surfaced as a diagnostic error,
  not silently reordered — Q4.)
- **FR-012**: The `dk.conductor` command body is added to the command catalog and is
  listed by `dkify profile show` under the dev profile.
- **FR-013**: The conductor's recipe regeneration passes `dkify check` without error.
- **FR-014**: The conductor documentation names the recommended flag for long
  multi-task runs (e.g. `--keep-going`) in its delegation table.
- **FR-015**: All pipeline changes in this feature are covered by unit tests
  (deferred-with-diff commits, blockers.md preservation, empty-done rejection).

### Key Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| Task outcome | Result recorded for one task execution | outcome (done/deferred/blocked/interrupted/rejected), commit_sha, files_touched, blocker refs |
| Ledger | Append-only log of task results and next-action state | outcome, commit_sha, timestamps; Outcome union must add `deferred`, `interrupted`, `rejected` |
| Blocker | A recorded obstacle referenced across sessions | identifier (e.g. B001), notes |
| Task dependency edge | Declared ordering between tasks | depends_on / blocked_by |
| Task-state summary | Snapshot of sibling task outcomes injected into agent context | per-task done/deferred flags |

## Success Criteria

- **SC-001**: No completed code work is lost to a deferred/blocked outcome and
  subsequent rollback across a full feature run (verified by presence of the commit
  sha and diff in the branch).
- **SC-002**: Blocker notes written during a run remain present in
  `memory/blockers.md` after the run finishes, including after a scoped rollback.
- **SC-003**: No empty code-diff "done" result is recorded for a code task across a
  full feature run; any such attempt is rejected or flagged.
- **SC-004**: A deferral decision never cites a sibling task as pending when the ledger
  shows it done.
- **SC-005**: An interrupted batch is labeled "interrupted" and re-running the same
  command resumes without duplicate execution or data loss.
- **SC-006**: Wave scheduling respects declared task dependencies (no
  verify-before-trigger or test-before-code ordering when a dependency is declared).
- **SC-007**: `dkify profile show` lists `dk.conductor` and `dkify check` passes with
  the registered command.
- **SC-008**: All G1/G2/G3 pipeline changes ship with passing unit tests.

## Assumptions

- The six gaps (G1–G6) described in the field notes are the full set of changes for
  this feature; G6 is treated as a follow-up that may land later, but its behavior is
  specified here so it is not lost.
- The conductor's canonical command body already exists and needs only registration
  plus the pipeline/runtime changes described, not a rewrite of its recommend-first
  loop, which is confirmed to work.
- Agent commits must continue to satisfy the project's attribution and trailer rules
  (author `Dkify by Data Kinetic`, Dkify trailer block, no third-party tool trailers).
- The existing sequential/parallel execution path (gated commits, rollback) remains
  the mechanism; this feature changes outcome handling and state preservation, not the
  commit/gate mechanism itself.

## Clarifications

### Session 2026-09-08

Resolved by `/dk.clarify` against the live harness (no interactive user present); each
entry records the ambiguity, the options weighed, and the chosen resolution. Chosen
resolutions are reflected in the affected FRs below.

- **Q1 — Definition of "real diff" (shared predicate).** US-1/FR-001 preserve a deferred
  task's "real diff", while US-3/FR-005 reject a "done" that touched only pipeline/task
  files, but the spec never defines the boundary. Options: (a) one shared
  `PIPELINE_PATHS` predicate reused by both paths; (b) separate hardcoded lists per path;
  (c) an extension heuristic (.py/.ts/.go). **A: (a).** A "real diff" is one that touches
  at least one file outside the shared pipeline-path set (reusing the existing
  `_PIPELINE_ARTIFACT_DIRS`: `.dk/specs/`, `.dk/graph/`, `.dk/memory/`, `.dk/plans/`,
  `.dk/bugs/`, `.dk/packs/`). Both paths use the one predicate so they cannot disagree.

- **Q2 — Deferred/blocked commit contents and gates.** When a deferred/blocked task has a
  real diff and is preserved as a commit (FR-001), what rides in the commit and are gates
  run? Options: (a) commit only the real non-pipeline diff, leave `tasks.md`/`blockers.md`
  untracked, no tick, no gates; (b) commit everything including pipeline files; (c) run
  gates then commit. **A: (a).** Pipeline/task files stay out of the commit, the row is
  not ticked, and gates are NOT run on the defer path — the external blocker is itself why
  the task did not finish, so a green-gate requirement is meaningless until it closes.

- **Q3 — Resume/skip for landed deferred/blocked tasks.** US-5/FR-010 say a re-run skips
  "already-landed" tasks, but US-1/FR-001 say deferred/blocked tasks are never ticked, so
  `[x]` alone cannot mark them landed. Options: (a) consult the LEDGER — a task is landed
  iff the ledger holds a recorded outcome (`done`/`deferred`/`blocked`) for it in this
  feature; (b) add a new tick marker (`[~]`); (c) re-execute deferred tasks on resume.
  **A: (a).** The ledger is the record (as `implement.py` already declares); `interrupted`
  batches have no landed tasks for the un-executed remainder. Rejected: marker syntax
  churn, and re-execution violates "no task executed twice".

- **Q4 — US-6 scope.** The graph already parses declared `[needs:…]` edges from `tasks.md`
  and `graph.waves()` already topologically orders and detects cycles; "test-before-code /
  verify-before-trigger" is stated intent, not an existing mechanism. Options: (a) tests +
  verification that declared edges are honored and absent declarations are unchanged, with
  a diagnostic guard surfacing invalid-order edges; (b) build a new wave engine; (c) no
  new work (already satisfied). **A: (a).** No new wave engine; reuse existing
  `GRAPH-MISSING-DEP`/cycle diagnostics so a declared edge that forces an invalid order is
  surfaced as an error rather than silently producing a bad wave.

- **Q5 — Empty-done rejection timing and doc-only whitelist.** When a code task reports
  done touching only pipeline files (FR-005), is it rejected before or after tick/commit,
  and how is the FR-007 doc-only whitelist declared? Options: (a) reject BEFORE tick/commit
  — record a non-done `rejected` outcome, `rollback_scoped`, no tick, whitelist per-task
  via an explicit `[docs]` marker; (b) reject after commit then untick; (c) global
  `.dk/config.yaml` whitelist. **A: (a).** Rejection happens before the ledger/tree is
  polluted; the whitelist is per-task and explicit so it cannot launder a code task.

*Populated by `/dk.clarify` sessions.*
