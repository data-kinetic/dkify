# Feature specification: Shared-tree ownership

**Feature**: `825-shared-tree-ownership`   **Branch**: `825-shared-tree-ownership`   **Created**: 2026-10-21 (renumbered from 822 on 2026-10-23)
**Input**: Three feedback incidents filed on 2026-10-19 by `dkify feedback send`, unowned until Philipp took them on 2026-10-21. They have one cause: dkify treats every uncommitted change in a working tree as its own, while other sessions edit the same tree.
- data-kinetic/dkify#754: `task verify T072` committed 8 files outside the task's declared paths, because another session had staged them in the shared index.
- data-kinetic/dkify#752 (the same gap, filed as a follow-up to #754's fingerprint and tracked with it by triage): with the index empty, `task verify T032` committed a file that another session modified between `task begin` and `task verify`.
- data-kinetic/dkify#756: `dkify swarm prepare` stashes the uncommitted work in the tree, which destroys another session's in-progress edits on the same branch. The build had to drop to self mode for the whole feature.

Triage on v3.10.0 asked for negative reproductions: an unrelated file staged after `task begin` stays out of the task's commit and stays intact; unstaged foreign edits too; foreign edits survive a red verify; existing declared early-write and spec-update behaviour stays covered; and for #756, a declared refusal or ownership design (the byte-identical restore fixes #781/#784 do not solve ownership).

## User scenarios

### US1 — A green verify commits only the task's own changes (P1)

An agent runs `dkify task verify` while another session works in the same checkout. The task's commit holds the task's changes and nothing else, and the other session's work, staged or not, is still in the tree exactly as it left it.

**Why this priority**: #754 and #752 put another session's half-done work into an unrelated commit, under the wrong task id and attribution. That corrupts history that later stages review and revert by task.

**Independent test**: In a scratch repository, begin a task that declares `src/a.py`, change `src/a.py`, then (as another session) stage a change to `other.txt`, leave an unstaged change in `third.txt` and create `draft.md`; verify green. The commit names only `src/a.py` and the tick; the three other paths keep their content and staged state.

**Acceptance scenarios**:

1. **Given** a row declaring `src/a.py` and a foreign change to `other.txt` staged after `task begin`, **When** the task verifies green, **Then** the task's commit does not contain `other.txt`, and `other.txt` is still staged with the same content.
2. **Given** the same row and a foreign unstaged change to `third.txt` made during the task window, **When** the task verifies green, **Then** the commit does not contain `third.txt` and the file is unchanged.
3. **Given** foreign changes were left out, **When** verify reports, **Then** it names each path it did not own, says they were left as they are, and says how to make one the task's (declare it in the row).
4. **Given** a declared file written before `task begin`, a changed file in the feature's own spec directory, or a declared sync-managed or intent file, **When** the task verifies green, **Then** each is committed exactly as today.

### US2 — A red verify never reverts another session's work (P1)

When a task's gates fail, dkify rolls back what the task changed. It must not roll back what another session changed in the same window.

**Why this priority**: today a red verify restores every path changed in the window to its state at `task begin`, so another session's unsaved edit is reverted in place (reproduced on 2026-10-21; it survives only inside the attempt ref). That is data loss, and worse than #754.

**Independent test**: Begin a task declaring `src/a.py`, change it, make a foreign unstaged edit to `third.txt`, make a gate fail, verify. `src/a.py` is rolled back; `third.txt` keeps the foreign edit.

**Acceptance scenarios**:

1. **Given** a foreign unstaged edit made during the window, **When** the task verifies red, **Then** the edit is still in the tree afterwards and only the task's own changes were rolled back.
2. **Given** a foreign staged edit made during the window, **When** the task verifies red, **Then** it is still staged with the same content.
3. **Given** the task's own declared change, **When** the task verifies red, **Then** it is rolled back and saved in the attempt ref as today.

### US3 — Swarm waves leave the lead's tree alone (P1)

A lead runs `dkify swarm prepare` and `swarm merge` while another session edits the same checkout. The lanes run in their own worktrees from HEAD; the lead's working tree and index are never stashed, reverted or swept into a commit.

**Why this priority**: #756 forced a whole feature out of swarm mode. Reproduced on 2026-10-21: prepare stashed the other session's tracked edit and untracked file; the other session saw its work vanish, kept writing, and abort could then not restore the stash, leaving the work split between the tree and `stash@{0}`.

**Independent test**: With a foreign tracked edit and a foreign untracked file in the lead's tree, prepare a two-lane wave, merge it. Before and after prepare, and after merge, the foreign files are byte-identical and `git stash list` is empty; both lanes are merged and ticked.

**Acceptance scenarios**:

