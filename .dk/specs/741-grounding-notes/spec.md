# Feature specification: grounding notes, verified facts about the system as it is, trusted only while their sources are unchanged

**Feature**: `741-grounding-notes`   **Branch**: `741-grounding-notes`   **Created**: 2026-10-20
**Input**: data-kinetic/dkify#710, "grounding notes: verified facts about the existing system, cached per area and refreshed only when their sources change". Philipp's chief-of-staff relayed it for planning only (Plane DKOSPLAT-122, 2026-10-20). It is stacked on PR #750 (`678-merged-head-gates`, 07e8476b).

Every spec starts by working out how the system works today, and that cost is paid again on every feature. dkify 3.8.1 has nowhere to keep what a grounding pass learned. Research notes belong to one feature. Decisions and lessons record choices and mistakes, not how things work. Each agent's private memory is invisible to other agents and to people.

Seen in a real repository's feature 004 (the example in #710), on 2026-10-13 and 2026-10-14. The brief ran to 2,080 words and the spec to 8,315, mostly describing current behaviour. Research items R2, R4, R5, R6 and R11 re-learned how the platform behaves:
- what the platform's message-send command does;
- its task tracker has no comment CLI, but a comment RPC works (proven on a scratch card, T004);
- an announce step appends an inspect link to command output;
- a release leaves only a generic event.

The implementation then found that the scheduler's update call merges the delivery settings and keeps the tool allow-list across a payload kind change (T024). All of this is true of the system, not of the feature, and the next feature in that area needs it again.

The issue asks for:
- notes in `.dk/ground/<area>.md`, each fact naming its sources: paths (optionally a symbol) and the commit it was checked at, or, for a fact about an external system, the probe or fixture that proved it;
- mechanical staleness: a fact is stale when `git diff --quiet <commit> HEAD -- <its paths>` fails, or when its fixture changed, and `dkify ground status` lists stale facts;
- `/dk-specify`, `/dk-auto` and `/dk-plan` reading the notes for the areas they touch, trusting only facts that are not stale, re-verifying the stale ones and writing back what they learned with sources; a brief citing the notes instead of restating them;
- the notes being files in the repository, so every agent and person reads the same ones.

