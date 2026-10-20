# Feature specification: rename or renumber a feature without rewriting the history it quotes

**Feature**: `739-feature-rename`   **Branch**: `739-feature-rename`   **Created**: 2026-10-20   **Re-scoped**: 2026-10-20, against v3.9.0
**Input**: data-kinetic/dkify#705, "feature rename: renumber a feature without rewriting the history it quotes". Philipp's chief-of-staff relayed it for planning (Plane DKOSPLAT-122, 2026-10-20). Planned first on PR #750 (`678-merged-head-gates`, 07e8476b). Re-scoped after origin/main (36690320, v3.9.0) was merged in at fe07f95e.

dkify had no command to rename or renumber a feature (#523 asked for one). After a number collision the only fix was a hand edit across the spec folder, code comments, tests and memory files. A plain find-and-replace also rewrites text that records what really happened.

The issue's example comes from a real repository on 2026-10-14. Feature `003-…` became `004-…`, touching 33 files. Replacing the name and `feature 003` everywhere also changed three quoted facts, and each had to be reverted:
- a captured RPC answer under `tests/fixtures/`, whose real card on the live board is titled with `(feature 003)`;
- the quickstart command that created that card;
- the changelog's record of the branch a script actually made, `feature/003-…`.

The tests and examples here use neutral names for the same three cases: `003-team-reports`, `tests/fixtures/reports/board-comment-rpc.json`, `probe: board comment (feature 003)` and `feature/003-team-reports`.

The issue's Done when:
- on a fixture repo, rename moves the folder and the headers, and leaves a fixture file that contains the old name untouched;
- that fixture is listed in the printed matches;
- `task verify` works under the new name without a manual `graph adopt`.

## What v3.9 already does

v3.9.0 ships `dkify feature rename <old> <new>` (005 T009, commit 7446f0e5, merged in #744 at fe501ff3). Line numbers are at 36690320.
- `<new>` is `NNN-slug`, or a slug that keeps the number (`features.py:160-164`). `<old>` resolves as `feature use` resolves it (`:158`).
- The folder moves with `git mv` when its spec is tracked, else with `os.replace` (`:179-184`). The move is staged, not committed.
- In the folder's own Markdown, and nowhere else, it rewrites:
  - a `**Feature**:` value written without backticks;
  - the `**Feature dir**:` value;
  - every `.dk/specs/<old>/` path (`:186-198`).
- The recorded active feature follows when it was `<old>` (`:199-206`).
- It refuses:
  - an existing target or the same name (`:165-167`);
  - an open task of the feature (`:170-171`);
  - a `prepared` or `unverified` swarm run of the feature (`:172-178`).

  Each refusal is a `FeatureError`, exit 1 (`cli.py:124-126`).
- `tasks.jsonl` is append-only history and keeps the old name (`:151-153`, `:208`).
- `/dk-specify` names the command as the repair (`share/commands/dk-specify.md:19`).
- #708's NOT VERIFIED flag reads `full-gates.json`, keyed by head, not by feature (`gates.py:589-631`), so a rename cannot silence it.

So the issue's first Done-when bullet is met for a fixture. Its second and third are not. I checked both on 2026-10-20 in a scratch repository with this branch's dkify (research R11):
- **Nothing is listed.** The rename prints the move, each file it rewrote, and its note. Every match it left is passed over without a word, including stale paths into the old folder from outside it.
- **The records do not follow.** After the rename:
  - a task whose latest attempt was `blocked` shows `runnable`, and `task begin` starts it;
  - a task `awaiting_merge` shows `runnable`, and `task begin` starts it again;
  - the next attempt of a task that failed once is numbered 1, not 2;
  - on the old branch, every command without `--feature` stops with "not a feature branch and no active feature is recorded".
- **dkify's own header form is missed.** The spec, plan and checklist templates write `**Feature**: \`NNN-name\`` (`share/templates/spec.md:3`). v3.9's rule expects no backtick, so a spec dkify wrote keeps the old name in its header. First-line titles such as `# Tasks: 003-x` are not rewritten either.
- **A number is not a number.** `rename 003 004` makes `003-004`, because digits are taken as a slug. A renumber into a number another branch holds is not refused, so it can recreate the collision it was meant to repair.
- **A `task verify` before the person commits the staged move splits it.** I ran verify straight after the rename. Its commit held the new `tasks.md` and the task's file, while the old folder's deletion and the rest of the move stayed staged. HEAD then holds both folders' `tasks.md`.

This feature does only those five things.

## User scenarios

### US1 — Renumber a colliding feature in one command (P1)

Two branches took the same feature number. A developer or an agent renumbers theirs with one command. The folder moves, and the headers that name it follow, in the form dkify itself writes them.

**Why this priority**: this is the issue.

**Independent test**: in a temporary repository, create feature `003-team-reports` from dkify's templates. Run `dkify feature rename 003 004`. The folder is at `004-team-reports`. The `**Feature**:` value and each first-line title say `004-team-reports`.

**Acceptance scenarios**:

1. **Given** spec, plan and tasks with `**Feature**: \`003-x\`   **Branch**: \`003-x\`` and first lines `# … 003-x`, **When** `dkify feature rename 003-x 004-x` runs, **Then** the Feature value and the titles say `004-x`, and the Branch value stays `003-x`. *(T016)*
2. **Given** only a number, `dkify feature rename 003 004`, **When** it runs, **Then** the new name keeps the slug: `004-x`. *(T019)*

### US2 — History stays as it was, and every other match is listed (P1)

The person needs to see every place the old name or number still appears, sorted so that they can decide quickly. dkify must never change a fixture, a quoted string or a record of what happened.

**Why this priority**: the issue's second Done-when bullet. v3.9 already leaves history alone, because it rewrites nothing outside the folder. But it says nothing about what it left.

**Independent test**: plant the issue's three cases in the repository from US1. After the rename, each file is byte-for-byte as before (true on v3.9), and each line is printed under its group with its `path:line`.

**Acceptance scenarios**:

1. **Given** a file under a fixtures directory that holds the old name or `feature 003`, **When** the rename runs, **Then** the file is unchanged and its lines are listed under `fixtures`. *(unchanged: v3.9; listed: T018)*
2. **Given** the old name or `feature 003` anywhere outside the rewrites (the changelog's branch record, a quickstart command, a code comment, a test, a path into the old folder from outside it, an untracked file), **When** the rename runs, **Then** it is not rewritten. It is listed as `path:line: text` under `fixtures`, `tests`, `docs` or `code`. *(T018)*
3. **Given** `--json`, **When** the rename runs, **Then** the result carries the same matches under `matches`, each with `path`, `line` and `text`. *(T018)*

### US3 — The work goes on under the new name, with nothing to repair (P1)

After the rename and its commit, the developer or agent continues the feature. dkify must treat the renamed feature as the same feature: its holds, its waits for a merge and its attempt counts carry over. No `feature use`, `--feature` or hand edit is needed.

**Why this priority**: the issue's third Done-when bullet. Without it, a renamed feature silently re-runs held and merged work.

**Independent test**: on branch `003-x`, verify T001, fail T002 once, plant a `blocked` T003 and an `awaiting_merge` T004. Rename to `004-x` while still on branch `003-x`, and run the commit command it printed. Then:
- `dkify tasks` names `004-x`, with T001 landed, T003 held and T004 awaiting merge;
- `task begin T002` and `task verify T002` record attempt 2.

**Acceptance scenarios**:

1. **Given** the rename ran on branch `003-x`, **When** `dkify tasks`, `task begin` or `task verify` runs without `--feature`, **Then** it works on `004-x`. The rename recorded `004-x` as this checkout's active feature, because the branch no longer names a feature. *(T017)*
2. **Given** attempts recorded for `003-x` in this checkout, **When** the rename runs, **Then** each task's latest attempt is appended once more under `004-x` with `renamed_from: "003-x"`. Every line already in `tasks.jsonl` stays byte for byte. *(T017)*
3. **Given** T002 failed once under `003-x`, **When** it is verified under `004-x`, **Then** the attempt is numbered 2. *(T017)*
4. **Given** a task whose latest attempt was `blocked` or `awaiting_merge`, **When** `dkify tasks` runs after the rename, **Then** it is still held or still awaiting merge. *(T017)*
5. **Given** another checkout of the same repository that takes the rename commit, **When** `dkify feature rename 003-x 004-x` runs there, **Then** it finds the folder already moved, carries only that checkout's records and the active feature, changes no tracked file, and says so. *(T017)*

### US4 — The branch is left alone, and the way on is printed (P2)

A pull request's head ref cannot be renamed, so dkify never renames or creates a branch on its own (true on v3.9). It prints the commit for the staged move, and the commands for a branch named like the feature for the person who wants one.

**Why this priority**: part of the issue's ask. The commit command also prevents the split commit of research R11.

**Independent test**: after the rename on branch `003-x`, the branch is still `003-x`, no branch `004-x` exists, and the output holds the commit command, `git switch -c 004-x` and `git push -u origin 004-x`.

**Acceptance scenarios**:

1. **Given** the rename ran, **When** it reports, **Then** the current branch is unchanged, no branch was created or deleted, and the output gives the three commands. It says to commit the move before the next task, and to open a new pull request from a new branch. *(T018)*

### US5 — A renumber that would collide is refused (P1)

**Why this priority**: a renumber exists to repair a collision. Moving into a number another branch holds makes a new one.

**Independent test**: a spec `004-elsewhere` on a pushed branch makes `rename 003-x 004-x` exit 1. The message names the next free number, and the tree, the index and HEAD are as they were.

**Acceptance scenarios**:

1. **Given** a new number that another branch, the specs on a branch, or another worktree already uses (as `feature new` counts them, #704), **When** the rename runs, **Then** it refuses with exit 1, like v3.9's other refusals, and names the next free number. *(T019)*
2. v3.9 already refuses an existing folder, the same name, an open task of the feature, and a `prepared` or `unverified` swarm run of it.

### Edge cases

- **Only the slug changes** (`003-x` to `003-y`): the number is the feature's own, so the number check does not apply. v3.9's folder check does.
- **A second rename** (`004-x` to `005-x`): the latest attempt under `004-x` is carried, and its `renamed_from` says `004-x`. A task that already has an attempt under the new name is not carried again, so a re-run never stacks copies.
- **The rename is interrupted** after the folder moved: v3.9 left the move staged. A re-run with the full names takes the already-moved path and carries the records.
- **A feature whose folder was never committed**: v3.9 moves it with `os.replace`. The commit command printed then has nothing to commit for the folder, and git says so.
- **A longer name that starts with the old one** (`003-x-extra`): `git grep -F` matches it, and it is listed, not rewritten. Listing is the safe direction.
- **Events, nudges and attempt bundles** (`events.jsonl`, `nudges.jsonl`, `<run>/snapshot.json`): history, never rewritten.
- **Plugins' own records** (the Jev connector's data dir, the Plane plugin's bindings): not dkify's, not touched. UPGRADING says so.
- **The old branch still carries the old number.** `feature new` keeps counting it (`taken_numbers`, #704) until the person deletes the branch. That is correct: the number is still in use there.

## Requirements

### Functional requirements

Each FR keeps its id from the first plan. Where v3.9 meets it, it says so, with the evidence.

- **FR-001**: The system MUST offer `dkify feature rename <old> <new>`. `<old>` is resolved as `feature use` resolves it. `<new>` is a full name, or a slug that keeps the number. *Met by v3.9: `features.py:158-164`, `cli.py:120-121`, `:235-237`.* `<new>` given as digits MUST keep the slug. *(T019; v3.9 makes `003-004`)* The form with no `<new>` is dropped: v3.9 requires it (`cli.py:318-319`), and the taken-number refusal names the next free number instead.
- **FR-002**: The system MUST move `.dk/specs/<old>/` to `.dk/specs/<new>/` with git, taking untracked files inside the folder with it. *Met by v3.9: `features.py:179-184`.*
- **FR-003**: The system MUST rewrite only these structural references:
  - (a) in the moved folder's Markdown, the `**Feature**:` value in the templates' backticked form, and a first line that starts with `#` and holds the old name. *(T016; v3.9 rewrites the `**Feature**:` value only without backticks)*;
  - (b) dkify's JSON in the folder: *dropped*. v3.9 rewrites Markdown only, so these values are listed by FR-005 instead;
  - (c) the path `.dk/specs/<old>/` in the moved folder's Markdown. *Met by v3.9: `features.py:192`.* Outside the folder, the path is listed by FR-005, not rewritten (D-20261020-rename-lists-matches).
- **FR-004**: The system MUST NOT rewrite a fixture, a match inside a quoted string, or any match outside FR-003. *Met by v3.9 for everything outside the folder, because it rewrites nothing there (`features.py:186-198`).* Inside the folder, a quoted `.dk/specs/<old>/` in the feature's own Markdown is rewritten. It still points at the moved folder, so it stays true.
- **FR-005**: The system MUST report every match it did not rewrite, of the old name or of the phrase `feature <NNN>` (any case), in tracked and untracked files that git does not ignore. Each is shown as `path:line: text`, grouped as `fixtures`, `tests`, `docs` or `code` by the file's path. The same grouping appears in the JSON result as `matches`. *(T018)*
- **FR-006**: The system MUST carry this checkout's records of the feature over to the new name, append-only:
  - each task's latest attempt under the old name is appended under the new name, with `renamed_from`, unless the task already has an attempt under the new name;
  - the recorded active feature becomes the new name when it was the old one *(v3.9)*, or when the current branch is the old name *(T017)*;
  - full-gates runs are keyed by head (`gates.py:589-631`), and an open swarm run is refused (`features.py:172-178`), so neither has anything to carry.
- **FR-007**: After a rename and its commit, `dkify tasks`, `task begin`, `task verify`, `stage` and `swarm` MUST work on the new name with no further step. The task states that come from attempts (held, awaiting merge) carry over, and so does the attempt count. A carried line is not counted as an attempt by `report` or `usage`. *(T017)* #708's merged-head flag needs nothing: it is keyed by head. #666's unverified swarm flag needs nothing either: v3.9 refuses the rename while such a run exists.
- **FR-008**: The rename commits: *dropped*. v3.9 stages the move. FR-010 prints the commit command instead.
- **FR-009**: When `.dk/specs/<old>/` does not exist and `.dk/specs/<new>/` does, and both are full names, the system MUST carry the records over (FR-006), change no tracked file, and say that it found the folder already moved. *(T017)*
- **FR-010**: The system MUST NOT rename, create, delete or switch a branch. *Met by v3.9: `rename` calls no branch command.* It MUST print three commands. First, the commit of the staged move, to run before the next task. Then the commands that create and push a branch named like the new feature. It MUST say that a pull request's head ref cannot be renamed. *(T018)*
- **FR-011**: The system MUST refuse, change nothing, and name the remedy, in these cases:
  - **new name invalid**: the new name has no usable characters, or equals the old. *Met by v3.9: `features.py:162-167`.*
  - **folder exists**: the target folder already exists. *Met by v3.9: `features.py:165-167`.*
  - **task or swarm run open**: a task of the feature is open, or a swarm run of it is `prepared` or `unverified`. *Met by v3.9: `features.py:170-178`.*
  - **number taken**: the new number differs from the old and is already taken as `feature new` counts it; the refusal names the next free one. *(T019)*

  Each refusal exits 1, as v3.9's do. The exit 2 of the first plan, and the refusals tied to its commit (a dirty tree, no git, a failed commit), are dropped with FR-008.
- **FR-012**: The guidance that names a feature number MUST name the rename as the repair for a collision. *Met by v3.9: `share/commands/dk-specify.md:19`.*

### Key entities

- **Structural reference**: text that names the feature's location or identity, and that the rename rewrites: the folder, its Markdown's `**Feature**:`, `**Feature dir**:` and first-line title, and `.dk/specs/<old>/` paths in that Markdown.
- **Match**: any other line holding the old name or `feature <NNN>`. It has a path, a line number, its text, and a group (`fixtures`, `tests`, `docs`, `code`).
- **Carried attempt**: a `dk.task-attempt.v1` line appended under the new name with `renamed_from`. It copies a task's latest attempt under the old name. It is state, not an attempt: `report` and `usage` skip it.

## Success criteria

- **SC-001**: On a repository with the issue's three cases, one `dkify feature rename` call moves the folder and the headers in the templates' form. It changes none of the three quoted facts, and lists each of them with its `path:line`.
- **SC-002**: After the rename and the commit it printed, `task begin` and `task verify` of the next task succeed under the new name, with no other command run in between.
- **SC-003**: Every task state and attempt count that `dkify tasks` showed for the old name before the rename shows for the new name after it.
- **SC-004**: The taken-number refusal leaves the tree, the index, HEAD and `.dk/runs/` as they were.
- **SC-005**: *Dropped with FR-008* (v3.9 does not commit).
- **SC-006**: What this feature adds to `src/dkify` is stated per row in the plan, after a trim of the code it touches. It is measured by every code row, and `CORE_LINES` is never raised inside this feature.

## Assumptions

- **v3.9's choices stand.** These are Nick's shipped design:
  - the move is staged, not committed;
  - nothing outside the folder is rewritten;
  - `tasks.jsonl` keeps the old name as history;
  - refusals exit 1.

  This feature adds to them and reverses none.
- **"Without a manual graph adopt" means without any manual step but committing the move.** 3.5 and later have no graph adoption. The equivalent is that each task's state and attempt count follow the feature. The commit is the person's, as v3.9 leaves it, and the rename prints it.
- **Matches are found with one `git grep`** over tracked and untracked, non-ignored files, case-insensitive, for the full old name and for `feature <NNN>`. A bare `003` is not searched, because it matches dates, ports and counts. `.dk/runs/` is ignored, so records are never listed.
- **Fixtures, tests and docs are found by path** (research R4). There is no config key for more.
- **Only the latest attempt per task is carried.** It decides the task's state (`state.py:134-199`), and with `prior` read as the highest attempt number it decides the next number. Copying every line would double the history.
- **The records are per checkout**, as `.dk/runs/` is gitignored. Other checkouts carry theirs by running the same command after they take the commit (FR-009).

## Clarifications

### Session 2026-10-20

- Q: Does `feature rename` commit, or leave the move staged for the person to commit? → A: First answered "it commits". **Superseded on the re-scope**: v3.9 stages the move. The rename now prints the commit command and says to run it before the next task (FR-010). The split commit of research R11 is the reason the command is printed. Whether rename should commit by itself is a question for Nick (plan § For Nick).
- Q: What counts as "inside a quoted string"? → A: First answered with a quote and fence rule. **Superseded on the re-scope**: v3.9 rewrites nothing outside the folder, so nothing there needs the rule. Every match there is listed.
- Q: Which text is a match to list: the full old name only, or also the bare number? → A: The full old name, and the phrase `feature <NNN>` in any case. A bare `003` is not searched. (source: assumption) The example's replacement used exactly these two, and its fixture held only `feature 003`.
- Q: What happens to the records in other checkouts of the repository? → A: The same command, run there after the commit arrives, finds the folder moved and carries only that checkout's records. (source: assumption) `.dk/runs/` is per checkout.
- Q: Must the new name be given? → A: Yes, as v3.9's CLI requires. A number alone keeps the slug. (source: v3.9, `cli.py:318-319`; the re-scope)
- Q: Rewrite the records in place, as first planned, or append? → A: Append each task's latest attempt with `renamed_from`. (source: the re-scope) v3.9 states that `tasks.jsonl` is append-only history (`features.py:151-153`), and appending keeps that true.
