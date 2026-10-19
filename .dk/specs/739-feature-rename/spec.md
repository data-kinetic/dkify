# Feature specification: rename or renumber a feature without rewriting the history it quotes

**Feature**: `739-feature-rename`   **Branch**: `739-feature-rename`   **Created**: 2026-10-20
**Input**: data-kinetic/dkify#705, "feature rename: renumber a feature without rewriting the history it quotes". Philipp's chief-of-staff relayed it for planning (Plane DKOSPLAT-122, 2026-10-20). It stacks on PR #750 (`678-merged-head-gates`, 07e8476b).

dkify has no command to rename or renumber a feature (#523 asked for one). After a number collision the only fix is a hand edit across the spec folder, code comments, tests and memory files. A plain find-and-replace also rewrites text that records what really happened.

Seen in data-kinetic/rocksteady on 2026-10-14 (commit `20f3da6`, PR #79). Feature `003-engineering-channel-reports` became `004-…`, touching 33 files. Replacing `003-engineering-channel-reports` and `feature 003` everywhere also changed three quoted facts, and each had to be reverted:
- a captured RPC answer, `tests/fixtures/eng-reports/workboard-comment-rpc.json`, whose real card on the live Workboard is titled `probe: comment RPC (feature 003)`;
- the quickstart command that created that card;
- the changelog's record of the branch `create-new-feature.sh` actually made, `feature/003-engineering-channel-reports`.

The 3.0 runner then needed its graph adopted again under the new name before the next verify.

The issue asks for `dkify feature rename <old> <new>`:
- `git mv` the spec folder;
- rewrite only structural references: the active feature, the `**Feature**:` and title lines of the feature's artifacts, dkify's own state for the feature, and a reference written as a path into the folder;
- print every other match as `file:line`, grouped by code comments, tests, fixtures and docs, for a person to change or keep, and never rewrite a fixture or a match inside a quoted string;
- leave the branch alone, and print the commands for a new branch.

Done when:
- on a fixture repo, rename moves the folder and the headers, and leaves a fixture file that contains the old name untouched;
- that fixture is listed in the printed matches;
- `task verify` works under the new name without a manual `graph adopt`.

Checked on 07e8476b (3.8.1 plus #739, #749 and #750) on 2026-10-20:
- the `feature` command has `new`, `use` and `show` only (`src/dkify/cli.py:97-116`, `:207-212`);
- there is no graph adoption in 3.5 and later, because `tasks.md` is read directly (`src/dkify/tasks.py`). The 3.x sqlite store is gone, and `dkify adopt` only removes it;
- dkify's records still key on the feature's name, per checkout under `.dk/runs/`:
  - task attempts (`tasks.jsonl`, `runlog.py:95-120`);
  - full-gates runs (`full-gates.jsonl`, `gates.py:551-588`);
  - swarm run manifests (`<run>/swarm.json`, `swarm.py:116-129`);
  - open task pointers (`current/<T>.json`, `taskrun.py:270-288`);
  - the recorded active feature (`active-feature`, `features.py:30-69`).

  A folder renamed by hand loses all of them. `dkify tasks` then shows a blocked task as runnable and an awaiting-merge task as ready to run again (`state.py:134-199`). The NOT VERIFIED flag of #708 goes silent, because the renamed feature has no runs (`gates.py:571-577`).

So the issue's "without a manual `graph adopt`" means here: without any manual step. The records follow the feature.

## User scenarios

### US1 — Renumber a colliding feature in one command (P1)

Two branches took the same feature number. A developer or an agent renumbers theirs with one command. The folder moves, the headers and path references that name it are rewritten, and the change is one commit. Nothing that records history is touched.

**Why this priority**: this is the issue. Today the repair is a hand edit of dozens of files, and it reverts quoted facts by accident.

**Independent test**: in a temporary repository, create feature `003-engineering-channel-reports` with a spec, plan, tasks, feature memory, a quickstart and an unquoted path reference in a doc. Then run `dkify feature rename 003-engineering-channel-reports 004-engineering-channel-reports`. The folder is at `004-…`, the `**Feature**:` and title lines say `004-…`, the doc's path says `.dk/specs/004-…/`, and HEAD is one new commit holding exactly those changes.

**Acceptance scenarios**:

1. **Given** a committed feature `003-x` with `spec.md`, `plan.md`, `tasks.md`, `memory/context.md` and `memory/changelog.md`, **When** `dkify feature rename 003-x 004-x` runs, **Then**:
   - the folder is `.dk/specs/004-x/` and `.dk/specs/003-x/` is gone;
   - each artifact's first-line title and the value after `**Feature**:` say `004-x`;
   - one commit records the change, and the tree is clean afterwards.
2. **Given** `spec.md`'s header line `**Feature**: \`003-x\`   **Branch**: \`003-x\``, **When** the rename runs, **Then** only the Feature value changes. The Branch value stays `003-x`, because that branch still exists and is still where the work is.
3. **Given** a doc, a task row's declared file, a code comment or another feature's notes holding the path `.dk/specs/003-x/plan.md` outside quotes, **When** the rename runs, **Then** the path says `.dk/specs/004-x/plan.md`.
4. **Given** only a number, `dkify feature rename 003 004`, **When** it runs, **Then** the new name keeps the slug: `004-x`. **Given** no new name at all, `dkify feature rename 003`, **Then** the new number is the next free one, picked exactly as `feature new` picks it (#704).
5. **Given** dkify's own JSON in the feature folder (`memory/auto.json`, `memory/build.json`, `analysis.json`), **When** the rename runs, **Then** a value equal to the old name, or a path starting with `.dk/specs/003-x/`, is rewritten, and nothing else in those files is.

### US2 — History stays as it was, and every other match is listed (P1)

The person needs to see every place the old name or number still appears, sorted so that they can decide quickly. dkify must never change a fixture, a quoted string or a record of what happened.

**Why this priority**: this is what the find-and-replace got wrong in rocksteady. A rename that breaks a fixture's provenance is worse than no rename.

**Independent test**: plant the issue's three cases in the repository from US1:
- `tests/fixtures/eng-reports/workboard-comment-rpc.json` with the title `probe: comment RPC (feature 003)` and a path `.dk/specs/003-x/` inside a JSON string;
- a quickstart command with `--title "probe: comment RPC (feature 003)"`;
- a changelog line recording the branch `feature/003-x`.

After the rename, each file is byte-for-byte as before, and each line is printed under its group with its `file:line`.

**Acceptance scenarios**:

1. **Given** a file under a fixtures directory that holds the old name or `feature 003`, **When** the rename runs, **Then** the file is unchanged, even where it holds a path into the folder, and its lines are listed under `fixtures`.
2. **Given** a match inside a quoted string (between `"` or `'`, or between backticks outside Markdown), or inside a fenced code block in Markdown, **When** the rename runs, **Then** it is not rewritten. A quoted path into the folder is listed and marked `quoted`, because it will no longer resolve.
3. **Given** the old name or `feature 003` anywhere else (the changelog's branch record, a code comment that does not hold a path, a test name), **When** the rename runs, **Then** it is not rewritten. It is listed as `file:line: text` under `code`, `tests`, `fixtures` or `docs`.
4. **Given** the printed list, **When** `--json` is set, **Then** the result carries the same matches grouped under `matches`, each with `path`, `line`, `text` and `quoted`.

### US3 — The work goes on under the new name, with nothing to repair (P1)

After the rename, the developer or agent continues the feature. dkify must treat the renamed feature as the same feature: its tasks, attempts, holds, swarm runs and full-gates runs carry over. No adopt, re-register or hand edit is needed.

**Why this priority**: the issue's third Done-when bullet. Without the records, a renamed feature silently loses its holds and its NOT VERIFIED flag.

**Independent test**: on the feature branch `003-x`, verify T001 and fail T002 once. Then rename to `004-x` while still on branch `003-x`. Then:
- `dkify tasks` names `004-x` and shows T001 landed;
- `task begin T002` and `task verify T002` commit under `004-x` and record attempt 2;
- a planted `blocked` attempt for T003 still holds it;
- a merge of an advanced default branch shows #708's NOT VERIFIED line for `004-x`.

**Acceptance scenarios**:

1. **Given** the rename ran on branch `003-x`, **When** `dkify tasks`, `task begin` or `task verify` runs without `--feature`, **Then** it works on `004-x`. The rename recorded `004-x` as this checkout's active feature, because the branch no longer names a feature.
2. **Given** attempts, full-gates runs and swarm run manifests recorded for `003-x` in this checkout, **When** the rename runs, **Then** each of them names `004-x` and keeps `renamed_from: "003-x"`. Records of other features are byte-for-byte unchanged.
3. **Given** T002 failed once under `003-x`, **When** it is verified under `004-x`, **Then** the attempt is numbered 2.
4. **Given** a task whose latest attempt was `blocked` or `awaiting_merge`, **When** `dkify tasks` runs after the rename, **Then** it is still held or still awaiting merge.
5. **Given** verified tasks under `003-x`, **When** after the rename the default branch, advanced, is merged in, **Then** `dkify tasks` shows the NOT VERIFIED line of #708 for `004-x`. **And Given** a swarm run of `003-x` left `unverified`, **Then** its NOT VERIFIED line shows for `004-x` too.
6. **Given** another checkout of the same repository that takes the rename commit, **When** `dkify feature rename 003-x 004-x` runs there, **Then** it finds the folder already moved, moves only that checkout's records and the active feature, commits nothing, and says so.

### US4 — The branch is left alone, and the way to a new one is printed (P2)

A pull request's head ref cannot be renamed, so dkify never renames or creates a branch on its own. It prints the commands for a branch named like the feature, for the person who wants one.

**Why this priority**: it is part of the issue's ask, but the work continues correctly without a new branch (US3).

**Independent test**: after the rename on branch `003-x`, the branch is still `003-x`, no branch `004-x` exists, and the output holds `git switch -c 004-x` and `git push -u origin 004-x`.

**Acceptance scenarios**:

1. **Given** the rename ran, **When** it reports, **Then** the current branch is unchanged, no branch was created or deleted, and the output gives the commands for a new branch and says to open a new pull request from it.

### US5 — A rename that would lose work or collide is refused (P1)

**Why this priority**: the rename rewrites records and commits. It must refuse every state in which that would lose work, mix in unrelated changes or create a new collision.

**Independent test**: each refusal exits 2, names its remedy and changes nothing: no folder moved, no file rewritten, no record changed, no commit.

**Acceptance scenarios**:

1. **Given** a new name whose folder exists, or whose number another branch, another clone's specs or another worktree already uses (as `feature new` counts them, #704), **When** the rename runs, **Then** it refuses. For a taken number, it names the next free one.
2. **Given** uncommitted changes to tracked files, **When** the rename runs, **Then** it refuses. Untracked files do not stop it, and those inside the folder move with it.
3. **Given** an open task in this checkout (`task begin` without verify or abandon), of this feature or any other, or a swarm run of the feature still `prepared`, **When** the rename runs, **Then** it refuses and names the task or the run. A task open while the records are rewritten could append an attempt that the rewrite would lose.
4. **Given** a project without git, **When** the rename runs, **Then** it refuses: the rename moves the folder with git and commits it.
5. **Given** an old name that matches no feature, or matches more than one, **When** the rename runs, **Then** it fails with exit 1 and lists the features, as `feature use` does.

### Edge cases

- **Only the slug changes** (`003-x` to `003-y`): the number is the feature's own, so the number check does not apply. The folder check does.
- **The rename is interrupted** after the folder moved but before the commit: the tree is dirty, and a re-run refuses until the person commits or restores the move. The dirty-tree refusal applies on the already-moved path too. Interrupted after the commit: the tree is clean, and a re-run finds the folder moved and carries the records over, as in another checkout (US3-6).
- **A feature whose folder was never committed** (just created, its spec not yet committed): the folder is moved without git, because `git mv` refuses untracked files. Nothing of it goes into a commit; it stays untracked under the new name. Tracked files rewritten outside it are still committed, and with none there is no commit.
- **A path into the folder that names a file in it**, such as `.dk/specs/003-x/research/red-first.md`: rewritten as a path, the same as the folder.
- **A longer name that starts with the old one** (`003-x-extra`): not a match. A path match ends at a character that cannot continue a feature name.
- **An apostrophe in prose** (`Philipp's .dk/specs/003-x/plan.md`): not a quote. A `'` between two letters is an apostrophe.
- **Events, nudges and attempt bundles** (`events.jsonl`, `nudges.jsonl`, `<run>/snapshot.json` of finished attempts): history, never rewritten. They say what happened under the name in use at the time.
- **Plugins' own records** (the Jev connector's data dir, the Plane plugin's bindings): not dkify's, not rewritten. UPGRADING says that plugins keep their own records.
- **The old branch still carries the old number.** `feature new` keeps counting it (`taken_numbers`, #704) until the person deletes the branch. That is correct: the number is still in use there.

## Requirements

### Functional requirements

- **FR-001**: The system MUST offer `dkify feature rename <old> [<new>]`:
  - `<old>` is a feature's full name, number or slug, resolved as `feature use` resolves it;
  - `<new>` is a full name, or a number that keeps the old slug;
  - with no `<new>`, the number is the next free one as `feature new` picks it.

  *(US1)*
- **FR-002**: The system MUST move `.dk/specs/<old>/` to `.dk/specs/<new>/` with git, taking untracked files inside the folder with it. A folder with no tracked file is moved as a plain directory rename. *(US1)*
- **FR-003**: The system MUST rewrite only these structural references:
  - (a) in each file of the moved folder, a first line that starts with `#` and holds the old name, and the value after `**Feature**:`, and nothing else on that line;
  - (b) in dkify's JSON in the moved folder, a string value equal to the old name or starting with `.dk/specs/<old>/`;
  - (c) in any tracked file, and any file in the moved folder, outside fixture directories: the path `.dk/specs/<old>` where it is not inside a quoted string or a fenced code block, and is not followed by a character that continues a feature name. An untracked file outside the folder is never rewritten; its matches are listed.

  *(US1, US2)*
- **FR-004**: The system MUST NOT rewrite any file under a fixture directory (`fixtures/`, `fixture/`, `testdata/`, `__fixtures__/`, `__snapshots__/`, `golden/`, or a `.snap` file). It also MUST NOT rewrite a match inside a quoted string or a Markdown fenced code block, or any match outside FR-003's list. *(US2)*
- **FR-005**: The system MUST report every match it did not rewrite, of the old name or of the phrase `feature <NNN>` (any case), as `path:line: text`, grouped as `fixtures`, `tests`, `docs` or `code` by the file's path. It MUST mark a path into the folder that it left because it was quoted. The same grouping appears in the JSON result. *(US2)*
- **FR-006**: The system MUST carry this checkout's records of the feature over to the new name:
  - each task attempt and each full-gates run line naming the old name gets the new name and keeps `renamed_from`;
  - each swarm run manifest naming it gets the new name;
  - the recorded active feature becomes the new name when it was the old one, or when the current branch is the old name.

  Each file is replaced whole and atomically, and other features' lines are unchanged. *(US3)*
- **FR-007**: After a rename, `dkify tasks`, `task begin`, `task verify`, `stage` and `swarm` MUST work on the new name with no further step:
  - the task states that come from attempts (held, awaiting merge) carry over, and so does the attempt count;
  - #708's merged-head flag and #666's unverified swarm flag carry over.

  *(US3)*
- **FR-008**: The system MUST commit the move and the rewritten tracked files as one commit, with the project's attribution as `task verify` uses it, and nothing else. Untracked files it rewrote stay untracked. When nothing tracked changed (a folder never committed, and no tracked file rewritten outside it), there is no commit. *(US1)*
- **FR-009**: When `.dk/specs/<old>/` does not exist and `.dk/specs/<new>/` does, the system MUST carry the records over (FR-006) and commit nothing. It MUST say that it found the folder already moved. *(US3)*
- **FR-010**: The system MUST NOT rename, create, delete or switch a branch. It MUST print the commands that create and push a branch named like the new feature, and say that a pull request's head ref cannot be renamed. *(US4)*
- **FR-011**: The system MUST refuse with exit 2, change nothing, and name the remedy when:
  - the new name is not a feature name, or equals the old;
  - its folder exists, or its number differs from the old and is already taken as `feature new` counts it;
  - tracked files have uncommitted changes, on the already-moved path too;
  - a task is open in this checkout, or the feature has a swarm run still `prepared`;
  - the project has no git.

  *(US5)*
- **FR-012**: The guidance that names a feature number MUST name the rename as the repair for a collision. That is `/dk-specify`, where the number is picked. *(US1)*

### Key entities

- **Structural reference**: text that names the feature's location or identity, and that would be wrong after the move: the folder, its artifacts' title and Feature lines, dkify's JSON in the folder, and a path into the folder.
- **Match**: any other line holding the old name or `feature <NNN>`. It has a path, a line number, its text, a group (`fixtures`, `tests`, `docs`, `code`) and whether it is a quoted path.
- **Feature records**: what dkify keeps per checkout under the feature's name: attempts, full-gates runs, swarm manifests and the active feature. Events, nudges and finished attempt bundles are history, not records.

## Success criteria

- **SC-001**: On a fixture repository built from the rocksteady case, one `dkify feature rename` call moves the folder and the headers. It changes none of the three planted quoted facts, and lists each of them with its `file:line`.
- **SC-002**: Immediately after the rename, `task begin` and `task verify` of the next task succeed under the new name, with no other command run in between.
- **SC-003**: Every task state, attempt count and NOT VERIFIED flag that `dkify tasks` showed for the old name before the rename shows for the new name after it.
- **SC-004**: Every refusal of US5 leaves the repository and `.dk/runs/` byte-for-byte as they were.
- **SC-005**: The rename makes at most one commit (exactly one when the folder had tracked files) and leaves the tree clean, except for untracked files that were already there.
- **SC-006**: What this feature adds to `src/dkify` is stated per area in the plan and kept as small as the design allows. `CORE_LINES` is never raised inside this feature.

## Assumptions

- **"Without a manual graph adopt" means without any manual step.** 3.5 and later have no graph adoption, so the 3.8 equivalent of the issue's third bullet is that dkify's per-checkout records follow the feature (FR-006, FR-007).
- **Quoted means between `"` or `'` on the line, or between backticks outside Markdown, or in a Markdown fenced code block.** In Markdown, inline backticks mark code spans, and task rows declare files that way, so a path there is a reference and is rewritten. A `'` between two letters is an apostrophe.
- **Fixtures are found by path**: a directory named `fixtures`, `fixture`, `testdata`, `__fixtures__`, `__snapshots__` or `golden`, or a `.snap` file. There is no config key for more. A fixture elsewhere is still safe from every rewrite but a path into the folder outside quotes, and every match in it is listed.
- **The rename commits.** One commit holding exactly the move and the structural rewrites lets `task begin` start from a clean tree (SC-002), and keeps the mechanical change apart from the person's own edits of the listed matches. Undoing it is a second rename back.
- **The records are per checkout**, as `.dk/runs/` is gitignored. Other checkouts move theirs by running the same command after they take the commit (FR-009).
- **Only the active feature and `.dk/runs/` records change outside the repository's tracked files.** Plugins keep their own records, keyed as they choose.
- **No `--dry-run`.** The rename is one commit and is undone by renaming back. A preview would add core lines the budget does not have, and the issue does not ask for one.

## Clarifications

### Session 2026-10-20

- Q: Does `feature rename` commit, or leave the move staged for the person to commit? → A: It commits the move and the structural rewrites as one commit, with the attribution `task verify` uses. (source: assumption) — `task begin` then starts from a clean tree, so the issue's third bullet holds with no step in between, and the mechanical change stays apart from the person's own edits of the listed matches.
- Q: What counts as "inside a quoted string"? → A: Between `"` or `'` on the line (a `'` between two letters is an apostrophe), between backticks outside Markdown, or inside a Markdown fenced code block. Inline backticks in Markdown are code spans and do not count. (source: assumption) — task rows declare files in inline backticks, and those paths must follow the folder. The three rocksteady cases all stay untouched under this rule (research R3).
- Q: Which text is a match to list: the full old name only, or also the bare number? → A: The full old name, and the phrase `feature <NNN>` in any case. A bare `003` is not searched. (source: assumption) — the rocksteady replacement used exactly these two, and its fixture held only `feature 003`. A bare number matches dates, ports and counts.
- Q: What happens to the records in other checkouts of the repository? → A: The same command, run there after the commit arrives, finds the folder moved and carries only that checkout's records over, committing nothing. (source: assumption) — `.dk/runs/` is per checkout. Without this, the other checkout would silently lose its holds and its NOT VERIFIED flag.
- Q: Must the new name be given? → A: No. Without it, the number is the next free one as `feature new` picks it, and the slug is kept. A number alone keeps the slug too. (source: assumption) — renumbering after a collision is the case the issue reports, and the next free number is the one `feature new` would have picked.

