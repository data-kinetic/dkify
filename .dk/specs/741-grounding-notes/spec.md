# Feature specification: grounding notes, verified facts about the system as it is, trusted only while their sources are unchanged

**Feature**: `741-grounding-notes`   **Branch**: `741-grounding-notes`   **Created**: 2026-10-20   **Re-scoped**: 2026-10-20, against dkify 3.9.0 (`origin/main` 36690320)
**Input**: data-kinetic/dkify#710, "grounding notes: verified facts about the existing system, cached per area and refreshed only when their sources change". Philipp's chief-of-staff relayed it for planning (Plane DKOSPLAT-122, 2026-10-20). The feature was first planned on PR #750's head (07e8476b). I then chose to finish it on top of v3.9, so this branch merges `origin/main` (f38b5d62), and this spec keeps only what v3.9 does not already do.

Every spec starts by working out how the system works today, and that cost is paid again on every feature. Research notes belong to one feature. Decisions and lessons record choices and mistakes, not how things work. Each agent's private memory is invisible to other agents and to people.

Seen in a real repository's feature 004 (the example in #710), on 2026-10-13 and 2026-10-14. The brief ran to 2,080 words and the spec to 8,315, mostly describing current behaviour. Research items R2, R4, R5, R6 and R11 re-learned how the platform behaves:
- what the platform's message-send command does;
- its task tracker has no comment CLI, but a comment RPC works (proven on a scratch card, T004);
- an announce step appends an inspect link to command output;
- a release leaves only a generic event.

The implementation then found that the scheduler's update call merges the delivery settings and keeps the tool allow-list across a payload kind change (T024). All of this is true of the system, not of the feature, and the next feature in that area needs it again.

The issue asks for:
- notes in `.dk/ground/<area>.md`, each fact naming its sources (paths, or the probe or fixture that proved an external fact) and the commit it was checked at;
- mechanical staleness: a fact is stale when `git diff --quiet <commit> HEAD -- <its paths>` fails, and `dkify ground status` lists stale facts;
- `/dk-specify`, `/dk-auto` and `/dk-plan` reading the notes for the areas they touch, trusting only facts that are not stale, re-verifying the stale ones and writing back what they learned with sources; a brief citing the notes instead of restating them;
- the notes being files in the repository, so every agent and person reads the same ones.

