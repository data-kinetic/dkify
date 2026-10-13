# Feature specification: dkify names dk-harnesses as the plane plugin's home

**Feature**: `002-plane-plugin-home`   **Branch**: `002-plane-plugin-home`   **Created**: 2026-10-10
**Input**: The owner's brief (Philipp, 2026-10-10). DKOSPLAT-60's plane plugin was written in
dkify-marketplace-private #1→#2→#3 and ported on 2026-10-07 into data-kinetic/dk-harnesses
`plugins/plane` (PR #14, merge `9060143d`, tag `plane--v0.1.0`; decision D025 there: "`plugins/plane/`
is Plane's only home"). The marketplace PRs will be closed as replaced. dkify still points at the
old repository: `tests/fixtures/stage-status/plane-plugin/README.md`, `capabilities.toml` (two
notes) and `.dk/specs/001-dkv3-port/contracts/cli.md`. Verify each on `origin/main`, fix them, keep
every test that reads those files green, and where a reference is load-bearing (a test or the
leak rule depends on the name) explain and handle it rather than delete it.

## User scenarios

### US1 — A reader follows dkify's pointers to where the plane plugin lives (P1)

A dkify maintainer changing `dkify stage status`, or the plugin's maintainer, reads dkify's pointers
to the plane plugin: the capability ledger, the README beside the captured documents, the stage
contract test and feature 001's CLI contract. Each must lead to the repository that holds the
plugin today, with facts that are true there.

**Why this priority**: the old repository's pull requests are about to be closed. A pointer to it
sends the reader to code nobody maintains, and to an exit code the plugin no longer uses.

**Independent test**: read each pointer on the branch, then open the place it names in
dk-harnesses at `plane--v0.1.0`.

**Acceptance scenarios**:

1. **Given** dkify's living documents, **When** a reader looks up where the plane plugin lives,
   **Then** each names `data-kinetic/dk-harnesses` (`plugins/plane`) and none names
   dkify-marketplace-private as its home.
2. **Given** the README beside the captured stage-status documents, **When** the reader opens the
   path it gives in dk-harnesses at `plane--v0.1.0`, **Then** the four documents there are the same
   bytes as dkify's.
3. **Given** the ledger's note on the plane stage view, **When** the reader checks the plugin's
   behaviour it summarises, **Then** it matches the plugin as released (a link-only push with an
   unlinked stage exits 3).
4. **Given** the changed files, **When** dkify's test suite runs, **Then** every test passes,
   including the ledger test and the stage contract test.

### US2 — A session on feature 001 is not told the plugin has no home (P2)

A session that resumes feature 001 reads its memory. The blocker "The Plane plugin has no home
yet" is still `Active` there and names the old repository, and the feature's context says the
plugin is to be written there.

**Why this priority**: it is the same wrong pointer, in the records a session trusts first.

**Independent test**: read 001's blockers and context on the branch.

**Acceptance scenarios**:

1. **Given** 001's blockers, **When** a session reads T006-B001, **Then** it is resolved, saying
   where the plugin was delivered and when.
2. **Given** 001's context, **When** a session reads where the Plane client lives, **Then** it
   names dk-harnesses.
3. **Given** the decision log, **When** a reader reaches D005, **Then** a later decision says the
   plugin's home moved, and D005's own text is unchanged.

### US3 — A public entry cannot name DK's private marketplace (P2)

`dkify marketplace validate` refuses a public entry whose text names a known private source
(MK013). The only name it knows is dkify-marketplace-private. That repository stays private
whether or not it is archived, so the name stays. The plugin's new home is private too, and a
public entry naming it passes today.

**Why this priority**: the leak rule is the one place the old name is load-bearing; moving the
plugin's home without teaching the rule the new one leaves it guarding the wrong door.

**Independent test**: validate a public marketplace whose entry text names each private source.

**Acceptance scenarios**:

1. **Given** a public marketplace with an entry whose text names `data-kinetic/dk-harnesses`,
   **When** it is validated, **Then** MK013 is reported for that entry.
2. **Given** the same with `data-kinetic/dkify-marketplace-private`, **When** it is validated,
   **Then** MK013 is still reported.

### Edge cases

- A dated record (a decision, a research note, a brief, a changelog) names the old repository: it
  says what was true on its date and stays as written. A decision is superseded, never rewritten.
- A later change puts the old name back into a living pointer: a test fails.
- The old repository is archived or deleted: no living pointer leads there, and the leak rule
  still refuses its name.

## Requirements

### Functional requirements

- **FR-001**: Every living pointer in dkify to the plane plugin's home MUST name
  `data-kinetic/dk-harnesses` (`plugins/plane`): the capability ledger's notes, the README beside
  the captured stage-status documents, the stage contract test's description, feature 001's CLI
  contract and feature 001's context. *(US1, US2)*
- **FR-002**: What those pointers say about the plugin MUST be true of it as released at
  `plane--v0.1.0`: the path of the captured documents, the module that builds the stage view, and
  exit 3 for a link-only push with an unlinked stage. *(US1)*
- **FR-003**: A test MUST fail when a living pointer names dkify-marketplace-private, and when
  it no longer names dk-harnesses. *(US1)*
- **FR-004**: Feature 001's blocker T006-B001 MUST be recorded as resolved, with where the plugin
  was delivered and when. *(US2)*
- **FR-005**: The decision log MUST gain a decision recording the plugin's home, superseding
  what D005 says about it; D005 MUST NOT be edited. *(US2)*
- **FR-006**: The leak rule MUST refuse a public entry that names `data-kinetic/dk-harnesses`,
  and MUST keep refusing one that names `data-kinetic/dkify-marketplace-private`. *(US3)*
- **FR-007**: Dated inputs and records (`_research/`, `briefs/`, changelogs, closed decisions,
  the leak rule's own test data) MUST stay as written. *(US1, US2)*

### Key entities

- **Living pointer**: a sentence in a file dkify's maintainers or sessions read as current (the
  ledger, a fixture README, a test's description, a contract, a feature's context or blockers)
  that says where the plane plugin lives.
- **Dated record**: a file that says what was true on its date (a decision, a research note, a
  brief, a changelog). It is superseded, not edited.
- **Known private source**: a repository name the leak rule refuses in a public entry's text.

## Success criteria

- **SC-001**: No living pointer names dkify-marketplace-private as the plugin's home. Every
  remaining mention is the leak rule, its test data or a dated record, and each is listed with its
  reason.
- **SC-002**: dkify's full test suite passes on the branch, and the new tests fail on `origin/main`.
- **SC-003**: Validating a public marketplace reports MK013 for an entry that names either
  private source.

## Assumptions

- The plugin's home was checked on 2026-10-10: dk-harnesses PR #14 merged as `9060143d`, tag
  `plane--v0.1.0` on that commit, and the four captured documents under
  `plugins/plane/runtime/tests/stage/fixtures/stage-status/verified/` are the same bytes as dkify's
  and as dkify-marketplace-private #3's (`e551dbd`).
- Closing the marketplace pull requests and archiving that repository are the owner's decisions,
  taken elsewhere. Nothing here depends on either.
- No version bump: `AGENTS.md` bumps the version only when asked.
- The core line budget is not raised: the leak rule's change adds no line.

## Clarifications

### Session 2026-10-10 (answered from the brief and the repository's own rules)

- Q: Is this a feature, or a note in `.dk/plans/`? → A: A feature (source: user, the owner's
  brief asks for the spec flow and `dkify task begin` / `verify`) — the change is small, and the
  tasks still each carry their proof.
- Q: Is D005 edited? → A: No; a new decision supersedes what it says about the plugin's home
  (source: `.dk/memory/decisions.md`: "never rewritten — supersede an old decision with a new
  one") — the log's own rule.
- Q: Is the leak rule's constant removed or renamed? → A: Neither. It keeps the old name and
  gains `data-kinetic/dk-harnesses` (source: assumption) — the old repository stays private, so
  its name must still never reach a public entry; the new home is private too.
- Q: Are `_research/` and `briefs/` edited? → A: No (source: assumption) — they are the dated
  inputs feature 001 was built from, and they describe the plan as it then was.
- Q: Is the leak rule's test data renamed (`PRIVATE` in `test_marketplace_leak.py`)? → A: No
  (source: assumption) — there the name is an example of a private source, not a pointer to the
  plane plugin.
