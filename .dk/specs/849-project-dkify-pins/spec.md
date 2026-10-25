# Feature specification: Per-project dkify pins

**Feature**: `849-project-dkify-pins`   **Branch**: `849-project-dkify-pins`   **Created**: 2026-10-25
**Input**: Intent `.dk/intents/029-project-pinned-dkify.md` (version 1.0.0, issue #901). It asks for:
- a repo that pins a dkify build runs that build on a shared machine, whatever the machine install is;
- a machine upgrade never re-renders or changes a pinned repo;
- before an upgrade, every repo owner sees which files and behaviours would change for them, and how to keep the
  old behaviour.

The trigger was the 2026-10-25 install of 3.10.1, which put #881's new `verify.undeclared` default into dk-os's local
sessions while dk-os's CI pinned 3.10.0. Grounded in `.dk/ground/upgrade.md`.

## User scenarios

### US1 — A pinned repo keeps its own dkify after a machine upgrade (P1)

A team pins dkify in its repo, as dk-os does for CI. The machine owner installs a newer dkify for other work. The
team's agents keep running the pinned build in that repo: hooks, `task verify` and every `dkify` command behave
as the repo's CI does. Unpinned repos follow the machine install, as today.

**Why this priority**: this stops a machine upgrade from silently changing another team's repo, the incident behind
#901.

**Independent test**: two repos under one temporary dkify home, one pinned to an older build present on the
machine. After the machine install changes, hook and command runs in the pinned repo report the pinned build. The
other repo reports the machine build.

**Acceptance scenarios**:

1. **Given** a repo that pins build A and a machine install of build B, with A present, **When** a hook or any
   `dkify` command runs in that repo, **Then** build A runs it.
2. **Given** a repo with no pin, **When** a hook runs, **Then** the machine install runs it, unchanged from today.
3. **Given** a repo that pins build A, which is not present on the machine, **When** a hook runs, **Then** it fails
   loudly. The message names the pin and the one command that makes the build present. It never silently runs
   build B.

### US2 — Re-rendering all projects leaves pinned repos alone (P1)

When the machine owner re-renders every registered project, which every install does, a pinned repo is rendered
only by its own build or not at all. It never gets another build's generated files.

**Why this priority**: an install re-renders every registered repo today, and that left uncommitted changes in a
peer's tree.

**Independent test**: the two-repo fixture. Re-render all projects with build B: the pinned repo's tracked files
are byte-identical afterwards, and it is named in the output.

**Acceptance scenarios**:

1. **Given** a pinned repo whose build is present, **When** all projects are re-rendered, **Then** it is left as it
   is and listed as pinned. Its own `dkify sync`, which runs its pinned build, renders it.
2. **Given** a pinned repo whose build is absent, **When** all projects are re-rendered, **Then** it is held and
   listed with the reason. The run reports this and still finishes the other repos.

### US3 — An install says what it changes before it changes anything (P2)

Before a newer dkify replaces the machine install, the person installing sees, for every registered repo: whether it
is pinned (and so unaffected), and for each unpinned repo, the settings whose effective value changes because a
default changed, each with how to keep the old behaviour. The warning comes before anything is installed or
re-rendered; the install then proceeds.

**Why this priority**: pins protect repos that opt in. Unpinned repos still change on upgrade, and their owners
need to be told precisely. The 2026-10-25 notice was written by hand and missed the behaviour change.

**Independent test**: with a repo that relies on a default the new build changes, the install prints that setting
for that repo as a warning, with its old and new values and how to keep the old one, before it changes anything.

**Acceptance scenarios**:

1. **Given** an existing machine install and registered repos, **When** an install of a newer build is requested
   **Then** it first prints, as a warning, each repo's pin status and inherited setting changes, with old value,
   new value and how to keep the old one.
2. **Given** the same, **When** the warning has been printed, **Then** the install proceeds, through dkify's
   reviewed upgrade path where it can, which keeps a recoverable record.
3. **Given** a first install on a machine with no dkify, **When** the install runs, **Then** it installs as today;
   there is nothing to review.
4. **Given** the listing, **When** another tool reads it, **Then** the same content is available as structured data,
   so peer agents can be told automatically.

### US4 — Doctor explains a repo's pin state (P3)

`dkify doctor` in a repo reports its pin, whether that build is present, and whether hooks run it. It replaces
today's warning that only says CI and the machine differ.

**Why this priority**: it turns today's mismatch warning into a fix the owner can act on.

**Independent test**: doctor in a repo pinned to an absent build reports the missing build with the command that
adds it. In a repo pinned to a present build, it reports the pin as active.

**Acceptance scenarios**:

1. **Given** a repo pinned to an absent build, **When** doctor runs, **Then** it warns, naming the pin and the
   command that makes it present.
2. **Given** a repo pinned to a present build, **When** doctor runs, **Then** it raises no pin warning; `dkify
   versions list` shows the repo and its pin.

### Edge cases

- **Two pin sources that disagree** (the repo's dkify setting and a CI pin file naming different builds): the
  repo's own dkify setting wins, and doctor reports the disagreement.
- **A malformed pin** (not a full commit or a known tag): an error naming the file and value. Never a guess.
- **A git worktree of a pinned repo** (swarm lanes, isolated worktrees): it follows the repo's pin.
- **A pin naming the machine install's own build**: no second copy is needed, and the repo runs the machine install.
- **No network when a pinned build must be added**: the command fails and says so. A build added earlier works
  offline.
- **3.x projects** stay held exactly as today.

## Requirements

### Functional requirements

- **FR-001**: A repo MUST be able to declare the dkify build it uses, as a full 40-character commit or a release tag
  (`vX.Y.Z`), in its own dkify settings. A branch name MUST be rejected, because it moves. *(US1)*
- **FR-002**: The system MUST resolve a repo's pin from one ordered set of sources: the repo's dkify setting, then
  the CI pin files dkify already recognises. It MUST report which source supplied it, and MUST reject a malformed
  value with an error naming its source. *(US1, US4)*
- **FR-003**: Users MUST be able to add, list and remove dkify builds kept side by side on a machine. They come only
  from the sources and with the integrity checks the reviewed upgrade already trusts. An added build MUST work
  offline afterwards. *(US1)*
- **FR-004**: Every hook and `dkify` command run in a pinned repo MUST execute the pinned build when it is present.
  Unpinned repos MUST run the machine install. *(US1)*
- **FR-005**: When a repo's pinned build is absent, hooks MUST fail visibly with the pin and the command that adds
  the build, and MUST NOT fall back to the machine install. *(US1)*
- **FR-006**: Re-rendering all registered projects MUST NOT write a pinned repo whose pin differs from the running
  build. It MUST be held and listed with its pin, and whether that build is present. The other repos MUST still be
  processed. *(US2)*
- **FR-007**: Installing a newer dkify over an existing machine install MUST first produce, without writing
  anything:
  - each registered repo's pin status;
  - for unpinned repos, every setting whose effective value changes because a packaged default changed, with old
    value, new value and how to keep the old one.
  *(US3)*
- **FR-008**: The install MUST print that listing as a clear warning before it changes anything, and then proceed;
  no consent is required (owner, 2026-10-25). For a trusted source,
  when the installed build has the reviewed upgrade, it MUST then apply through that path rather than a separate
  one. For a developer source (a local checkout), or an installed build without the reviewed upgrade (3.10.0), it
  MUST proceed with today's install and say that no reviewed record was kept. *(US3)*
- **FR-009**: The listing MUST also be available as structured data. *(US3)*
- **FR-010**: A first install on a machine with no dkify MUST behave as today. *(US3)*
- **FR-011**: Doctor MUST report a pinned repo whose pin is not active (its build is absent, its sources
  disagree, or the value is malformed), naming the pin, its source and the fix, using the finding codes the upgrade
  schemas already list. An active pin raises no finding; `dkify versions list` shows which repos pin which build.
  *(US4)*
- **FR-012**: Pin resolution on the hook path MUST keep hooks within their existing latency budget, and the
  `--version` fast path within its budget. *(US1)*

### Key entities

- **Project pin**: the dkify build a repo declares (a commit or tag), plus where it was declared.
- **Kept build**: one dkify build stored on the machine beside the machine install, identified by its commit.
- **Upgrade impact**: per registered repo, its pin status and its inherited setting changes, each with old value,
  new value and how to keep the old one.

## Success criteria

- **SC-001**: In the two-repo test, 100% of hook and command runs in the pinned repo report the pinned build, and
  100% in the unpinned repo report the machine build.
- **SC-002**: Re-rendering all projects changes 0 tracked files in a pinned repo.
- **SC-003**: For an upgrade that changes a packaged default (#881's `verify.undeclared`), the pre-install listing
  names that setting for every unpinned repo that relies on it, with a keep-old-behaviour instruction, printed
  before anything is written.
- **SC-004**: Hook p95 stays under 80 ms, and `dkify --version` under 60 ms, as budgeted today.
- **SC-005**: A pinned repo whose build is absent produces a visible hook failure naming the fix in 100% of runs;
  none silently use the machine install.

## Assumptions

- **Unpinned repos keep following the machine install** (the intent's open question, default taken). Pinning is
  opt-in, so nothing changes for a repo that does not pin.
- **Use the existing reviewed upgrade, not a parallel plan** (reconciled with the code). dkify already has a
  reviewed, consented, journaled upgrade (`dkify upgrade --plan|--apply|--rollback`). Its settings review already
  classifies a changed packaged default as an inherited change. The gap is that `install.sh` bypasses it
  (`.dk/ground/upgrade.md`).
  - So US3 routes an install over an existing one through that path. It does not add the hand-written
    behaviour-change register the intent proposed.
  - Behaviour changes that are not settings remain the release notes' job (UPGRADING.md, CHANGELOG).
- **Delivering the listing to peer agents is out of scope**; structured output is enough (intent Out of scope).
- **CI and hosted installs are out of scope**; they already pin.
- **A kept build is installed from the same trusted sources and integrity checks** the reviewed upgrade already
  uses. No new trust path.

## Clarifications

### Session 2026-10-25

- Q: Should an unpinned repo follow the machine install, or default to the build it was last synced with? → A: Follow the machine install; pinning stays opt-in. (source: brief, the intent's stated default)
- Q: What may a pin name? → A: A full commit or a release tag, never a branch. (source: assumption) — A branch moves, so a pinned repo would change without a commit, which is the problem being fixed.
- Q: When re-rendering all projects, should a pinned repo be rendered by its own build or held? → A: Held and listed; the repo's own `dkify sync` (through the shim, so its pinned build) renders it. (source: assumption) — Holding is the simplest way to guarantee FR-006, and a pinned repo's renders already come from its build.
- Q: Where may a kept build come from? → A: Only the trusted sources and integrity checks `dkify upgrade` already uses. (source: assumption) — It adds no new trust path; security policy stays as it is.
- Q: Over an existing install, does `install.sh` need explicit consent (`--yes` or an environment flag) before installing when the listing shows changes, or is printing the listing enough? → A: Warn clearly with the full listing, then proceed; no consent gate. (source: user, 2026-10-25: "Warn and make clear … but proceed anyway")