Done when:
- a fact whose cited file changed is reported stale and is not presented as true;
- a second feature in the same area starts from the notes, its brief cites them, and the run's grounding cost is measurably lower than the first's (the run log can record the tokens spent before the spec's first write).

## What v3.9 already does

Checked on `origin/main` 36690320 (dkify 3.9.0) on 2026-10-20:
- **Notes, staleness and the report exist.** 005's T015 (4d7415b4, merged in #746, c9ff7d3d) added `src/dkify/ground.py` and `dkify ground status [<area>]` (`ground.py:33-65`, registered at `ground.py:148-153` and `cli.py:180`).
  - A fact is a bullet ending in its sources: `- <fact> [src: path, dir/ @ <sha>]`, or `[probe: <fixture> @ <sha>]` for an external fact (`ground.py:3-5`, `:24`). A `::symbol` suffix is ignored (`:40`).
  - A fact is stale when `git diff --name-only <sha> HEAD -- <paths>` names a file, and unverifiable when the sha is missing or unknown (`ground.py:6`, `:42-46`): #710's own rule.
  - The human report starts each line with `STALE` or `UNVERIFIABLE` before the fact; `--json` lists both per area. The exit is 0, or 1 when any fact is stale, 2 for an unknown area and 3 with no `.dk/ground/` (`ground.py:51-65`).
  - `tests/unit/test_ground_model.py::test_ground_status_fresh_stale_unverifiable_and_probe` (`:62-77`) plants a change to one cited file and keeps another fact fresh as the control.
- **`dkify check` has no grounding leg.** Its only leg in this area is the product model's (`check.py:11`, `:147-151`).
- **Not done.** Nothing reads or writes the notes in planning:
  - no command body or template mentions `.dk/ground/` or `dkify ground` (`grep` of `src/dkify/share/` on 36690320);
  - Codex has no allow rule for `dkify ground status` (`share/hooks/codex-dkify.rules:6-29`);
  - `dkify usage` measures task attempts only (`usage.py:28-29`, `:592-605`), so nothing measures a planning run's grounding cost.
- **The commit step loses planning memory.** `/dk-auto`'s commit step stages only `.dk/specs/<feature>/` (`dk-auto.md:47`), while `/dk-plan` appends decisions to `.dk/memory/decisions.md` (`dk-plan.md:30`). A planning run's decisions are left uncommitted. #749 fixed this for the decision-file layout (aafc3d25). v3.9 kept one `decisions.md` (005 T019, da1cacec), so #749 is superseded and the fix belongs here.

So this feature is now the planning half of #710: the guidance, the brief template, the commit step, the Codex rule, and the measurement and live proof of Done-when 2.

## User scenarios

### US1 — A fact whose sources changed is never presented as true (P1) — met by v3.9

Met by v3.9: `dkify ground status` (`ground.py:51-65`, 4d7415b4), proven by `test_ground_status_fresh_stale_unverifiable_and_probe` (`tests/unit/test_ground_model.py:62-77`). This feature adds nothing to the command. US2 makes the planning commands use it.

### US2 — Planning starts from the notes and leaves them better (P1)

An agent running `/dk-specify`, `/dk-plan` or `/dk-auto` reads the notes for the areas the feature touches before it reads code.
- It takes fresh facts as known: the ones `dkify ground status` lists neither as stale nor as unverifiable.
- It re-checks a stale or unverifiable fact it relies on, corrects it, and cites the commit it read the sources at.
- What it learns about how the system works today goes back into the notes, in v3.9's format, with sources. It is committed with the planning docs, and so are the decisions `/dk-plan` appended.
- A brief written for `/dk-auto` cites the area notes instead of restating how the system works.

**Why this priority**: notes nobody reads or writes are dead weight. This story is how the cost of grounding stops being paid twice.

**Independent test**: a lint reads the three command bodies, the brief template and the note template, and checks that each names:
- the read (`dkify --json ground status`);
- the trust rule (only facts listed neither stale nor unverifiable);
- the re-verify-and-write-back rule with sources;
- the citing rule;
- the commit of `.dk/ground/` and `.dk/memory/decisions.md` with the planning docs.

A planted body without the read, and a commit step without `decisions.md`, are each named by the lint.

**Acceptance scenarios**:

1. **Given** notes for an area a feature touches, **When** `/dk-specify` runs, **Then** its body has it:
   - run `dkify --json ground status` before writing `spec.md` (exit 3 means no notes yet, and the area's note starts in this run);
   - take only facts that are listed neither stale nor unverifiable as true;
   - cite them by area note instead of restating them.
2. **Given** a stale or unverifiable fact the spec or plan relies on, **When** `/dk-specify` or `/dk-plan` runs, **Then** its body has it re-read the fact's sources, correct the fact, and cite the commit it read at.
3. **Given** a planning run that learned how something works today, **When** it writes the fact, **Then** the body tells it to:
   - write the fact as `- <fact> [src: … @ <sha>]` or `[probe: … @ <sha>]` from `dkify path templates/ground.md`;
   - cite the merge-base with the default branch when the cited paths are unchanged on the feature branch, and HEAD otherwise.
4. **Given** a `/dk-auto` run, **When** it commits the plan, **Then** its commit step stages:
   - `.dk/specs/<feature>/`;
   - `.dk/memory/decisions.md`;
   - `.dk/ground/` when the run wrote notes (git refuses a path that matches nothing).
5. **Given** a brief written from the intent template, **When** its author fills in "Current state", **Then** the template asks for facts already in `.dk/ground/` to be cited by area. `/dk-auto` reads them through `dkify --json ground status` instead of re-deriving them.
6. **Given** a Codex session, **When** a planning body runs `dkify ground status` or `dkify --json ground status`, **Then** it runs without a prompt, like dkify's other read-only reports. No `dkify model` command is allowed, because `init` and `render` write.

### US3 — Notes stay checkable after a squash merge (P2) — dropped; the citing rule in US2-3 replaces it

The first plan added `dkify ground pin`, a content digest per source line, because dkify's `main` was squash-merged and every branch commit a fact cited vanished on merge. v3.9 has no pin. dkify's `main` now merges pull requests with merge commits (36690320, 09f164d6, 4dcb53bc, 2bdb2e45 and c9ff7d3d each have two parents), so branch commits stay reachable there. A fact about existing code is true at the merge-base whenever its paths are unchanged on the branch, and the merge-base survives any merge. US2-3's citing rule therefore keeps a planning run's facts checkable at no core cost. A probe fixture added on a squash-merged branch still turns unverifiable after the merge; the next run that relies on it re-checks it, as for any unverifiable fact.

### US4 — The grounding cost of a planning run is recorded and comparable (P2)

A person wants to know whether the notes save work. A measurement takes a planning run's agent session. It counts the tokens that session spent from the prompt that started the run to the first write of the feature's `spec.md`, and records the count in the measured project's run log. Two runs in the same area can then be compared.

**Why this priority**: it is the issue's second Done-when bullet, and the only evidence that the feature pays for itself. It needs live agent runs to prove, so it comes after the guidance.

**Independent test**: the measurement takes a recorded, structure-only transcript fixture, the session id and the feature name. It records one `ground.usage` line whose tokens match a hand-computed count. Separately, three live planning runs in one area compare their recorded costs:
- the first run goes through `/dk-specify` and `/dk-plan`;
- the third run cites the first run's notes.

**Acceptance scenarios**:

1. **Given** a session id and the session's transcript, **When** the grounding cost is measured for a feature, **Then** one `ground.usage` record is appended to the project's run log. It holds the tokens of the session's API messages, subagents included, from the session's first prompt to the first write of `.dk/specs/<feature>/spec.md`.
2. **Given** no transcript, no prompt, no write of `spec.md`, or no message in the window, **When** the cost is measured, **Then** the record says it is unmeasured and why, from a closed list. It never records 0 for an unknown count.
3. **Given** a first planning run in an area that wrote notes, and a second run in the same area whose brief cites them, **When** both are measured, **Then** the second run's grounding cost is lower than the first's, and lower than a control run of the second brief with no notes.

### Edge cases

- **No notes at all**: `dkify ground status` exits 3 (v3.9). The planning bodies treat that as "start the area's note in this run", not as a failure.
- **A planning run that wrote no notes**: `/dk-auto`'s commit step leaves `.dk/ground/` out, because `git add` refuses a path that matches nothing.
- **An uncommitted change to a cited file**: v3.9 compares the cited commit with HEAD, as #710's rule says, so a working-tree edit does not make a fact stale. Planning bodies read the notes before they change code, so this cannot mislead them. See Clarifications.
- **A symbol after a path** (`src/a.py::update`): ignored by v3.9 (`ground.py:40`). Staleness is per file, which can only cause a needless re-check.
- **An external fact with no file in the repository**: the format has no way to cite it. The template says to save the probe's output as a fixture and cite it with `probe:`.
- **A fresh external fact**: fresh means its evidence has not changed in the repository, not that the external system has not changed. The template says so.
- **A planning run in Codex or OMP**: the measurement reads Claude Code transcripts only, so those runs are unmeasured (`transcript-missing`).

## Requirements

### Functional requirements

- **FR-001**: Grounding notes MUST be files `.dk/ground/<area>.md`, one per area, committed with the repository. *(US1, US2)* — **Met by v3.9**: `ground.py:3-5`, `:35` (4d7415b4). v3.9's bullet format replaces the `## <id>: <claim>` headings planned first. Facts have no ids, and are cited by area note.
- **FR-002**: A fact MUST name its sources: the system's paths (`src:`) or the fixture that proved an external fact (`probe:`), and the commit it was checked at. *(US1, US2)* — **Met by v3.9** for the grammar: `ground.py:3-5`, `:24`, `:40`. **Kept**: dkify ships a template for a note file, `share/templates/ground.md`, in v3.9's grammar (T008).
- **FR-003**: A fact MUST be stale when a cited path changed between its commit and HEAD, and MUST never be fresh when its commit cannot be read. *(US1)* — **Met by v3.9**: `ground.py:6`, `:42-46`; `tests/unit/test_ground_model.py:62-77`. The extra states planned first are dropped (see Clarifications and `plan.md`, Dropped against v3.9):
  - uncommitted and untracked changes;
  - `invalid`;
  - `unsourced`;
  - the digest.
- **FR-004**: `dkify ground status [<area>]` MUST report the stale and unverifiable facts, in human form and as JSON. It exits 0 when none is stale, 1 when any is, 2 for an unknown area and 3 when there are no notes. *(US1)* — **Met by v3.9**: `ground.py:51-65`, `:148-153`; `cli.py:180`.
- **FR-005**: A fact that is not fresh MUST never be shown without its state. *(US1)* — **Met by v3.9**: the human line starts with `STALE` or `UNVERIFIABLE` before the fact (`ground.py:60`); the JSON lists `stale` and `unverifiable` per area (`ground.py:36`).
- **FR-006**: *(dropped)* `dkify ground pin`. It is not in v3.9 and not in #710's ask, and dkify's `main` now merges with merge commits. The citing rule in FR-008 keeps planning facts checkable after any merge. *(US3)*
- **FR-007**: *(dropped)* At most two git calls per report. It is not in #710. v3.9 runs one `git diff` per fact (`ground.py:42`), and 200 facts took 1.2 s end to end, including `uv run` start-up, on 2026-10-20.
- **FR-008**: The `/dk-specify` and `/dk-plan` guidance MUST have the agent do four things. *(US2)*
  - **Read**: run `dkify --json ground status` before writing the spec or reading code, and read the note files of the areas the feature touches.
  - **Trust**: take only facts listed neither stale nor unverifiable as true, and cite them by area note.
  - **Re-verify**: re-read the sources of a stale or unverifiable fact it relies on, correct the fact, and cite the commit it read at.
  - **Write back**: put what it learned about how the system works today into `.dk/ground/<area>.md` in the template's format. Cite the merge-base with the default branch when the cited paths are unchanged on the branch, and HEAD otherwise.
- **FR-009**: `/dk-auto` MUST read the facts a brief cites through `dkify --json ground status` rather than re-deriving them. Its commit step MUST stage `.dk/specs/<feature>/`, `.dk/memory/decisions.md`, and `.dk/ground/` when the run wrote notes. The intent template's "Current state" MUST ask for facts already in `.dk/ground/` to be cited by area. *(US2)*
- **FR-010**: *(dropped)* `feature.new` recording the agent session id. The measured runs are the headless sessions the live proof starts, and `claude -p --output-format json` prints their session id, so core needs no change.
- **FR-011**: A measurement MUST record, for a named feature and agent session, one `ground.usage` line in the measured project's run log: the tokens the session spent on API messages, subagents included, from its first prompt to the first write of `.dk/specs/<feature>/spec.md`. When it cannot, it MUST record why, from a closed list, never a 0 for an unknown count. It reads transcripts through core `dkify.usage` and adds no line to `src/dkify`. *(US4)*
- **FR-012**: `dkify ground status` MUST run in Codex without a prompt, like dkify's other read-only reports. *(US2)*

### Key entities

- **Area note** (v3.9): one file `.dk/ground/<area>.md`. Bullets ending in `[src: … @ <sha>]` or `[probe: … @ <sha>]` are facts; other lines are prose.
- **Fact state** (v3.9): `stale` and `unverifiable` are listed; every other fact is fresh. Only fresh facts are trusted.
- **Grounding cost record** (`ground.usage`): the feature, the agent session, the window, the message count and the token buckets, or the reason it is unmeasured.

## Success criteria

- **SC-001**: A fact whose cited file changed in a commit is reported `STALE` before its claim, with exit 1. A planted change turns a fresh fact stale; an unrelated change leaves it fresh. — **Met by v3.9**: `tests/unit/test_ground_model.py:62-77`.
- **SC-002**: *(re-scoped)* The planning guidance is held by a lint. Each of `/dk-specify` and `/dk-plan` names the read, the trust rule, the re-verify-and-write-back rule and the citing rule. `/dk-auto`'s commit step names `.dk/memory/decisions.md` and `.dk/ground/`. A planted body missing the read, and a commit step missing `decisions.md`, are each caught.
- **SC-003**: *(re-scoped)* A fact written by the guidance cites a commit that survives a squash merge whenever its paths are unchanged on the branch (the merge-base). The lint checks that the bodies and the template state this rule.
- **SC-004**: *(dropped with FR-007)*.
- **SC-005**: For two planning runs in one area, the second citing the first's notes, the recorded grounding cost of the second is lower than the first's, and lower than a control run of the second brief without notes. The numbers are recorded in the run log and in the feature's evidence.
- **SC-006**: This feature adds 0 lines to `src/dkify`: `test_core_line_budget` counts the same before and after it (15,075 of 15,100 on 36690320). `CORE_LINES` is never edited here.

## Assumptions

- **The notes are ordinary committed files, not dkify pipeline files.** The plan gate lets `.dk/ground/` through (`hooks.py:498`). A planning run commits notes with the planning docs.
- **v3.9's format and staleness rule stand.** This feature does not change `ground.py`. Changing the format would break notes already written to v3.9's grammar, and #710's rule is the one v3.9 implements.
- **A fact about an external system is only as checkable as its evidence in the repository.** A fresh external fact means its evidence has not changed, not that the external system has not.
- **`dkify check` gets no grounding leg.** A stale fact is a cache miss to re-verify on use, not a defect for CI to fail. v3.9 adds none either.
- **The grounding cost is measured by repository-only tooling** (`scripts/ground_cost.py`) on core `dkify.usage`. The core line budget has 25 lines free for the whole stack, and a core subcommand would cost about 35. Codex and OMP runs are unmeasured.
- **The comparison of three live planning runs needs a person to start them**, because each is a live agent session that spends real tokens. It is planned as a held row with its evidence file.
- **The core line budget is 15,100, with 15,075 used on 36690320.** This feature adds no line to `src/dkify`.

## Clarifications

### Session 2026-10-20

- Q: Which commit does a fact cite, and what happens to it when the branch is squash-merged? → A: The commit the writer read the sources at. `dkify ground pin` then adds a content digest, so the fact stays checkable when that commit is gone: after a squash merge or a rebase, or in a clone that never fetched it. An unpinned fact whose commit is gone is `unknown`. (source: assumption) — **Superseded by the re-scope below**:
  - The rationale was that dkify's own `main` was squash-merged (single-parent PR commits), so a branch commit never reached the default branch, and that the example repository in #710 allows squash merges too.
  - Asking writers to cite only default-branch commits would fail for a fixture the branch adds.
  - The issue's `git diff --quiet <commit> HEAD` rule still decides whenever the commit is present.
- Q: Does an uncommitted change to a cited path make the fact stale? → A: Yes, and so does a new untracked file under a cited directory. (source: assumption) — **Superseded by the re-scope below**.
- Q: Is staleness judged per symbol when a source names one? → A: No, per path; the symbol is a pointer for the person re-checking. (source: assumption) — v3.9 does the same (`ground.py:40`).
- Q: Should `dkify check` fail, or warn, when facts are stale? → A: Neither: `dkify check` gets no grounding leg. `dkify ground status` reports, and the planning commands re-verify on use. (source: assumption) — A stale fact is a cache miss, not a defect. Failing CI would make every change to cited code also a notes change, a tax the issue does not ask for. v3.9 has no such leg either.
- Q: How is "the tokens spent before the spec's first write" measured, and where does that code live? → A: `dkify feature new` records the session id, and repository-only tooling counts the tokens. (source: assumption) — **Superseded by the re-scope below**.

### Session 2026-10-20 (re-scope against v3.9)

- Q: What does this feature still build, now that v3.9 has `dkify ground status`? → A: The planning half of #710 (source: v3.9 review, `origin/main` 36690320):
  - the guidance in `/dk-specify`, `/dk-plan` and `/dk-auto`;
  - the note template;
  - the brief template's citing rule;
  - `/dk-auto`'s commit step for `.dk/ground/` and `.dk/memory/decisions.md`;
  - the Codex allow rule;
  - the grounding-cost measurement and its held live proof.

  The format, the staleness rule and the report are v3.9's (4d7415b4) and stay as they are.
- Q: Is `dkify ground pin` still needed? → A: No. Planning facts cite the merge-base with the default branch when their paths are unchanged on the branch, and HEAD otherwise. (source: assumption)
  - The merge-base survives a squash merge and a merge commit alike.
  - dkify's `main` now merges with merge commits.
  - The digest would cost about 30 core lines that the budget does not have (25 free for the whole stack).
  - A probe fixture added on a squash-merged branch is the case it leaves open: it turns unverifiable after the merge, and the next run that relies on it re-checks it.
- Q: Does an uncommitted change to a cited path make a fact stale? → A: No, as in v3.9 and #710's own rule, `git diff --quiet <commit> HEAD`. (source: assumption)
  - The planning bodies read the notes before they change any code, so a working-tree edit cannot mislead them.
  - Making the report compare with the working tree would change a shipped command's meaning for one edge case.
- Q: Where is the grounding cost measured? → A: In repository-only tooling, `scripts/ground_cost.py`, on core `dkify.usage`'s transcript readers. (source: assumption)
  - The session id is taken from the headless run, which prints it, so `feature.new` is unchanged.
  - The record is appended through `emit.event("ground.usage", …)` to the measured project's run log, as #710's Done-when suggests.
  - A core `dkify usage ground` would cost about 35 lines the budget does not have.
- Q: Who fixes `/dk-auto`'s commit step, now that #749 is superseded? → A: This feature, in T008, for v3.9's single `decisions.md`, with `.dk/ground/`. The `aafc3d25` precondition is moot. (source: coordinator, 2026-10-20)
