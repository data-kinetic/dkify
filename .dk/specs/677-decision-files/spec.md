# Feature specification: decisions that two branches can each add and merge without a conflict or a renumber

**Feature**: `677-decision-files`   **Branch**: `677-decision-files`   **Created**: 2026-10-18
**Input**: data-kinetic/dkify#706, relayed by Philipp's chief-of-staff (Plane DKOSPLAT-122) on 2026-10-18 for planning only. Every command that records a decision appends it to `.dk/memory/decisions.md` with the "next D-number" (`dk-plan.md:30`, `dk-constitution.md:44`, `dk-stage.md:43`, and `dk-build.md:47`, v3.8.1). Two branches that each add a decision take the same next number for different decisions, and the append-only file conflicts on every parallel merge. Seen in data-kinetic/rocksteady on 2026-10-14: main (`4230778`, #77) merged into `fix/engineering-channel-reports`. Both sides had written D014–D019 for different decisions. Main went on to D026, so the branch's six were renumbered to D027–D032 by hand across `decisions.md`, `analysis.md`, `memory/changelog.md` and `memory/context.md` (commit `20f3da6`) before the merge (`6fc563a`) could be resolved. `lessons.md` and `stack.md` conflicted in the same merge, because both sides had appended. dkify's own `decisions.md` shows the same thing. D006 and D007 (2026-10-10) sit before D008–D013 (2026-10-06) because those numbers were taken when the context-mode branch merged. Five open branches append D015–D026 today, each from a range reserved by hand. Ask: one file per decision, `.dk/memory/decisions/<yyyy-mm-dd>-<slug>.md`, with its slug as the id (`D-2026-10-13-slack-ids-once`), cited by that id; an index that is generated, not hand-edited (e.g. `dkify decisions list`); existing `D###` ids still valid; lessons in the same shape, or at least `merge=union` in a `.gitattributes` that dkify writes. Done when two branches each add a decision through `/dk-plan` and merge with no conflict and no renumbering, and an old `D014` reference still resolves.

## User scenarios

### US1 — Two branches each record a decision and merge cleanly (P1)

A team runs features in parallel. Each branch's `/dk-plan` (or `/dk-constitution`, `/dk-stage`, `/dk-build`) records the decisions it makes. When one branch is merged into the other, both sets of decisions arrive intact. Nobody resolves a conflict, and nobody renumbers a decision or edits a citation.