1. **Given** uncommitted work in the lead's tree that no lane of the wave declares, **When** the lead runs `swarm prepare`, **Then** the tree and the index are unchanged and nothing is stashed.
2. **Given** that work is still there at merge time, **When** the lead runs `swarm merge` and no lane touches those paths, **Then** the lanes merge, the merge and tick commits contain no foreign path, and the foreign work is unchanged.
3. **Given** a lane whose merge would touch a path with uncommitted or untracked work, or an index holding staged changes, **When** the lead runs `swarm merge`, **Then** that lane is not merged, its branch is kept, the output names the paths and why, and the foreign work is unchanged.
4. **Given** a conflicting lane and unrelated foreign edits, **When** merge aborts that lane, **Then** the foreign edits are unchanged.
5. **Given** a run prepared by an older dkify that stashed work, **When** the newer dkify merges or aborts it, **Then** the operator is told where the stash is and how to restore it; nothing is lost.

### US4 — The operator knows the rule (P2)

People and agents that share a checkout know what dkify treats as a task's or a wave's own, and what it leaves alone.

**Why this priority**: the incidents came from guidance that assumed one session per tree (the lesson "write nothing tracked between swarm prepare and merge" exists only because of the stash).

**Independent test**: Read `/dk-implement`, `/dk-tasks` and `/dk-swarm`: each states the ownership rule in one place; no instruction depends on the stash.

**Acceptance scenarios**:

1. **Given** the shipped guidance, **When** an agent reads how verify and swarm treat uncommitted work, **Then** it learns that only declared paths are committed or rolled back and that the lead's tree is never stashed.
2. **Given** the repository's lessons, **When** the stash is gone, **Then** the lesson that only existed because of it is removed or rewritten.

### Edge cases

- A row that declares no paths (older tasks.md files): dkify cannot tell its changes from another session's, so it keeps today's rule (everything changed in the window) and warns that it did.
- A foreign session edits a path the row declares, or a file under a declared directory (`src/`): indistinguishable from the task's own change; it is the task's. Documented, not detected.
- The task itself edits a file it did not declare: verify leaves it uncommitted, names it, and says to declare it in the row; the gates judged a tree that included it, so the operator must act before the next task treats it as pre-existing work.
- Nothing the task owns changed, but undeclared paths did: the empty-done rejection names the undeclared paths instead of saying "changed nothing".
- A foreign session commits on the branch during the window: unchanged behaviour (verify refuses because HEAD moved).
- The merged head's full gates (they run only when `[gates] lane` is set) when foreign work is in the tree: they would judge the foreign work too, so the run is recorded as not verified with that reason; `swarm merge --run` re-checks once the tree is clean, as for any unverified run today.
- An `unverified` swarm run is active work for `dkify upgrade` (`upgrade._activity`, `upgrade.py:420-457`) until `swarm merge --run` passes: the dirty-tree refusal leaves more runs `unverified`, so a guided upgrade waits for that merge. Documented in UPGRADING.md, no code.
- A foreign file under `.dk/runs/` or another gitignored path: untouched, as today (ignored files were never stashed).

## Requirements

### Functional requirements

- **FR-001**: When a task's row declares paths, a green `task verify` MUST commit only changes the task owns: its declared paths, its feature's own spec directory, and the tick. Paths staged, modified or created by anyone else during the task window MUST NOT be committed. *(US1)*
- **FR-002**: Changed paths the task does not own MUST stay in the working tree and in the index exactly as they were: same content, same staged state. *(US1, US2)*
- **FR-003**: A red or rejected verify, and `task abandon`, MUST roll back only changes the task owns; every other path stays byte-identical. *(US2)*
- **FR-004**: Verify MUST name the changed paths it did not own, in its human output and its JSON result, and record them in the task attempt as an added field; the next step says to declare a path in the row if it is the task's. *(US1, US4)*
- **FR-005**: A row that declares no paths MUST keep today's ownership (every change in the window) and verify MUST warn that it could not separate the task's changes from other sessions'. *(US1)*
- **FR-006**: The existing ownership exceptions MUST hold: declared files written before `task begin` are committed; files dirty before begin and left alone stay out; undeclared sync-managed files stay out; declared sync-managed, intent and legacy plan files are committed; blocker ids are renumbered. *(US1)*
- **FR-007**: The empty-done rule MUST judge owned changes only, and when only undeclared paths changed it MUST name them. *(US1)*
- **FR-008**: `swarm prepare` MUST NOT stash, commit, revert or otherwise change the lead's working tree or index. Lanes start from HEAD, and the existing refusals (uncommitted tasks.md or a declared file of the wave, an uncommitted project marker) stay. *(US3)*
- **FR-009**: `swarm merge` MUST NOT put uncommitted work that is not the swarm's into any commit, and MUST NOT overwrite it. A lane it cannot merge without doing so is kept (branch and outcome recorded) with the paths and the reason named. *(US3)*
- **FR-010**: The merged head's full gates MUST judge committed work only: when the lead's tree holds uncommitted or untracked work, they do not run and the run is recorded as not verified with that reason. *(US3)*
- **FR-011**: `swarm merge`, `swarm abort` and `swarm status` for a run whose manifest records a stash from an older dkify MUST name that stash and the command that restores it. *(US3)*
- **FR-012**: `/dk-implement`, `/dk-tasks` and `/dk-swarm` MUST state the ownership rule (`/dk-tasks` today says verify does not reject undeclared files, which stays true but no longer means they are committed); guidance and lessons that exist only because of the stash MUST be removed or rewritten. *(US4)*
- **FR-013**: The feature MUST NOT raise `CORE_LINES` and MUST leave `src/dkify` at or below its line count on the base it branched from (18,324 on `427a8b4e`); it never exceeds the cap of 18,350. *(all)*