Done when:
- a fact whose cited file changed is reported stale and is not presented as true;
- a second feature in the same area starts from the notes, its brief cites them, and the run's grounding cost is measurably lower than the first's (the run log can record the tokens spent before the spec's first write).

Checked on `07e8476b` on 2026-10-20: no command, template or skill body mentions grounding; `.dk/ground/` is not written by anything. The plan gate already lets any path under `.dk/` other than `.dk/specs/` through (`src/dkify/hooks.py:498`). The `feature.new` event carries no agent session id (`src/dkify/features.py:152-153`), so nothing can tie a planning run's transcript to the feature it created.

## User scenarios

### US1 — A fact whose sources changed is never presented as true (P1)

A developer or an agent asks dkify what the notes say about an area. Each fact comes back with its state. A fact whose cited code or fixture has changed since it was checked is shown as stale, with the reason, before its claim. Only fresh facts can be taken as true.

**Why this priority**: this is the issue's first Done-when bullet. A cache that serves stale facts as true is worse than no cache, because it misleads with authority.

**Independent test**: in a temporary repository, write a note with one fact citing a file at the current commit. `dkify ground status` reports it fresh and exits 0. Change the file and commit. `dkify ground status` reports it stale, naming the file and the commit, prints `STALE` before the claim, and exits 1.

**Acceptance scenarios**:

1. **Given** a fact citing `src/a.py` at commit C, **When** `src/a.py` is unchanged at HEAD and in the working tree, **Then** `dkify ground status` reports the fact `fresh` and exits 0.
2. **Given** the same fact, **When** `src/a.py` changed in a later commit, **Then** the fact is `stale` with the reason `src/a.py changed since C`, the human line starts with `STALE` before the claim, the JSON result carries `"state": "stale"` and the reason, and the exit is 1.
3. **Given** a fact citing a path, **When** that path was deleted or moved, **Then** the fact is `stale` with the reason `<path> is gone at HEAD`.
4. **Given** a fact citing a path, **When** that path, or a file under a cited directory, has an uncommitted change or is a new untracked file, **Then** the fact is `stale` with the reason `<path> has uncommitted changes`.
5. **Given** a fact citing a directory, **When** any file under it changed since the commit, **Then** the fact is `stale`.
6. **Given** a fact about an external system whose proof is a fixture file in the repository, **When** the fixture changed since its commit, **Then** the fact is `stale`; **When** it did not, **Then** the fact is `fresh`.
7. **Given** a fact with no source line, a malformed source line, a cited path that did not exist at the cited commit, or an id used twice in one area, **When** `dkify ground status` runs, **Then** the fact is reported `unsourced` or `invalid` with the reason, is never `fresh`, and the exit is 1.

### US2 — Planning starts from the notes and leaves them better (P1)

An agent running `/dk-specify`, `/dk-plan` or `/dk-auto` reads the notes for the areas the feature touches before it reads code. It takes fresh facts as known. It re-checks a stale fact it relies on, corrects it, and cites the commit it read the sources at. What it learns about how the system works today goes back into the notes, with sources, in the same commit as the planning docs. A brief written for `/dk-auto` cites facts by `<area>/<id>` instead of restating how the system works.

**Why this priority**: notes nobody reads or writes are dead weight. This story is how the cost of grounding stops being paid twice.

**Independent test**: read the three command bodies and the brief template. Each names the read (`dkify --json ground status`), the trust rule (fresh only), the re-verify-and-write-back rule with sources, `dkify ground pin`, and the commit of `.dk/ground/` with the planning docs. A lint holds this.

**Acceptance scenarios**:

1. **Given** notes for an area a feature touches, **When** `/dk-specify` runs, **Then** its body has it read `dkify --json ground status` for that area before writing `spec.md`, take only `fresh` facts as true, and cite them as `<area>/<id>` instead of restating them.
2. **Given** a stale or unknown fact the spec or plan relies on, **When** `/dk-specify` or `/dk-plan` runs, **Then** its body has it re-read the fact's sources, correct the fact, cite the commit it read at, and run `dkify ground pin`.
3. **Given** a planning run that learned how something works today, **When** it finishes, **Then** the facts are in `.dk/ground/<area>.md` with their sources, and `/dk-auto` commits `.dk/ground/` with the planning docs.
4. **Given** a brief written from the intent template, **When** its author fills in "Current state", **Then** the template asks for facts already in the notes to be cited as `<area>/<id>`, and `/dk-auto` reads them through `dkify --json ground status` instead of re-deriving them.

### US3 — Notes stay checkable after a squash merge (P2)

A feature writes facts on its branch, citing commits on that branch, and the branch is squash-merged. On the default branch, and in a fresh clone that never had the branch's commits, those facts are still checked against their sources rather than becoming unknown.

**Why this priority**: dkify's own repository merges pull requests as squash commits, so every commit a feature branch made is gone from the default branch after the merge. The example repository in #710 used a merge commit for its sibling pull request, but allows squash merges too. Without this, nearly every fact written during planning becomes unknown the day its feature merges. The cache would empty itself.

**Independent test**: on a feature branch, add a fixture file and a fact whose proof cites it at the branch commit. Run `dkify ground pin`, squash-merge the branch, delete it, and clone the default branch fresh. `dkify ground status` reports the pinned fact `fresh`; an unpinned twin is `unknown`. Change the fixture and commit: the pinned fact is `stale`.

**Acceptance scenarios**:

1. **Given** a fact whose cited commit exists in the clone, **When** `dkify ground pin` runs, **Then** each of its source lines gains `(digest <12 hex>)`, a digest of the cited paths' content at that commit, and nothing else in the file changes.
2. **Given** a pinned fact whose cited commit is not in the clone, **When** the cited paths' content at HEAD matches the digest, **Then** the fact is `fresh`; **When** it does not, **Then** `stale` with the reason `changed since its digest <digest>`.
3. **Given** an unpinned fact whose cited commit is not in the clone, **When** `dkify ground status` runs, **Then** the fact is `unknown` with the reason `commit <C> is not in this clone`, and is not trusted.
4. **Given** a source line that is already pinned, or one whose commit is missing or whose path is not at the commit, **When** `dkify ground pin` runs, **Then** that line is left as it is: pinning never changes a commit, a claim or a digest, and never makes a stale fact fresh.

### US4 — The grounding cost of a planning run is recorded and comparable (P2)

A person wants to know whether the notes save work. Each planning run that creates a feature records which agent session it ran in. A measurement then counts the tokens that session spent from the prompt that started the run to the first write of the feature's `spec.md`, and records it in the run log. Two runs in the same area can be compared.

**Why this priority**: it is the issue's second Done-when bullet, and the only evidence that the feature pays for itself. It needs a live agent run to prove, so it comes after the mechanism.

**Independent test**: from a recorded, structure-only transcript fixture and an `events.jsonl` holding the `feature.new` event with its session id, the measurement records one `ground.usage` line with the tokens of the window, hand-computed. Separately, three live planning runs in one area (`/dk-specify`, and `/dk-plan` for the first), the third citing the first's notes, compare their recorded costs.

**Acceptance scenarios**:

1. **Given** `dkify feature new` run inside a Claude Code session, **When** it records `feature.new`, **Then** the event carries `agent_session_id`.
2. **Given** that event and the session's transcript, **When** the grounding cost is measured for the feature, **Then** one `ground.usage` record is appended to the run log with the tokens of the session's API messages, including subagents, from the last prompt at or before `feature.new` to the first write of `.dk/specs/<feature>/spec.md`.
3. **Given** no session id on the event, no transcript, or no write of `spec.md`, **When** the cost is measured, **Then** the record says it is unmeasured and why, from a closed list, and never records 0 for an unknown count.
4. **Given** a first planning run in an area that wrote notes, and a second run in the same area whose brief cites them, **When** both are measured, **Then** the second run's grounding cost is lower than the first's, and lower than a control run of the second brief with no notes.

### Edge cases

- **No notes at all**: `dkify ground status` says there are none and exits 3, "nothing to check".
- **An area named that has no note file**: exit 2, naming the areas that exist.
- **A file in `.dk/ground/` whose name is not a valid area name** (for example `README.md`): ignored, with a warning naming it.
- **A cited commit given as an abbreviation that is ambiguous in this clone**: treated as missing, so `unknown` unless the line is pinned.
- **Not a git repository, or git missing**: every fact is `unknown` ("no git"), and the exit is 1.
- **A symbol after a path** (`src/a.py#update`): shown, but staleness is judged on the whole file. A change elsewhere in the file makes the fact stale too. That is deliberate: it can only cause a needless re-check, never a stale fact taken as true.
- **An external fact whose only proof is a command or a URL, with no file in the repository**: it cannot be checked, so it is `unsourced` until its probe output is saved as a file and cited.
- **A fresh external fact**: fresh means its evidence has not changed in the repository, not that the external system has not changed. The note says so in the template.
- **A planning run in Codex or OMP**: the grounding cost is unmeasured (`no-session-id`); only Claude Code transcripts are read, as for 004's usage capture.

## Requirements

### Functional requirements

- **FR-001**: Grounding notes MUST be files `.dk/ground/<area>.md`, one per area, committed with the repository. An area name is lowercase letters, digits and hyphens. A fact is a level-2 heading `## <id>: <claim>`, followed by optional prose and one or more source lines. The fact id is unique within its area and is cited as `<area>/<id>`. *(US1, US2)*
- **FR-002**: A source line MUST be `Sources: ` or `Proof: `, then one or more backtick-quoted paths separated by `, `, then ` @ <commit>` (7 to 40 hex), then optionally ` (digest <12 hex>)` and optionally ` — <note>`. A path is a file or a directory (trailing `/`), optionally followed by `#<symbol>`. `Sources` cites the system's own files; `Proof` cites the fixture, captured probe output or evidence file that proved a fact about an external system. dkify MUST ship a template for a note file. *(US1, US3)*
- **FR-003**: A fact MUST be `fresh` only when every one of its source lines is fresh. A source line is:
  - `fresh` when each cited path has the same content at HEAD as at the cited commit and no uncommitted or untracked change under it;
  - `stale` when a cited path changed since the commit, is gone at HEAD, or has an uncommitted or untracked change;
  - `invalid` when a cited path did not exist at the cited commit;
  - `unknown` when the cited commit is not in the clone and the line has no digest; with a digest, it is `fresh` or `stale` by comparing the digest with the content at HEAD.

  A fact with no source line is `unsourced`; a malformed source line or a duplicate id makes the fact `invalid`. *(US1, US3)*
- **FR-004**: `dkify ground status [<area> …]` MUST report every fact of the named areas, or of all areas, with its state and reasons, in human form and as JSON (`--json`). It exits 0 when every fact is fresh, 1 when any is not, 2 for an unknown area, and 3 when there are no notes. *(US1)*
- **FR-005**: A fact that is not fresh MUST never be shown without its state: the human line starts with the state in capitals before the claim, and the JSON fact carries `state` and `reasons`. *(US1)*
- **FR-006**: `dkify ground pin [<area> …]` MUST add a digest to every source line whose commit is in the clone and whose cited paths all exist at that commit, and that has no digest yet. The digest is computed from the cited paths' content at the cited commit. It MUST change nothing else, write each file atomically, be idempotent, and report how many lines it pinned. *(US3)*
- **FR-007**: `dkify ground status` and `dkify ground pin` MUST cost at most two git calls whatever the number of facts, and none when there are none. No hook path reads the notes. *(US1)*
- **FR-008**: The `/dk-specify` and `/dk-plan` guidance MUST have the agent:
  - read `dkify --json ground status` for the areas the feature touches before writing the spec or reading code;
  - take only `fresh` facts as true and cite them as `<area>/<id>`;
  - re-read the sources of a stale, unknown or invalid fact it relies on, correct it, cite the commit it read at, and run `dkify ground pin`;
  - write what it learned about how the system works today into `.dk/ground/<area>.md`, with sources, from the template.

  *(US2)*
- **FR-009**: `/dk-auto` MUST commit `.dk/ground/` with the feature's planning docs, and MUST read the facts a brief cites through `dkify --json ground status` rather than re-deriving them. The intent template's "Current state" MUST ask for facts already in the notes to be cited as `<area>/<id>`. *(US2)*
- **FR-010**: `dkify feature new` MUST record the agent session id in its `feature.new` event when it runs inside a Claude Code session. *(US4)*
- **FR-011**: A measurement MUST record, for a named feature, one `ground.usage` line in the run log: the tokens the feature's session spent on API messages, subagents included, from the last user prompt at or before `feature.new` to the first write of `.dk/specs/<feature>/spec.md`. When it cannot, it MUST record why, from a closed list, never a 0 for an unknown count. *(US4)*
- **FR-012**: `dkify ground status` MUST run in Codex without a prompt, like dkify's other read-only reports. *(US1, US2)*

### Key entities

- **Area note**: one file `.dk/ground/<area>.md`; a title, then facts.
- **Fact**: an id unique in its area, a one-line claim, optional prose, one or more source lines. Its state is the worst of its source lines' states.
- **Source line**: a label (`Sources` or `Proof`), cited paths (each optionally with a symbol), the commit they were checked at, an optional digest, an optional note.
- **Digest**: 12 hex characters derived from the cited paths' content at the cited commit. It lets a fact be checked when the commit is gone.
- **Fact state**: `fresh`, `stale`, `unknown`, `invalid` or `unsourced`. Only `fresh` is trusted.
- **Grounding cost record** (`ground.usage`): the feature, the agent session, the window, the message count and the token buckets, or the reason it is unmeasured.

## Success criteria

- **SC-001**: In a reproduction of the first Done-when bullet, a fact whose cited file changed in a commit is reported `stale` by `dkify ground status`, with `STALE` before its claim, the file and the commit named, and exit 1. A planted change turns a fresh fact stale; an unrelated change leaves it fresh.
- **SC-002**: Every state in FR-003 is reached by a scenario and reported with its reason: changed, deleted, moved, uncommitted, untracked under a cited directory, path not at the commit, commit missing without a digest, commit missing with a matching and with a non-matching digest, malformed line, no source line, duplicate id.
- **SC-003**: A fact pinned on a feature branch and squash-merged is `fresh` in a fresh clone of the default branch, and `stale` once its cited file changes there.
- **SC-004**: `dkify ground status` makes at most two git calls for any number of facts, and none with no notes. 200 facts of five paths each take under 0.5 s on dkify's own repository.
- **SC-005**: For two planning runs in one area, the second citing the first's notes, the recorded grounding cost of the second is lower than the first's and lower than a control run of the second brief without notes. The numbers are recorded in the run log and in the feature's evidence.
- **SC-006**: Whatever this feature adds to `src/dkify` is counted and stated. It fails `test_core_line_budget` until the budget is raised (Philipp accepted that for this stack until #743 lands), and `CORE_LINES` is never edited here.

## Assumptions

- **The notes are ordinary committed files, not dkify pipeline files.** A task that writes a note commits it with the task. A planning run commits it with the planning docs.
- **Staleness is judged per path, never per symbol.** A symbol tells the person re-checking where to look.
- **A fact about an external system is only as checkable as its evidence in the repository.** A fact with no file behind it is `unsourced`. A fresh external fact means its evidence has not changed, not that the external system has not.
- **`dkify check` gets no grounding leg.** A stale fact is a cache miss to re-verify on use, not a defect for CI to fail. Product-model nodes, which must be current, get their own check in feature 742 (#711), built on the same staleness rule.
- **The grounding cost is measured from Claude Code transcripts by repository-only tooling**, beside 004's usage capture (D008), because the transcript reader does not fit in core. Codex and OMP runs are unmeasured.
- **The comparison of two live planning runs needs a person to start them**, because each is a live agent session that spends real tokens. It is planned as a held row with its evidence file.
- **The core line budget is 13,500 with 13,489 used at 07e8476b.** This feature adds about 100 lines. Philipp accepted on 2026-10-20 that the stacked PRs fail the budget test until Nick's #743 raises it to 15,000.

## Clarifications

### Session 2026-10-20

- Q: Which commit does a fact cite, and what happens to it when the branch is squash-merged? → A: The commit the writer read the sources at. `dkify ground pin` then adds a content digest, so the fact stays checkable when that commit is gone: after a squash merge or a rebase, or in a clone that never fetched it. An unpinned fact whose commit is gone is `unknown`. (source: assumption) — dkify's own `main` is squash-merged (single-parent PR commits), so a branch commit never reaches the default branch, and the example repository in #710 allows squash merges too; asking writers to cite only default-branch commits fails for a fixture the branch adds. The issue's `git diff --quiet <commit> HEAD` rule still decides whenever the commit is present.
- Q: Does an uncommitted change to a cited path make the fact stale? → A: Yes, and so does a new untracked file under a cited directory. (source: assumption) — An agent reading notes on its own feature branch may have changed that code itself; trusting the fact then would be the failure the issue names. The cost is a needless re-check while the tree is dirty.
- Q: Is staleness judged per symbol when a source names one (`path#symbol`)? → A: No, per path; the symbol is a pointer for the person re-checking. (source: assumption) — Mapping a diff to a symbol is language-specific and would need a parser per language. Per-path judgement can only over-report staleness, never under-report it.
- Q: Should `dkify check` fail, or warn, when facts are stale? → A: Neither: `dkify check` gets no grounding leg. `dkify ground status` reports, and the planning commands re-verify on use. (source: assumption) — A stale fact is a cache miss, not a defect. Failing CI would make every change to cited code also a notes change, a tax the issue does not ask for. Feature 742 (#711) adds a check for product-model nodes, which must be current, on the same staleness function.
- Q: How is "the tokens spent before the spec's first write" measured, and where does that code live? → A: `dkify feature new` records the Claude Code session id on its `feature.new` event (core, two lines). A repository-only measurement beside 004's usage capture reads that session's transcript and records a `ground.usage` line: the tokens from the last user prompt at or before `feature.new` to the first write of `spec.md`. Codex and OMP runs are unmeasured. (source: assumption) — The transcript reader is about 1,700 lines of repository-only tooling under D008; moving it into core is dkify#615's job. The session id is the one fact only `feature new` can record.