**Why this priority**: this is the failure in the issue. It costs a hand renumber across several files on every parallel merge, and the hand renumber carries risks of its own (#705).

**Independent test**: in a scratch repository, two branches each run the exact recording command that `/dk-plan` tells an agent to run, then one merges into the other. `git merge` exits 0, `git status` is clean, and both records are present under the ids each branch printed.

**Acceptance scenarios**:

1. **Given** a project and two branches from the same commit, **When** each branch records a different decision through the recording command and one branch is merged into the other, **Then** the merge exits 0 with no conflict, and both records are present with the ids they were created with.
2. **Given** a recorded decision, **Then** it lives in its own new file, named for its date and slug. Its id is `D-<yyyy-mm-dd>-<slug>`, and its first line carries that id, the title and the date, followed by the Decision, Why and Consequences fields.
3. **Given** the command bodies that record decisions (`/dk-plan`, `/dk-constitution`, `/dk-stage`, `/dk-build`), **Then** each one says to record a decision with the recording command and to cite it by its id. None says to append to the numbered file or to take a next number. Their summaries report the ids recorded.
4. **Given** a decision file with that date and slug already exists in the checkout, **When** the same title is recorded again that day, **Then** nothing is written, and the refusal names the existing file and how to choose another slug.

### US2 — Old numbered references still resolve, and one list shows every decision (P1)

A reader meets `D014` in a plan, a commit message or a spec written before this change, and wants the decision it names. Someone else wants to see every decision the project has made, old and new, in one place. Nobody maintains that list by hand.

**Why this priority**: existing projects hold years of numbered references. If those stop resolving, the change destroys the history it is meant to protect. A list that someone has to maintain by hand would conflict on merge exactly like the file it replaces.

**Independent test**: in a project whose numbered file holds D001–D014 and whose decisions directory holds new records, looking up `D014` prints that entry and its line. The listing shows the numbered and the per-file decisions together, and writes nothing to the repository.

**Acceptance scenarios**:

1. **Given** a numbered file that holds `## D014 — … (2026-10-09)`, **When** `D014` is looked up (also written as `D14` or `d014`), **Then** the entry's text, from its heading to the next heading, is printed with its file and line.
2. **Given** a recorded decision `D-2026-10-18-decision-files`, **When** it is looked up by its full id, by `2026-10-18-decision-files` or by `decision-files`, **Then** its file's text is printed with its path.
3. **Given** a project with numbered entries and decision files, **When** the decisions are listed, **Then** every decision appears once, with its id, date, title and location. The numbered entries come first, in file order, then the files by name. Nothing is written to the repository.
4. **Given** an id that matches nothing, **When** it is looked up, **Then** the command exits 1 and says so. **Given** an id that matches more than one record (a number used twice in the numbered file, or a slug recorded on two dates), **Then** it exits 1, names every match and says how to be specific. It never picks one.
5. **Given** any dkify command runs, **Then** the numbered file is left byte for byte as it was. A new project gets no numbered file at all.

### US3 — Lessons appended on two branches merge cleanly (P2)

Two branches each add a lesson to `.dk/memory/lessons.md`. Merging one into the other keeps both lessons, with no conflict.

**Why this priority**: the same merge in the issue conflicted on `lessons.md`. Lessons have no ids, so git's union merge driver is enough. It is P2 because it costs a manual merge, not a renumber.

**Independent test**: after `dkify init` (or `sync`) and a commit, two branches each append a lesson, and one merges into the other. The merge exits 0, and both lessons are present.

**Acceptance scenarios**:

1. **Given** a project `dkify sync` has rendered, **Then** `.gitattributes` holds a dkify-owned block that gives `.dk/memory/lessons.md` git's union merge driver. The block's content depends only on the dkify version, so it is identical on every branch.
2. **Given** two branches that each append a lesson, **When** one merges into the other or is rebased onto it, **Then** git keeps both sides' lines, with no conflict.
3. **Given** a `.gitattributes` with the project's own lines, **When** sync writes its block, **Then** every line outside the block is kept as it was. **Given** the project already sets attributes for that pattern outside the block, **Then** the block leaves the pattern out, so the project's choice stands.
4. **Given** a `.gitattributes` whose block is missing or stale, **When** `dkify sync --check` runs, **Then** it reports the file as drift. dkify's own repository commits its render.
5. **Given** two branches that each append a numbered entry to the old `decisions.md`, **When** one merges into the other, **Then** git still reports a conflict. That file never gets the union driver, because union would silently merge two different decisions under one number.

### US4 — A decision record that cannot be cited safely is reported (P3)

A maintainer wants a hand-made mistake caught before it spreads into citations. Examples: a file in the decisions directory with no date in its name, a heading that disagrees with its file name, or a number used twice in the numbered file.

**Why this priority**: the recording command makes these mistakes unlikely, but agents and people edit files by hand. A check that passes them silently would let the ids drift.

**Independent test**: plant each mistake in a scratch project. The listing exits 1 and names each one. A control project without them exits 0.

**Acceptance scenarios**:

1. **Given** a file in the decisions directory not named `<yyyy-mm-dd>-<slug>.md`, **When** the decisions are listed, **Then** the listing exits 1, names the file and says it has no id.
2. **Given** a decision file whose first heading does not start with the id its name gives, **Then** the listing exits 1 and names it.
3. **Given** a number that heads two entries in the numbered file, **Then** the listing exits 1 and names both lines.
4. **Given** none of these mistakes (and also no decisions at all), **Then** the listing exits 0.

### Edge cases

- **The same date and slug on two different branches.** That is two new files at one path. git reports an add/add conflict, and that conflict is the signal. The branch that merges second renames its file and its citations before it merges. Within one checkout, the recording command refuses the duplicate (US1 #4).
- **A title with no letters or digits** (or only characters the slug drops) and no explicit slug: the recording command refuses and asks for `--slug`. A malformed `--date` is refused the same way.
- **A project with no numbered file and no decisions directory**: the listing says there are no decisions yet and exits 0. A lookup exits 1.
- **A numbered heading without a date** (`## D003 — title`): it is listed with no date and still resolves.
- **A 3.x project with an existing `.gitattributes`** (3.x wrote union lines for feature memory files without a dkify block): those lines are kept as the project's own, and the block is appended after them.
- **A `.gitattributes` that is a symlink**: sync neither replaces it nor writes through it. It says so, as it does for `AGENTS.md` (#430).
- **A lesson removed on one branch, right where the other branch appended one**: the union driver keeps the removed lesson, so it comes back. The upgrading notes say so (research R4).
- **A background `dkify setup --sync-all` rewrites `.gitattributes` while a task is open**: the change is not counted as that task's work. A task that declares `.gitattributes` commits it.

## Requirements

### Functional requirements

- **FR-001**: Recording a decision MUST create one new file under `.dk/memory/decisions/`, named `<yyyy-mm-dd>-<slug>.md`, with the id `D-<yyyy-mm-dd>-<slug>`. The slug comes from the title unless one is given, and the date is today unless one is given. The file's first line is a heading carrying the id, the title and the date, followed by the Decision, Why and Consequences fields. *(US1)*
- **FR-002**: Recording MUST refuse, and write nothing, when that file already exists in the checkout; the refusal names the file and says to give another slug. It MUST refuse the same way when the title has no usable characters and no slug is given, or the date is not `yyyy-mm-dd`. *(US1)*
- **FR-003**: Recording MUST NOT read or write a shared counter, the numbered file, an index, or any other branch's state. Its id needs no number source, unlike feature numbers (#704). *(US1)*
- **FR-004**: Every command body that records decisions (`/dk-plan`, `/dk-constitution`, `/dk-stage`, `/dk-build`) and the stage-status template MUST record decisions with the recording command and cite them by id. None may tell an agent to append to `.dk/memory/decisions.md` or to take a next D-number, and their summaries report ids. *(US1)*
- **FR-005**: A listing MUST show every decision, numbered entries and per-file records alike, with id, date, title and location. It is computed from the files every time it runs, and nothing it produces is written to the repository. *(US2)*
- **FR-006**: A lookup MUST resolve a numbered id (`D014`, `D14`, `d014`) to its entry in `.dk/memory/decisions.md`, and a new id, its date-and-slug or its bare slug to its file. It prints the record's text and location. *(US2)*
- **FR-007**: A lookup that matches nothing MUST exit 1 and say so. One that matches more than one record MUST exit 1, name every match and say how to be specific, and never choose one. *(US2, US4)*
- **FR-008**: The listing MUST report, and exit 1 for, each record that cannot be cited safely: a decisions-directory file not named `<yyyy-mm-dd>-<slug>.md`, a file whose first heading does not start with its id, and an id used twice. Otherwise it exits 0, including when there are no decisions. *(US4)*
- **FR-009**: No dkify command may migrate, rewrite or delete an existing `.dk/memory/decisions.md`. `init` MUST NOT seed one in a new project. *(US2)*
- **FR-010**: `sync`, and so `init`, MUST maintain a dkify-owned block in `.gitattributes` that gives `.dk/memory/lessons.md` git's union merge driver. The block's content depends only on the dkify version. Lines outside it are the project's and are kept. A pattern the project already sets outside the block is left out of the block. A symlinked `.gitattributes` is refused, with a warning, the way sync treats `AGENTS.md`. *(US3)*
- **FR-011**: `sync --check` MUST report a missing or stale `.gitattributes` block as a change. dkify's own repository MUST commit its render. *(US3)*
- **FR-012**: The block MUST NOT give `.dk/memory/decisions.md` the union driver, so that two branches taking the same number still conflict instead of merging into a silent duplicate. *(US2, US3)*
- **FR-013**: A change to `.gitattributes` that an open task did not declare MUST NOT count as that task's work. One the task declares MUST be committed with it, as for `.gitignore`. *(US3)*
- **FR-014**: In Codex, the listing and the lookup MUST run without a prompt, because they only read. Recording keeps Codex's prompt. *(US2)*
- **FR-015**: The upgrading notes MUST say what changes for an existing project:
  - new decisions are files;
  - old ids still resolve;
  - `.gitattributes` gains a block to commit;
  - removing a lesson can bring it back under a union merge. *(US1, US2, US3)*

### Key entities

- **Decision record**: one decision. It has an id, a title, a date, the Decision, Why and Consequences text, and a location. It is either a **numbered entry** (a `## D### — title (date)` section of the old `decisions.md`, read only) or a **decision file** (`.dk/memory/decisions/<date>-<slug>.md`, id `D-<date>-<slug>`).
- **Decision listing**: every decision record and every problem that makes an id unsafe to cite, computed when it is asked for and never stored.
- **Merge-attributes block**: dkify's marked block in `.gitattributes`, the same on every branch of a project at one dkify version, naming the append-only memory files git merges with the union driver.

## Success criteria

- **SC-001**: In a test repository, two branches that each record a decision through the command `/dk-plan` prescribes merge with `git merge` exiting 0, no conflicted path, and both records present under unchanged ids. *(Done-when 1)*
- **SC-002**: In a project whose numbered file holds D001–D014, looking up `D014` prints that entry and its line number, and the listing shows all fourteen beside the new records. *(Done-when 2)*
- **SC-003**: After `dkify init` and a commit, two branches that each append a lesson merge with no conflict, and both lessons are kept. Two branches that each append a numbered decision still conflict.
- **SC-004**: Every new check fails on a planted violation and stays silent on its control:
  - each listing problem;
  - a stale or missing `.gitattributes` block, in a project and in dkify's own tree;
  - a command body that says "next D-number";
  - an undeclared `.gitattributes` change absorbed by a task.
- **SC-005**: The feature's core-line cost is measured and recorded against the budget. The feature never edits the budget itself.

## Assumptions

- **Lessons get the union driver, not one file each** (see Clarifications). `lessons.md` is a curated file capped at about 200 lines, a cap `MEMHY` (PR #712) enforces. Splitting it into files would break the cap and the curation that `/lessons-learned` does.
- **Feature memory files keep today's handling.** These are `.dk/specs/*/memory/*.md`. Swarm merges their appends (`swarm._append_merge`, #462), and two branches rarely touch the same feature's memory. The issue's third file, `stack.md`, is not a file dkify writes.
- **Supersession stays a sentence in Consequences** ("supersedes D014"). No new field or command handles it.
- **Committing dkify's own `.gitattributes` render, and the one pointer line at the top of dkify's own `decisions.md`, is part of this feature.** The pointer line touches only the header. Open branches append at the file's end, so they do not conflict with it (research R6).

## Clarifications

### Session 2026-10-18

- Q: What is a new decision's id? → A: `D-<yyyy-mm-dd>-<slug>`, the slug derived from the title (the issue's shape, e.g. `D-2026-10-13-slack-ids-once`) (source: assumption). Rationale: readable and greppable. It needs no counter, and two branches collide only on the same day with the same slug.
- Q: What happens when the same date and slug are recorded twice? → A: in one checkout the recording command refuses. Across branches, git's add/add conflict surfaces it, and the second branch renames its file before it merges (source: assumption). Rationale: a silent suffix would hide a likely duplicate decision. Scanning every ref at creation would need the #704 machinery, and the case is rare. Rejected: a random or branch suffix (ugly ids); a scan of every ref.
- Q: Where does the index live? → A: it is computed by the listing every time it runs and never committed or written (source: assumption). Rationale: a committed index that every branch regenerates conflicts on every parallel merge, which is the very problem. A gitignored index goes stale and is invisible in review.
- Q: What happens to the numbered `decisions.md`? → A: it stays where it is, never rewritten, and is read as aliases. New projects get none (source: assumption). Rationale: a migration would cause a modify/delete conflict for every open branch that still appends to it (five in dkify today), and it would rewrite text that other documents quote.
- Q: Lessons as files, or the union driver? → A: the union driver, through a dkify-owned `.gitattributes` block. `decisions.md` is deliberately left out of it (source: assumption). Rationale: union keeps `lessons.md` one curated file under MEMHY's cap. A spike showed that union on `decisions.md` merges two different D015 entries into a silent duplicate (research R4).
