# Feature specification: DK v3 fortnight on dkify 3.5 — every 030 claim made true on the rebuild

**Feature**: `001-dkv3-port`   **Branch**: `001-dkv3-port`   **Created**: 2026-09-29
**Input**: `briefs/00-dkv3-port-to-3.5.md`. Port the release/3.0 feature-030 behaviours (DKOSPLAT-60, -75, -77, -61, -64) to dkify 3.5 spec-first. Where 3.5 removed the subsystem, carry only the in-core half and record the rest as a blocker. Where 3.5 has its own twin of a 3.x defect, fix the twin.

## User scenarios

### US1 — A closed stage carries proof, and the validator can tell proof from a claim (P1) — DKOSPLAT-77 part B

A maintainer closes a stage and wants the closing commit and its CI run recorded next to it. The validator wants every stage's closure derived from that record, so that a ✅ with no proof, or with proof that contradicts it, is reported and fails strict mode.

**Why this priority**: every other Plane move ("merged → Verifying") and the Plane plugin read stage closure; without evidence it is a keystroke.

**Independent test**: record evidence for one stage of a fixture feature, then verify all four closure kinds.

**Acceptance scenarios**:

1. **Given** stage 1 of feature F with its PR merged and `gh` authenticated, **When** evidence is recorded for stage 1 from that PR, **Then** stage-status.md gains one `**Closed by**:` line under Stage 1 (40-hex SHA, CI URL, conclusion, RFC 3339 time, source) and nothing else in the file changes.
2. **Given** the same command in GitHub Actions with an explicit SHA and conclusion, **Then** the CI URL comes from the Actions environment and the source is `actions`, without `gh`.
3. **Given** no `gh` and no manual values, **Then** the command exits 2, names the remedy, and writes nothing.
4. **Given** operator-supplied SHA, URL and conclusion, **Then** the line is recorded with `source: manual`.
5. **Given** the same evidence recorded twice, **Then** the second run changes nothing. **Given** different evidence, **Then** it replaces the line and the old line is printed on stderr.
6. **Given** a ✅ stage whose SHA is on the default branch with conclusion `success`, **Then** its closure is `verified`. With ✅ and no evidence → `claimed`. With a SHA missing locally → `unverifiable` (remedy: fetch). With a SHA off the default branch, or a conclusion other than success → `contradicted`. With no ✅ → `open` (evidence still reported).
7. **Given** any claimed, unverifiable or contradicted stage, **When** strict verification runs, **Then** it exits 1 naming each stage and its reason.
8. **Given** a stage close with a PR, **When** recording evidence fails, **Then** ✅ is not written unless the operator explicitly opts out of evidence.

### US2 — Code edits on non-feature branches need a plan written for this branch (P1) — DKOSPLAT-77 part A

An agent editing code on an ad-hoc branch is blocked until a plan for that branch exists, so "plan before code" is a gate for all code and not only for feature branches.

**Why this priority**: today a code edit off a feature branch is never gated.

**Independent test**: on a `fix/*` branch with no plan changed since the merge-base, a code edit is blocked; adding a plan unblocks it.

**Acceptance scenarios**:

1. **Given** branch `fix/foo`, a plan for another feature on the default branch, and no plan added or changed on this branch, **When** a code file is edited, **Then** the edit is blocked with a message naming the plan path to add.
2. **Given** the same branch and a plan file added on it (committed or untracked), **Then** the edit is allowed.
3. **Given** a feature branch, **Then** today's rule applies unchanged (that feature's plan is required).
4. **Given** no git repository, **Then** the gate keeps today's behaviour and says so once.
5. **Given** the project opts back to the old mode, **Then** behaviour equals today's exactly.

### US3 — One pinned stage view for the Plane plugin and DK-OS (P1) — DKOSPLAT-60 core half, DKOSPLAT-77 S7 core half

The Plane plugin and DK-OS read one machine-readable stage view, with each stage's task ids and closure. It is pinned by a schema, and a core change that drops a consumed field fails core's own tests.

**Why this priority**: the Plane client no longer lives in core, so the stage view is the only contract between them.

**Independent test**: the verification JSON validates against the v2 schema, its v1 projection validates against the frozen v1 schema, and a consumer contract test fails when a consumed field is removed.

