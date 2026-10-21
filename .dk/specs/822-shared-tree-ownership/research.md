# Research: Shared-tree ownership

All runs on 2026-10-21 against `origin/main` `1ea45a55` (dkify 3.10.1), this checkout's `.venv/bin/dkify`, with `DKIFY_HOME` and `HOME` set to empty scratch directories. The scripts and their full output are in `research/`; run one as `bash research/repro-756.sh <empty scratch dir> <dkify checkout>`.

## R0 — The incidents reproduce

**#754 and #752** (`research/repro-754-752.sh`, `.log`). A row declares `src/a.py`. After `task begin T001`, the "task" changes `src/a.py`; "another session" stages a change to `other.txt` and leaves an unstaged change in `third.txt`. `task verify T001` goes green and its commit holds `.dk/specs/001-demo/tasks.md`, `other.txt`, `src/a.py` and `third.txt`: both foreign files are committed under T001.

**A red verify reverts a foreign edit** (same script, second half; not in either issue's text, named by #752's triage as "preservation on a red verify"). During T002's window another session changes `third.txt`; the gate fails; `task verify` rolls back and `third.txt` is back to its `task begin` content. The foreign edit survives only inside `refs/dkify/attempts/<run>/T002`.

**#756** (`research/repro-756.sh`, `.log`). Another session has a tracked edit (`notes.md`) and a new file (`draft.md`) in the tree. `swarm prepare` prints "stashed your uncommitted work…", and the other session's tree shows `notes.md` at its committed content and no `draft.md`. It keeps working (writes both again). `swarm abort` then fails to restore ("draft.md already exists, no checkout … could not restore untracked files from stash") and leaves `stash@{0}`: the work is split between the tree and the stash.

## R1 — What records a task's ownership?

**Decision**: the row's declaration clause (the paths after the last ` — `), plus the feature's own spec directory and the tick.
**Rationale**: `/dk-tasks` already requires every touched file to be declared (`share/commands/dk-tasks.md` step 4); the graph builds waves from it, swarm refuses dirty declared files from it (`swarm.py:525-534`), and plugin gates receive the delta from it. `taskrun.changes()` already uses it for pipeline and sync-managed paths (`taskrun.py:342-345`), so the rule extends an existing one rather than adding a mechanism. Cost: about +8 core lines.
**Alternatives considered**:
- *Hook-recorded edits per session*: PostToolUse hooks see the agent's edit paths, but hooks have an 80 ms budget, shell writes are only partly parsed (`hooks.shell_targets`), and a per-session log adds state, locking and lines. It would still miss a write the hooks did not see.
- *Refuse verify while undeclared paths changed*: safe, but another session's unfinished work would hold the task red until that session commits.
- *Use the index (staged = foreign)*: #752 shows foreign edits that were never staged; the index is not an ownership record.

## R2 — Does git protect uncommitted work during a lane merge without a stash?

**Decision**: yes; rely on it and report the refusal.
**Evidence** (scratch repository, git on this machine, 2026-10-21). With a branch `lane` that changes `a` and adds `n`, `git merge --no-ff --no-commit lane` on `main`:

| Uncommitted work on `main` | Result |
|---|---|
| staged change to an unrelated path `b` | exit 2, "Your local changes to the following files would be overwritten by merge: b"; nothing changed |
| unstaged change to an unrelated path `c` | merge proceeds; `c` stays modified; after `git merge --abort`, `c` is still modified |
| unstaged change to `a` (the lane changes it) | exit 2, "would be overwritten by merge: a"; nothing changed |
| untracked file `n` (the lane adds it) | exit 2, "untracked working tree files would be overwritten by merge: n"; nothing changed |

So a merge commit can never absorb a staged foreign change (git refuses while the index differs from HEAD), and a foreign file the lane touches is never overwritten. `merge_lane()` already maps a refused merge to `merge_failed` and keeps the branch (`swarm.py:672-675`). The unrelated-unstaged case leaves the foreign edit out of the merge commit because `git commit` commits the index, which `git merge` filled with the merge result only.
**Alternatives considered**: refusing `swarm prepare` on any dirty tree (the reporter's first suggestion) protects nothing written after prepare, and blocks a wave on a scratch file.

## R3 — The full gates on a merged head with foreign work in the tree

**Decision**: do not run them; record `error` with the reason, so the run is `unverified` and `swarm merge --run <run>` re-checks on a clean tree (the existing path, `swarm.py:768-777`).
**Rationale**: the full gates run in the lead's tree (`swarm.py:713-744`), only when `[gates] lane` is set, and the changed list they get is `gates.working_changes(project, base)`, which would include foreign paths. Judging them would make the verdict depend on another session's unfinished work.
**Alternatives considered**: a temporary detached worktree at the merged head (clean by construction) costs a `git worktree add` plus `[execution] worktree_setup` per merge; kept as a follow-up if the strict rule bites.

## R4 — Core line accounting

**Decision**: the feature is net negative; measure per row.
**Estimate** (non-blank Python lines in `src/dkify`): `taskrun.py` +8 (ownership rule, `unowned` field and list, two warnings, empty-done wording); `swarm.py` −40 (`stash_save`, `_untracked_back`, `stash_restore` and two prepare lines go; `old_stash` +4; dirty-tree refusal in `full_gates` +3; merge-failure wording 0); `nudge.py` −12 (`_stale_stashes` and its filter). Net ≈ −40 to −35 against 15,350 on `1ea45a55`.
**Note for the owner**: #806 merged into today's `main` measures 15,353 (`git merge-tree`, 2026-10-21), 3 over the budget, so its refresh needs a trim; this feature's surplus is the obvious source once it lands, and so is #747's follow-up work after #806.
