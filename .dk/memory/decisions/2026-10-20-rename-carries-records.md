# D-2026-10-20-rename-carries-records — feature rename carries the checkout's records over and commits the move (2026-10-20)

**Decision**: feature 739 (#705).
- **The commit.** `feature rename` commits the move and the structural rewrites as one commit. The subject is `docs(<new>): rename feature <old> to <new>`, with `task verify`'s attribution, through `taskrun.git`, using a pathspec of the old folder, the new folder and the tracked files rewritten outside it.
- **After the commit**, it rewrites this checkout's records of the feature in place:
  - the lines of `tasks.jsonl` and `full-gates.jsonl` whose `feature` is the old name get the new name and keep `renamed_from` (an added field of `dk.task-attempt.v1`);
  - every other line is kept byte for byte;
  - swarm manifests of the feature get the new name;
  - the recorded active feature becomes the new name when it was the old one, or when the current branch is the old name.
- **What stays**: events, nudges and finished attempt bundles are history and stay.
- **Refusals**: it refuses (exit 2) while any task is open in the checkout, while a swarm run of the feature is `prepared`, on uncommitted tracked changes, and on a new number that `features.taken_numbers` holds.
- **Already moved**: run where the folder is already moved (another checkout, or after an interrupted run), it carries the records over and commits nothing.
- **A failed commit**: it puts the files and the folder back, and exits 1.

**Why**: 3.5 and later have no graph adoption; the issue's "graph adopted again" corresponds to these records (739 research R1). A folder renamed by hand loses them:
- a `blocked` task shows runnable;
- an `awaiting_merge` task runs again;
- the attempt count restarts;
- #708's merged-head flag and #666's unverified-swarm flag go silent, so they fail open.

Rewriting in one place costs one writer. An alias table would cost ten readers, today and in every reader added later (R5). The commit lets `task begin` start from a clean tree straight after the rename (R2).

**Consequences**:
- An outside reader that tails `tasks.jsonl` by byte offset sees the file change size; the line count is unchanged.
- Each checkout must run the command once to move its own records, and the output says so.
- Plugins keep their own records under the old name.
- About 100 core lines (R9), which do not fit `CORE_LINES = 13500` until #743 raises it to 15,000; Philipp accepted that on 2026-10-20.