### Key entities

- **Task window**: from `task begin` to `task verify`, against the snapshot `task begin` took (HEAD, dirty paths and their blobs, untracked paths).
- **Owned change**: a change in the window to a path the task's row declares (a file, or anything beneath a declared directory), to the feature's own spec directory, or the tick. For a row with no declarations, every change in the window.
- **Unowned change**: any other path changed in the window. Left as it is and reported.
- **Wave**: the lanes `swarm prepare` creates from HEAD, each in its own worktree; their merges are the swarm's only writes to the lead's branch.

## Success criteria

- **SC-001**: In planted reproductions (a foreign staged edit, a foreign unstaged edit and a foreign new file during the window), a green verify's commit contains 0 foreign paths and all 3 foreign paths are byte-identical, with the same staged state, afterwards.
- **SC-002**: In the same reproductions with a failing gate, 0 foreign paths are changed by the rollback, and the task's own declared change is rolled back and saved in its attempt ref.
- **SC-003**: With a foreign tracked edit and a foreign untracked file in the lead's tree, `swarm prepare` and `swarm merge` of a two-lane wave leave both files byte-identical, `git stash list` empty, and both lanes merged and ticked; a lane touching a foreign path is kept with the path named.
- **SC-004**: Every existing task-loop and swarm test that encodes a kept behaviour (FR-006, the prepare refusals) passes unchanged; tests that encode the stash are replaced by tests of FR-008 to FR-011.
- **SC-005**: `src/dkify`'s non-blank Python line count is at or below the base's (18,324 on `427a8b4e`), and never above 18,350.

## Assumptions

- The full feedback texts are truncated in the GitHub issues (the reporter's local feedback store is on another machine); the titles, the visible text and the triage comments define the expected behaviour.
- #752 is the same ownership gap as #754 (triage: "same task-ownership gap as #754"), so this feature closes both.
- A task's declaration clause is the ownership record. `/dk-tasks` already requires declaring every file a task touches, and the plan gate and graph rely on it; no new per-session edit log is needed.
- Ignored paths stay outside every rule here, as today.

## Clarifications

### Session 2026-10-21

- Q: What does a task own when other sessions share the tree? Options: (A) its declared paths, its feature's spec directory and the tick; (B) its declared paths plus the files its agent's hooks saw it edit; (C) everything, but verify refuses while undeclared paths changed. → A: (A) (source: assumption) — the declaration clause already exists and is required by `/dk-tasks`; (B) needs a per-session edit log in the 80 ms hooks and still misses shell writes; (C) blocks a task on another session's unfinished work.
- Q: A green verify leaves undeclared changes: commit nothing of them and warn (A), or go red (B)? → A: (A), warn and record them in the attempt (source: assumption) — (B) would block the task until another session commits; the warning and the attempt field keep it visible, and the merged head's full gates still judge integration (principle 2).
- Q: A row with no declaration clause? Options: keep today's rule and warn (A), treat it as owning nothing (B). → A: (A) (source: assumption) — (B) would turn every legacy row into an empty done.
- Q: How does swarm avoid hiding the lead's work? Options: (A) never stash; let git's own merge refusals protect foreign work and keep the lane; (B) refuse `swarm prepare` whenever the tree is dirty. → A: (A) (source: assumption) — git refuses a merge over staged changes, over a modified path the lane changes, and over an untracked path the lane adds (verified with git on 2026-10-21); (B) cannot protect work written after prepare, and makes every scratch file block a wave.
- Q: The full gates on the merged head when foreign work is in the tree? Options: (A) record the run as not verified with the reason and re-check with `swarm merge --run` once the tree is clean; (B) run them in a temporary clean worktree at the merged head. → A: (A) (source: assumption) — it reuses the existing unverified path, which already refuses a dirty tree; (B) costs a worktree and its setup on every merge. (B) stays open as a follow-up if (A) proves too strict.
- Q: A run prepared by an older dkify that stashed work? Options: (A) keep restoring stashes automatically; (B) name the stash and the restore command, restore nothing. → A: (B) (source: assumption) — automatic restore over a tree another session changed is what split the work in the reproduction; naming it loses nothing.