**Acceptance scenarios**:

1. **Given** a three-stage feature, **When** the stage view is requested as JSON, **Then** all three stages carry id, title, state, task ids, deferred task ids and closure, and the document validates against the v2 schema.
2. **Given** the frozen v1 schema from release/3.0, **Then** the repo's copy is byte-identical and the view's v1 projection validates against it.
3. **Given** the consumer contract (fields `id`, `title`, `task_ids`, `closure`), **When** one of them is removed from the view, **Then** the contract test fails.

### US4 — The run seam never drops or tears a line (P1) — DKOSPLAT-75 core half

dkify-ops syncs only what core wrote to the run logs, so core must never lose an event or attempt line silently, and must never hand over a torn one.

**Why this priority**: #484's class of failure (a write fails, and an entry is gone with nobody told) exists in 3.5's seam writer.

**Independent test**: inject each fault (an unwritable event log, a large attempt line, a torn lane line) and observe the outcome.

**Acceptance scenarios**:

1. **Given** an unwritable event log, **When** a command emits an event, **Then** one warning names the path and the remedy, and the command's own result is unchanged.
2. **Given** an attempt line larger than the I/O buffer, **Then** it reaches the log in a single append.
3. **Given** a swarm lane whose attempt log ends in a torn line, **When** the lane is mirrored before and after the line completes, **Then** the lead holds that line once and whole.

### US5 — The attribution rule is enforced wherever a commit is made (P1) — DKOSPLAT-61

With dkify attribution on, every commit (made by dkify or by an agent) carries the configured author and trailer once, and no banned phrase in its trailer block. CI fails a PR that slipped past.

**Why this priority**: the rule is parsed and then only partly applied. Adopted 3.x projects lose the author identity entirely.

**Independent test**: plant a banned co-author trailer via each path (dkify commit, agent commit, bypassed hook) and observe that it is stripped, stripped, and rejected, respectively.

**Acceptance scenarios**:

1. **Given** a 3.x attribution rule file, **Then** its author, trailer and banned phrases are read. **Given** a rule file with two identities, **Then** reading it fails naming both, never silently picking one.
2. **Given** a commit message whose trailer block carries a banned phrase, **When** dkify builds any of its commits, **Then** the phrase is removed, the configured trailer appears exactly once, and body prose is left byte-identical (with a warning if it quotes a banned phrase).
3. **Given** attribution on and no hook manager, **When** an agent commits with a banned trailer, **Then** the hook dkify installed rewrites it and warns. **Given** a hook manager (`core.hooksPath`, husky, lefthook), **Then** nothing is overwritten, the line to add is printed, and doctor warns.
4. **Given** a commit range containing a banned trailer, or a PR body containing one, **When** the attribution check runs, **Then** it exits 1 naming the commit, the line and the rule file. **Given** a missing base ref, **Then** it exits 2, never 0.
5. **Given** attribution off, **Then** no hook, no rewriting, and the CI leg is skipped.

### US6 — Context and memory say only what is true (P2) — DKOSPLAT-64

Parallel work never loses memory entries, blocker ids stay unique, the generated context block is never silently overwritten or de-linked, and every enforcement claim the block makes is checked.

**Why this priority**: agents act on the context block and memory files without checking them.

**Independent test**: plant each defect (two lanes appending blockers, an unscoped blocker heading, an edited block, a symlinked context file, an unwired hook) and observe the designed outcome.

**Acceptance scenarios**:

1. **Given** two swarm lanes that each append a blocker to the same memory file, **When** the wave merges, **Then** both lanes merge and the file holds both entries. **Given** overlapping edits, **Then** the lane is aborted as today and the conflict is reported.
2. **Given** a task that adds an unscoped or duplicate blocker heading, **When** the task is verified green, **Then** the heading is renumbered to a task-scoped id and the rewrite is reported.
3. **Given** a hand edit inside the generated block, **When** sync runs, **Then** the edit is kept with a warning naming the override path (forcing backs it up first). **Given** an unedited block, **Then** no warning.
4. **Given** a symlinked context file, **When** sync runs, **Then** the link is neither replaced nor written through, a warning names its target, and doctor reports it.
5. **Given** the attribution rule template, **Then** it states that a squash merge synthesizes a co-author line from the author field, and it still parses to the same author and trailer.
6. **Given** the block claims hooks for an agent whose hooks are not wired, **When** doctor runs, **Then** it reports the unbacked claim.

