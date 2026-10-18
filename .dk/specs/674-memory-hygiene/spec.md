# Feature specification: a memory-hygiene tag a project can add — memory and context files tell the truth

**Feature**: `674-memory-hygiene`   **Branch**: `674-memory-hygiene`   **Created**: 2026-10-16
**Input**: Plane DKOSPLAT-65 ("DK-OS 4 Context and memory hygiene", owner Philipp, reviewer Nick) and its dkify
half DKOSPLAT-64 ("dkify S7–S8 Context files + memory hygiene", re-dated to 2026-10-23: "Philipp to ship the
rule"). dk-os feature `010-dkos-claims-enforced` holds Stage 5 part B (T035–T038: a `MEMHY` tag, its budgets and
planted/control fixtures) on blocker X-2 / STAGE-B004, because dkify #512 shipped memory merges, scoped blocker
ids and a truthful context block but left the capability-ledger row `memory-hygiene` `planned` ("the lessons cap
is not part of DKOSPLAT-64"). dk-os's unblock condition, re-checked 2026-10-09 and recorded by dk-os #124: a dkify
release ships that row "as a tag-runnable command, or a doctor check, with typed budget keys, and says where a
resolved blocker goes". dk-os may not write its own checker (its FR-005, A-1, A-9). The DK-OS roadmap epic B5 is
"Memory and context files tell the truth": no dangling references, no stale claims (dk-alchemy's version of the
dangling-path check is 080's `check-memory-refs.py`, #2581, closed under D-31). dkify's core line budget is a gate
(13,399 of 13,500 non-blank lines on `main` @ `f6212585`, v3.8.1); raising it takes an owner ruling.

## User scenarios

### US1 — A project adds the shipped hygiene tag and every hygiene defect fails, named (P1)

A maintainer runs one command to add dkify's memory-hygiene tag (id `MEMHY`) to the project. From then on, an
agent's edit that leaves a memory or context file untruthful is blocked at edit time, and the same defect fails
`dkify tag check` and `dkify check` on the PR. Each violation names the file, the line where there is one, and
what to do.

**Why this priority**: it is the whole of what dk-os's T035–T038 wait for, and the roadmap's B5 outcome.

**Independent test**: add the tag to a fresh project, plant each defect in turn, and run the tag check; each run
fails naming the planted file and line, and a clean tree passes.

**Acceptance scenarios**:

1. **Given** the tag is added, **When** a feature's `memory/context.md` holds more lines than its budget,
   **Then** the check fails naming the file and its line count against the budget.
2. **Given** the tag is added, **When** a feature's `memory/blockers.md`, or the project's lessons file, holds
   more lines than its budget, **Then** the check fails naming the file.
3. **Given** a live blockers file with an entry whose status is Resolved (or Closed, Fixed, Done, Superseded) —
   as a heading section with a `**Status**:` line, or as a one-line bullet ending in `(Resolved)` —, **When** the
   check runs, **Then** it fails naming the file and the entry's line, and says the entry moves verbatim to the
   feature's `memory/archive/blockers-resolved.md`.
4. **Given** a memory or context file in which a level-1 or level-2 heading appears twice, **When** the check
   runs, **Then** it fails at the repeat, naming the line it repeats.
5. **Given** project memory or the agent context file naming a repository path in backticks that does not exist,
   **When** the check runs, **Then** it fails naming the file, line and path.
6. **Given** an agent edits one in-scope file, **When** the edit leaves a defect in that file, **Then** the edit
   is blocked at once with the violation, and an edit to an out-of-scope file is not slowed or blocked by the tag.

### US2 — The tag's catch is provable on planted fixtures; green never means "nothing was looked at" (P1)

A maintainer keeps a violation tree and a compliant control tree beside the code and runs the project's own tag
over each: the violation tree fails with every planted defect named, the control passes. A rule that found no file
to look at says so (SKIP) instead of passing.

**Why this priority**: a gate that has never been seen red is not trusted (dk-os FR-002, SC-014; this repo's
"green must never equal absent").

**Independent test**: run the tag over the shipped violation and control trees from the command line and compare
exit codes and named lines.

**Acceptance scenarios**:

1. **Given** a directory laid out like a project and holding one planted defect per rule, **When** the project's
   tag is run over that directory, **Then** it exits 1 and names each planted file and line, relative to that
   directory.
2. **Given** a compliant copy of the same files, **When** the tag is run over it, **Then** it exits 0.
3. **Given** a tree with no file a rule applies to, **When** the tag runs, **Then** that rule reports SKIP, and a
   run in which nothing could be checked exits 3, as `dkify tag check` already defines.

### US3 — Budgets and scope are the project's, typed, in project config (P1)

The added tag lands in the project's `.dk/config.toml`, where its budgets, scope and messages are the project's to
tune. A budget that is not a positive whole number refuses the tag, so a typo can never silently disable it.

**Why this priority**: dk-os FR-035 sets budgets only in project config, and its X-2 asks for typed budget keys.

**Independent test**: add the tag, change a budget, see the new budget enforced; set it to a string or zero, see
the tag refused by `dkify tag list` and `dkify check`.

**Acceptance scenarios**:

1. **Given** the tag added with defaults, **When** the context budget is lowered in the project config, **Then**
   the next check enforces the new number.
2. **Given** a budget written as text, or as zero or less, **When** tags load, **Then** the tag is refused with a
   message naming the rule, `dkify tag list` exits 1 and `dkify check` fails.
3. **Given** the tag is already in the project config, **When** the add command runs again, **Then** it refuses
   and changes nothing.

### US4 — The workflow says where a resolved blocker goes (P2)

An agent resolving a blocker is told, by the implement guidance and by the violation itself, to move the entry
verbatim to the feature's archive file and leave one pointer line, instead of marking it resolved in place.

**Why this priority**: dkify's own `/dk-implement` says "Never delete a blocker; mark it `Resolved`", which
contradicts a rule that fails resolved entries (dk-os X-2: "the rule has to say where a resolved blocker goes, and
that is dkify's call").

**Independent test**: read the shipped guidance; resolve a planted blocker the way it says; the tag passes and no
line is lost.

**Acceptance scenarios**:

1. **Given** the shipped agent guidance, **When** it covers a resolved blocker, **Then** it says to record the
   evidence, move the entry verbatim to `memory/archive/blockers-resolved.md` and leave one pointer line, and no
   shipped text says to keep a resolved entry in the live file.
2. **Given** an entry moved that way, **When** the tag runs, **Then** it passes, and the archive is not checked.

### US5 — dkify holds its own memory to the rule and the ledger says so (P2)

dkify's own tree passes the tag it ships, and its capability ledger row `memory-hygiene` turns green with the
tests that prove it.

**Why this priority**: dkify dogfoods itself; a rule its own repo would fail is not credible.

**Independent test**: run the shipped tag over dkify's tracked files; read `dkify doctor --self`.

**Acceptance scenarios**:

1. **Given** dkify's tracked tree, **When** the shipped tag runs over it, **Then** it reports no violation (the
   two resolved blockers in `001-dkv3-port` are archived verbatim first).
2. **Given** the ledger, **When** it is read, **Then** `memory-hygiene` is green and every test it lists exists
   and passes.

### US6 — `dkify tag list` shows what can be added (P3)

A maintainer who has not added the tag yet sees it, with the command that adds it, when listing tags.

**Why this priority**: the rendered agent context already tells every project "`dkify tag list` shows what can be
added", which is untrue today; it is the discovery path for the tag.

**Independent test**: in a project without the tag, list tags; in one with it, it is listed once, as configured.

**Acceptance scenarios**:

1. **Given** a project without `MEMHY`, **When** tags are listed, **Then** `MEMHY` appears as available with its
   title and the add command, and the exit code is unchanged.
2. **Given** a project that has added it, **When** tags are listed, **Then** it appears once, as configured.

### Edge cases

- Lines inside fenced code blocks are not read for headings or paths.
- A line carrying `dk:allow <ID> <reason>` is exempt from that tag's heading and path rules; the reason is required.
- Placeholders and globs (`<…>`, `*`, `{…}`, `$`, `…`, `NNN`), URLs, home or absolute paths, `repo:path`
  references to another repository, and a path ending in `/` (a place to put things) are not checked as paths. A
  trailing `:line`, `#anchor`, `.` or `,` is dropped first. A path git ignores (made at run time) is not dangling.
- Only paths whose first segment exists at the repository root are checked, so prose such as `origin/main` or
  `data-kinetic/dkify` is not taken for a path.
- The history files (`decisions.md`, `lessons.md`) and feature memory are not held to the path rule: they record
  what was true when written. Feature memory is still held to budgets, resolved blockers and repeated headings.
- Archive files under a feature's `memory/archive/` are outside the tag's scope.
- A blocker status is matched case-insensitively and may carry a date or evidence after the word (`Resolved
  2026-10-07 — …`); an `Active (re-checked …)` status is live.
- A project that keeps no `NOTES.md` or `AGENTS.md` loses nothing: absent files are simply not checked.
- An older dkify that does not know the new check kinds refuses a tag that uses them (fails closed).
- A budget counts every line of the file, blank lines included.
- A heading repeats only with the same level and the same exact text: `# Notes` and `## Notes` do not repeat each
  other, `## Patterns` twice does.

## Requirements

### Functional requirements

- **FR-001**: dkify MUST ship a memory-hygiene tag definition with id `MEMHY` that a project adds with one
  command, copying its title, severity, scope, fix and every rule into the project's `.dk/config.toml`. *(US1, US3)*
- **FR-002**: The tag MUST fail a feature `memory/context.md` over its line budget (default 150), and a feature
  `memory/blockers.md` or the project `.dk/memory/lessons.md` over theirs (default 200), naming the file and the
  line count against the budget. *(US1)*
- **FR-003**: The tag MUST fail every entry in a live feature `memory/blockers.md` whose status is Resolved,
  Closed, Fixed, Done or Superseded, in heading-section or one-line-bullet form, naming file and line, and its
  message MUST say the entry moves verbatim to `memory/archive/blockers-resolved.md`. *(US1, US4)*
- **FR-004**: The tag MUST fail a level-1 or level-2 heading line (same level, same exact text) that repeats
  within one in-scope file, naming the repeat's line and the line it repeats. *(US1)*
- **FR-005**: The tag MUST fail a backticked repository path that does not exist and is not git-ignored, in project
  memory other than the history files, in `AGENTS.md` and in `NOTES.md`, naming file, line and path, with the
  exclusions listed under Edge cases. *(US1)*
- **FR-006**: Fenced code is not read for headings or paths, and `dk:allow <ID> <reason>` exempts a line for that
  tag. *(US1)*
- **FR-007**: The rules MUST run at edit time on the edited in-scope files through the existing tag gate, in the
  dkify process (no child process for a clean file; one `git check-ignore` only when a named path is missing), and
  over the whole tree in `dkify tag check` and `dkify check`. *(US1)*
- **FR-008**: `dkify tag check` MUST be able to run the project's tags over another directory, with scope paths
  relative to it and the usual exit codes (1 with each violation named, 0 clean, 3 nothing checked). *(US2)*
- **FR-009**: A rule of the new kinds that finds no in-scope file MUST report SKIP, never PASS. *(US2)*
- **FR-010**: A line budget MUST be a positive whole number; any other value refuses the tag at load, so
  `dkify tag list` exits 1 and `dkify check` fails. *(US3)*
- **FR-011**: The tag system MUST gain, for any tag to use: a per-file line budget, a pattern whose matches must
  not repeat within a file, a pattern whose captured paths must exist, and a per-rule scope that narrows the
  tag's. *(US1, US3)*
- **FR-012**: The add command MUST refuse an id the project already has; for a shipped id without a check flag
  it copies the definition, with any explicitly given title, severity, fix or scope replacing those fields; with
  a check flag it builds a hand-described tag exactly as today. *(US3)*
- **FR-013**: Shipped agent guidance MUST say that a resolved blocker's entry moves verbatim to the feature's
  `memory/archive/blockers-resolved.md` with one pointer line left, and MUST NOT tell agents to keep resolved
  entries in the live file. *(US4)*
- **FR-014**: dkify's own tracked tree MUST pass the shipped tag, and its tests MUST hold, per rule, a planted
  violation that fails and a control that passes, through the command line. *(US2, US5)*
- **FR-015**: The capability ledger row `memory-hygiene` MUST be green and list the tests that prove it. *(US5)*
- **FR-016**: `dkify tag list` MUST name each shipped tag the project has not added, with the command that adds
  it. *(US6)*
- **FR-017**: `dkify config explain tags` and the constitution guidance MUST describe the new check kinds and the
  per-rule scope. *(US1, US3)*
- **FR-018**: The change MUST fit dkify's core line budget as it stands (`CORE_LINES = 13500`), without a raise.
  *(all)*

### Key entities

- **Shipped tag definition** (the plan and contracts call the file of them the catalog): a tag dkify ships ready to add — id, title, severity, scope, fix and rules; read
  from the packaged copy only; copied into, then owned by, the project's config.
- **Check kinds**: line budget (per file), no-repeat pattern, must-exist path pattern; each with an optional
  per-rule scope and message, reported as PASS, FAIL or SKIP with file and line.
- **Live blockers file / archive**: a feature's `memory/blockers.md` holds only live entries; resolved entries
  live verbatim in `memory/archive/blockers-resolved.md`, reached by one pointer line.
- **Fixture tree**: a directory laid out like a project (planted violation or compliant control) over which a
  project's tags run.

## Success criteria

- **SC-001**: Over the shipped violation fixtures, each of the five `MEMHY` rules fails and names every planted
  defect's file and line (0 missed); over the control fixtures the tag exits 0 — both through the command line.
- **SC-002**: dkify's own tracked tree passes the shipped tag with 0 violations; the archived blocker lines and the
  pruned blockers file together hold every line of the original (line-multiset equal, pointer line aside).
- **SC-003**: With `MEMHY` active, the tag gate on an edit to a memory file answers within the hooks' p95 budget
  (80 ms × the suite's slack, the same bar `test_plan_gate_p95_latency` holds the plan gate to), measured by a new
  timing test.
- **SC-004**: The core line budget test passes with `CORE_LINES` unchanged at 13,500; the feature's core delta is
  recorded in the PR and is at most +95 (the plan's ceiling, inside the 101 lines free at `f6212585`).
- **SC-005**: Run read-only over dk-os `main` @ `cfbc988c`, the shipped tag reports that tree's real defects — six
  feature context files and two other files over budget, 145 resolved-blocker lines in seven features, one
  repeated heading (`stack.md` `## Patterns`) and 25 dangling paths (counts measured in planning, ±5 % for the
  final heuristics) — recorded as the baseline dk-os's T037 starts from.
- **SC-006**: The whole suite passes on two workers, including the ledger tests and skill lint.

## Assumptions

- **A-1 (placement, core budget)**: the rule lives in the tags system — three general check kinds and a per-rule
  scope in core, the `MEMHY` definition as packaged data — not as a dedicated `dkify memory check` command. A
  compact prototype of that command measured 94 core lines (13,494 of 13,500) before its remaining edge cases; the
  tag-system spike measured +61 (13,460). The budget is not raised; if Philipp prefers the dedicated command, it
  needs a ruling of about +110 lines (recorded in plan.md as the alternative).
- **A-2 (budget keys)**: the "typed budget keys" dk-os asks for are the `max_lines` values in the project's own
  `[tags.MEMHY]` rules, validated at load; there is no separate `[memory]` table. dk-os T035's "64's registered
  key" becomes `[tags.MEMHY]` (its A-1 lets the stage adapt).
- **A-3 (defaults)**: context 150, blockers 200, lessons 200 — dk-os's proposals (its A-3 leaves the defaults to
  DKOSPLAT-64) and the lessons seed's own "under ~200 lines".
- **A-4 (where a resolved blocker goes)**: verbatim to the feature's `memory/archive/blockers-resolved.md`, one
  pointer line left in `blockers.md` — the convention dk-os 010 T030 already used.
- **A-5 (path rule scope)**: project memory except `decisions.md` and `lessons.md`, plus `AGENTS.md` and
  `NOTES.md` — the scope of dk-alchemy's T008 predicate; feature memory is narrative of its time and is held to the
  other rules only.
- **A-6 (stale claims)**: in this feature a stale claim is a resolved entry left in a live file or a path that no
  longer exists. An Active blocker whose affected tasks are all done (cross-file) and git-dated freshness (the 3.x
  baseline's BL-REPO-21 / BL-CI-G-16) are out of scope: the per-file tag kinds cannot see task state, and neither
  is needed by dk-os T035–T038.
- **A-7 (names the entry)**: a violation names the entry by file and the line of its status line or bullet.
- **A-8 (fixtures)**: a fixture tree mirrors a project's layout, so the shipped scope applies to it unchanged; dk-os
  T036's flat fixture paths become mirrored ones (its A-1).
- **A-9 (NOTES.md)**: kept in the shipped scope because dk-os US-15 names it; dk-os `main` no longer tracks one
  (removed in `fb9b46ee`), and an absent file costs nothing.
- **A-10 (versions)**: a project adds `MEMHY` only once every dkify that runs its hooks and CI carries this
  release; an older dkify refuses the tag. Releasing is the owner's step (version bumps only when asked).
- **A-11 (out of scope)**: dk-os T035–T038 themselves (they follow once this merges and a dkify release carries
  it), repairs to any other repository's memory, and Plane or GitHub writes.

## Clarifications

<!-- Filled by /dk-clarify. One `### Session YYYY-MM-DD` block per session:
- Q: <question> → A: <answer> (source: user | assumption) -->

### Session 2026-10-16

- Q: Where does the rule live, given 101 free core lines — a dedicated `dkify memory check` command, general tag
  check kinds plus a shipped `MEMHY` definition, or a dedicated command with a CORE_LINES raise? → A: general tag
  check kinds plus the shipped definition (source: assumption) — measured: the command prototype took 94 of the
  101 lines before its edge cases, the tag-system spike 61; the brief says to plan outside a raise when it does
  not fit, and the tags system is where dkify enforces constraints (edit hook, `dkify check`, annotations, JSON
  come with it). The command-plus-ruling alternative stays recorded in plan.md for Philipp.
- Q: Which files does the dangling-path rule read — project memory and context files only, feature memory too, or
  only `AGENTS.md`? → A: project memory except `decisions.md` and `lessons.md`, plus `AGENTS.md` and `NOTES.md`
  (source: assumption) — the scope of dk-alchemy's proven predicate; on dk-os `main` feature memory adds 52 hits
  that are narrative of their time (`.dk/tags.yaml` "was what 2.0.1 read"), which would make the rule noise.
- Q: Which blocker statuses count as resolved? → A: Resolved, Closed, Fixed, Done and Superseded, matched
  case-insensitively as the first word of a `**Status**:` line or inside a bullet's trailing parenthesis; any
  other status (Active, Active (re-checked …), Pending) is live (source: assumption) — dkify's own nudge rails
  treat the first four as inactive; dk-os's STAGE-B001 shows "Superseded" in use.
- Q: When is a heading "the same" heading? → A: the whole heading line — its level (1 or 2) and its exact text,
  trailing spaces trimmed, case kept — outside fenced code (source: assumption) — the narrowest reading that still
  catches dk-os's repeated `## Patterns`; a title `# Notes` beside a section `## Notes` is not a repeat.
- Q: What does `dkify tag add MEMHY` do with other flags? → A: with no check flag it copies the shipped definition;
  `--title`, `--severity`, `--fix`, `--include` and `--exclude` given explicitly replace those fields of the copy
  (e.g. `--severity warn` to adopt the tag gradually); a check flag (`--grep`, `--command`, `--file-exists`) makes
  it a hand-described tag exactly as today (source: assumption) — keeps today's behaviour intact (FR-012) and
  gives a project a way in without editing TOML.
