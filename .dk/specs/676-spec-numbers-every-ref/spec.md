# Feature specification: `feature new` counts the specs on every branch it holds and names the branches it cannot read

**Feature**: `676-spec-numbers-every-ref`   **Branch**: `676-spec-numbers-every-ref`   **Created**: 2026-10-18
**Input**: data-kinetic/dkify#704, a follow-up to #523, relayed by Philipp's chief-of-staff (Plane DKOSPLAT-122) on 2026-10-18 for planning only. The #523 fix (`taken_numbers()`, PR #636, v3.8.1) counts the feature numbers in branch names that match `NNN-…`, in origin's live branch names, and in `.dk/specs/` on origin's default branch only. A feature whose branch name carries no number, and whose spec has not reached the default branch, is invisible to all of these. Seen in data-kinetic/rocksteady on 2026-10-13. PR #77 had carried `.dk/specs/003-context-mode-main` since 2026-10-05, on `feat/dkdevops-418-context-mode-main`. In that name `418-c` follows a `-`, so the pattern does not match. `dk.auto` then created `003-engineering-channel-reports` on `fix/engineering-channel-reports`. The collision surfaced only when main was merged into the second branch, and it cost a renumber by hand (#705) and a decision-number collision (#706). The issue asks for two things. First, read `.dk/specs/` on every remote-tracking ref, from local objects. Second, when `ls-remote` shows a head whose commit is not in the local object store, warn and name it ("fetch to check it"), never pass silently. Done when (1) a remote-tracking branch `topic/x` holding `.dk/specs/007-x` makes `feature new` pick 008, and (2) a head the clone has not fetched produces a warning that names it.

## User scenarios

### US1 — A spec on a branch whose name carries no number is counted (P1)

A developer or agent runs `dkify feature new` in a clone. Another feature's spec is on a branch named after a ticket or a fix, such as `feat/dkdevops-418-…` or `fix/…`, and has not reached the default branch. The developer needs the new feature to get a number nobody else's spec already uses. That spec may be on a branch the clone has fetched from origin, or on a branch of this clone that was never pushed.

**Why this priority**: this is the reported defect. Every parallel feature on a ticket-named branch can collide today, and the repair is a renumber by hand across many files.

**Independent test**: in a scratch repository with a bare origin, a second clone pushes `topic/x` holding `.dk/specs/007-x`. The first clone fetches it and runs `feature new mine`. It creates `008-mine`, where v3.8.1 creates `002-mine` (research R1).

**Acceptance scenarios**:

1. **Given** a remote-tracking branch `origin/topic/x` whose tip holds `.dk/specs/007-x`, and a default branch without 007, **When** `feature new mine` runs, **Then** it creates `008-mine`.
2. **Given** a local branch `local/z`, never pushed, whose tip holds `.dk/specs/011-z`, **When** `feature new mine` runs on another branch, **Then** it creates `012-mine`.
3. **Given** a branch whose tip has no `.dk/specs/` directory, **When** `feature new` runs, **Then** the number is decided by the other sources exactly as before, and no warning is printed.
4. **Given** a branch the clone has fetched holds a spec directory numbered 1000 or more, **When** `feature new` runs, **Then** the new number is above it.
5. **Given** a clone with 30 branches holding different specs (dkify's own clone has 153 refs), **When** `feature new` runs, **Then** the specs on all of them are read with the same small, fixed number of git calls as on a clone with one branch.

### US2 — A live branch the clone has not fetched is named, never passed silently (P1)

The same developer's clone is behind origin. Origin has a branch whose tip commit the clone does not hold, so its specs cannot be read. The developer needs to be told which branches were not checked and how to check them, instead of trusting a number that may already be taken.

**Why this priority**: it is the second Done-when of #704. Without it, US1 silently depends on how recently the clone fetched.

**Independent test**: after the first clone has fetched, the second clone pushes `topic/y`. `feature new` in the first clone prints one warning naming `topic/y` and saying to fetch, and still creates the feature. After `git fetch`, the warning is gone.

**Acceptance scenarios**:

1. **Given** origin has `topic/y` at a commit this clone does not hold, **When** `feature new mine` runs, **Then** it prints one warning that names `topic/y`, says its specs were not checked and says fetching checks them. The feature is still created and the command exits 0.
2. **Given** every live branch of origin is fetched, **When** `feature new` runs, **Then** no such warning appears.
3. **Given** the global `--json` flag, **When** the warning is printed, **Then** it is a `warning` event whose data lists the branch names.
4. **Given** origin cannot be reached, **When** `feature new` runs, **Then** the existing "checked against this clone only" warning appears as before, and no unfetched-branch warning appears.
5. **Given** an agent following `/dk-specify`, **When** it is about to create a feature, **Then** the instructions tell it to fetch origin first, and say what to do if the warning still appears.

### US3 — A spec in another worktree of this clone, not yet committed, is counted (P3)

An agent in one worktree of a clone creates a feature with `--no-branch` while it stays on a branch like `fix/…`. That is the rocksteady pattern. The spec stays uncommitted for the whole planning run. A second session in another worktree of the same clone runs `feature new` during that time, and needs to see the first spec.

**Why this priority**: it closes the same gap for work that exists only on this machine's disk. It is cheap, but it goes beyond the two Done-when bullets, so it is a separate, cuttable story.

**Independent test**: a sibling worktree on `fix/w` holds an uncommitted `.dk/specs/020-w/`. `feature new mine` in the main checkout creates `021-mine`.

**Acceptance scenarios**:

1. **Given** a sibling worktree on `fix/w` holding an uncommitted `.dk/specs/020-w/`, **When** `feature new mine` runs in another worktree of the same clone, **Then** it creates `021-mine`.
2. **Given** a worktree that is still registered but whose directory has been deleted, **When** `feature new` runs, **Then** it succeeds and ignores that worktree.

### Edge cases

- **Not a git repository**: the number comes from this checkout's specs only, as today. No warning about branches.
- **No remote**: no offline warning and no unfetched-branch warning, as today.
- **Symbolic refs** (`origin/HEAD`): the branch they point at is read once.
- **A remote other than origin**: its remote-tracking branches' specs are read. Only origin is listed live, as today.
- **A stale remote-tracking branch**, deleted on origin but not pruned: still counted. Skipping a number is harmless; reissuing one is the defect.
- **The clone's objects cannot be read** (git fails or times out): a warning says the specs on other branches were not checked. Branch names are still counted.
- **A treeless partial clone**: git may fetch missing trees on demand. That is bounded by dkify's git timeout and then warned as above (research R5).
- **Branch names that carry an issue number** (`fix/673-…`, `feat/666-…`) keep counting as feature numbers, unchanged. This is why dkify's own features are numbered 674 and up (research R8).
- **Uncommitted specs on another machine** cannot be seen. There is no shared reservation; #523's alternative is not in scope.

## Requirements

### Functional requirements

- **FR-001**: `feature new` MUST count the number of every directory in `.dk/specs/` at the tip of every local branch and every remote-tracking branch, read from the clone's own objects, with no network access for that read. *(US1)*
- **FR-002**: `feature new` MUST also count the spec directories at the tip of each of origin's live branches that the clone holds. *(US1, US2)*
- **FR-003**: When origin lists branches whose tip commits the clone does not hold, `feature new` MUST print one warning per run that names every such branch, says their specs were not checked, and says fetching checks them. The feature is still created, and the exit code is unchanged. *(US2)*
- **FR-004**: In JSON mode, that warning MUST carry the names of the unfetched branches as data. *(US2)*
- **FR-005**: `feature new` MUST keep every source it counts today: this checkout's specs, the names of local and remote-tracking branches, the names of origin's live branches, the specs on origin's default branch (now one branch among all), and the offline warning with its text. *(US1, US2)*
- **FR-006**: A spec directory's number MUST be read at any width of three digits or more, the way feature directories are named. *(US1)*
- **FR-007**: The number of git calls `feature new` makes to find taken numbers MUST NOT grow with the number of branches. *(US1)*
- **FR-008**: When the clone's objects cannot be read, `feature new` MUST warn that the specs on other branches were not checked, and still count the branch names. *(US1, US2)*
- **FR-009**: `feature new` MUST count the spec directories on disk in this clone's other worktrees, committed or not. A worktree whose directory is missing is ignored. *(US3)*
- **FR-010**: The `/dk-specify` instructions MUST tell the agent to fetch origin before `feature new`, and to report the unfetched-branch warning if it still appears. *(US2)*

### Key entities

- **Taken number**: a feature number already used somewhere `feature new` can see. Its sources are a spec directory (in this checkout, at a branch tip, or in another worktree), or a branch name that matches `NNN-…`.
- **Branch tip**: the commit a local branch, a remote-tracking branch or one of origin's live branches points at. Its `.dk/specs/` can be read only if the clone holds the commit.
- **Unfetched branch**: one of origin's live branches whose tip commit the clone does not hold. It is named in the warning.

## Success criteria

- **SC-001**: #704's first Done-when holds. A remote-tracking branch `topic/x` holding `.dk/specs/007-x` makes `feature new` pick 008, proven by a test that fails on v3.8.1.
- **SC-002**: #704's second Done-when holds. A head the clone has not fetched produces a warning that names it, and a fully fetched clone produces none. Proven by a test and its control.
- **SC-003**: The three scratch cases of research R1 issue `002` on v3.8.1. After the change they issue the next free number: `008` with `topic/y` named in a warning, then `012` with the local branch, then `021` with the sibling worktree.
- **SC-004**: Finding taken numbers makes at most 7 git calls on a clone with 30 branches holding different specs, the same as on a clone with one branch. On dkify's own clone (153 refs), the spec read adds under 200 ms beyond `ls-remote`.
- **SC-005**: The #523 tests in `tests/unit/test_feature_numbers.py` pass unchanged.
- **SC-006**: `src/dkify` grows by at most 20 non-blank lines, and the core line budget is not raised by this feature.

## Assumptions

- A warning, not a refusal. #704 asks for a warning, and the offline case already warns and proceeds.
- dkify does not fetch by itself. A fetch writes remote-tracking refs and costs network time inside a command that otherwise only reads. `/dk-specify` tells the agent to fetch first.
- A stale remote-tracking branch still counts. A skipped number costs nothing; a reissued one costs a renumber.
- Branch-name matching (`FEATURE_REF`) stays as it is. It still catches a just-created branch before its spec is committed.
- #705 (`feature rename`) and #706 (decision numbers) are related and out of scope.

## Clarifications

### Session 2026-10-18

- Q: Should the specs on local branches be read too, or only remote-tracking ones? → A: Both (source: assumption). It is the same batched read with no extra git call, and it covers a sibling worktree's unpushed branch. On this machine that is the case of `675-release-image`, which exists only as a local branch.
- Q: Should uncommitted spec directories in this clone's other worktrees count? → A: Yes, as story US3, P3 (source: assumption). The rocksteady pattern (`--no-branch` on a `fix/…` branch) leaves a spec uncommitted for the whole planning run. It costs one git call and a few directory listings, and it can be cut as its own story.
- Q: One warning that names every unfetched branch, or one warning per branch? → A: One warning listing all of them, sorted, with the list in the JSON data (source: assumption). A stale clone may have dozens. One line keeps every name visible without flooding the output.
- Q: Should unfetched branches make `feature new` refuse? → A: No. It warns and continues (source: assumption). That matches #704's ask and the offline behaviour. A refusal would block every stale clone, and `/dk-specify` fetches first.
- Q: Should `feature new` fetch origin itself? → A: No (source: assumption). Fetching writes refs and adds network time to a read-only step. The agent fetches, as `/dk-specify` will say.