### Edge cases

- A stage with evidence but no ✅ → `open`, evidence reported.
- A shallow clone without the evidence SHA → `unverifiable`, never `contradicted`.
- No default branch resolvable → strict verification exits 2 naming the cause (a gate that saw nothing is not a pass).
- A plan-gate check whose git call times out → today's behaviour plus one note, never a block of every edit.
- A rule file with no trailer → the finalizer adds nothing and strips only banned lines.
- A memory file conflict where one side deleted lines → not an append, so today's abort applies.

## Requirements

### Functional requirements

- **FR-001**: Recording stage evidence MUST write exactly one `**Closed by**:` line under the named stage and change nothing else. Sources: `gh`, the Actions environment, or manual values marked as such. With no source it MUST exit 2 and write nothing. *(US1)*
- **FR-002**: Every stage MUST have a derived closure: `verified | claimed | unverifiable | contradicted | open`, with the semantics of US1 scenario 6. The default branch is `origin/HEAD`, falling back to the first of `main`/`master` that exists. *(US1)*
- **FR-003**: Strict verification MUST exit 1 on claimed, unverifiable or contradicted stages, naming each one. Non-strict verification reports without failing, except on contradicted. *(US1)*
- **FR-004**: "Closed" for existing consumers (stage status, next, swarm stage scoping) MUST keep meaning "marked ✅". Closure is reported alongside it, never substituted. *(US1, US3)*
- **FR-005**: Closing a stage with a PR MUST record evidence through FR-001, and MUST NOT write ✅ when recording fails unless the operator opts out explicitly. *(US1)*
- **FR-006**: The plan gate MUST, off a feature branch, require a plan (`.dk/plans/*.md` other than README, or `.dk/bugs/*/report.md`) added or changed relative to the merge-base with the default branch, or untracked. The block message MUST name the path to add. *(US2)*
- **FR-007**: The plan gate MUST keep today's behaviour on feature branches, without git, and when the project selects the old mode. It MUST stay within the 80 ms p95 hook budget. *(US2)*
- **FR-008**: The stage view MUST be available as JSON in a v2 shape that is a strict superset of the frozen v1 shape. The v1 schema MUST be a byte-identical copy of release/3.0's. The v2 schema MUST be generated from code and checked for drift. *(US3)*
- **FR-009**: A consumer contract test MUST pin the fields the Plane plugin reads (`id`, `title`, `task_ids`, `closure`). *(US3)*
- **FR-010**: A failed event-log append MUST produce one warning per process naming the path and remedy, and MUST NOT change the command's result. *(US4)*
- **FR-011**: An attempt line MUST reach the attempt log in a single append. *(US4)*
- **FR-012**: Mirroring a lane's logs MUST copy only complete lines, each exactly once. *(US4)*
- **FR-013**: The attribution reader MUST accept the 3.x and 3.5 rule formats, read a banned-phrase list (the file's own, else the defaults), and fail on more than one identity. *(US5)*
- **FR-014**: One message finalizer MUST be used by every commit dkify builds (task commit, attempt ref, swarm merge, blocker, tick). It strips banned phrases from the trailer block only, keeps exactly one configured trailer, and warns on banned phrases in the body. *(US5)*
- **FR-015**: With attribution on and no hook manager, sync MUST install a commit-msg hook in the repository's real hooks directory that runs the finalizer. The hook MUST never block a commit when dkify is absent. *(US5)*
- **FR-016**: An attribution check MUST exist for a commit range and a PR body. It exits 1 on a violation and 2 on an unresolvable range. The CI entry MUST run it as a leg when attribution is on. *(US5)*
- **FR-017**: Doctor MUST report a malformed rule file, several identities, and a hook that is missing or shadowed. *(US5)*
- **FR-018**: Swarm merge MUST resolve conflicts in feature memory files where both sides only appended, and keep today's abort otherwise. *(US6)*
- **FR-019**: Task verification MUST renumber newly added unscoped or duplicate blocker headings with the one allocator, and report it. *(US6)*
- **FR-020**: Sync MUST detect a hand-edited generated block by its recorded hash, keep the block with a warning, and back it up when forced. *(US6)*
- **FR-021**: Sync MUST NOT replace or write through a symlinked context file. Doctor MUST report it. *(US6)*
- **FR-022**: The attribution template MUST carry the squash-merge rationale and parse to the same author and trailer. *(US6)*
- **FR-023**: Doctor MUST check each enforcement claim the generated block makes (hooks wired per agent, the attribution line, active tags runnable) and report any that is unbacked. *(US6)*
- **FR-024**: Each Plane item MUST land as one draft PR titled `[DKOSPLAT-n] … (3.5 port)`. Its exit gate carries a planted violation that fails on `main` and passes on the branch, and its capability-ledger row turns green. *(all)*

### Key entities

- **Stage evidence**: the proof a stage closed. SHA, CI URL, CI conclusion, recorded time, source.
- **Stage closure**: derived per stage from the ✅ mark, the evidence and the local git graph.
- **Stage view (v1/v2)**: the machine-readable stage document. v2 = v1 + closure + evidence + the default branch judged against.
- **Attribution rule**: author identity, trailer block, banned phrases, mode.
- **Enforcement claim**: a statement in the generated block, plus the artifact that backs it.

## Success criteria

- **SC-001**: 0 stages are reported `verified` that are not on the default branch with CI success, across four fixture stages (one per closure kind).
- **SC-002**: 0 code edits are allowed on a non-feature branch without a branch plan (planted violation). Plan-gate p95 is under 80 ms over 20 runs.
- **SC-003**: 0 of 5 dkify commit sites can emit a banned trailer. The attribution check over each stage branch reports 0 findings.
- **SC-004**: 0 seam lines are lost or torn under the three fault injections.
- **SC-005**: 0 swarm lanes are aborted only because two lanes appended to the same memory file.
- **SC-006**: A freshly initialised repo has 0 unbacked context claims. After the planted hook deletion there is exactly 1.
- **SC-007**: Each stage's planted violation fails on `main` and passes on its branch, quoted in its PR.

## Assumptions

- Adopted 3.x projects matter on 3.5, so 3.x rule files and `**Closed by**:` lines are read as they are.
- One stage-status contract across 3.0 and 3.5 serves the Plane plugin and DK-OS better than a 3.5-only shape.
- The stricter plan-gate default is intended, as in 030. The old mode stays available.
- The commit-msg hook is installed only when attribution is on. 3.5's default is off.
- The Plane client (the plugin) and run sync (dkify-ops) are not built in this feature. Their acceptance lists are in the brief (blockers B2 and B3).
- The core line budget is an owner ruling. This feature reports its delta and does not change the budget (blocker B1).

## Clarifications

### Session 2026-09-29

- Q: Which CLI surface records evidence and derives closure — new verbs under `stage`, or flags on `stage status`? → A: new verbs `stage evidence` and `stage verify` (source: assumption). Rationale: 3.5 has a `stage` group and no `feature evidence/verify`. Verbs keep `status` output unchanged (FR-004).
- Q: Evidence markdown format — 3.0's `**Closed by**:` line, or 3.5's existing `**Merge sha**` field plus a new CI field? → A: 3.0's `**Closed by**:` line verbatim; `stage close` also fills `**Merge sha**` from the same SHA (source: assumption). Rationale: `dkify adopt` keeps 3.x specs, so one format across versions; `Merge sha` keeps meaning what it meant.
- Q: Plan-gate mode names and default? → A: `guards.plan_gate` = `off | feature | branch`, default `branch`; `feature` is exactly today's behaviour (source: assumption). Rationale: 030 chose stricter-by-default. The PR carries a HOLD MERGE banner for the blast radius.
- Q: How are the new doctor findings identified, given 3.5 has no numeric codes? → A: named findings with `check="attribution"` / `check="context_claims"` in their event data (source: assumption). Rationale: DK065/DK066 would introduce a code namespace 3.5 removed.
- Q: The core line budget (10,956 of 11,000) cannot absorb the port. Raise it, or compact? → Pending — recommended: raise `CORE_LINES` to the measured total after the five stages, in a separate owner-approved commit. Needs Philipp (owner ruling 2026-09-28 set it).
