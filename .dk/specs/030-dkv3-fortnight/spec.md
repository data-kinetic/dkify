# Feature: DK v3 fortnight — dkify claims made true

**Feature**: 030-dkv3-fortnight · **Brief**: `briefs/00-dkv3-dkify.md` · **Plane**: DKOSPLAT-60, -77, -75, -61, -64
**Status**: specified, not implemented · **Base**: drafted against `8060639`, re-checked against `origin/main` `5a9c3ec`

## Summary

dkify currently claims five things that nothing enforces. `/dk-plane` maps stages to cycles and writes Done. A stage counts as closed once someone types ✅. "Plan before code" is advisory for code. Run sync can leave DK-OS stale or lose a run. The attribution rule is parsed and then ignored. The context and memory files that agents read first can lose data or claim enforcement that no check backs. This feature makes each claim mechanically true under the DK v3 definition of done: **SHA on main + validator probe passes + a planted violation fails; merged → Verifying; only the validator moves an item to Done.** It is delivered as seven PR-sized stages, one Plane item move per stage.

## Background and vocabulary

- **This directory is a delivery vehicle.** It exists so `/dk-plan`, `/dk-tasks`, `/dk-stage` and `/dk-implement` have one feature to work from. Requirements that an existing spec or plan already owns are **referenced here, not restated**. Every stage writes its exit gate into its owning file (see *Requirement homes*). The brief's per-section reuse maps, genuine-gap proofs and environment matrices are the authoritative detail behind each requirement below. They are cited as `brief §<section>`.
- **Stage N** in this feature means one of the seven stages below. It is **not** the Plane label "dkify S6–S12", and it is not spec 016's fix-order numbering (lesson L034). In the repo, work is named by `DKOSPLAT-n` plus the stage title, never by a bare `S<n>`.
- **Closure** of a stage is one of `verified`, `claimed`, `unverifiable`, `contradicted` or `open`, derived from recorded evidence (Stage 2).
- **Verifying** is the Plane state (or the `dk:verifying` label when a project has no such state) that a merged stage moves to. **Done** belongs to the validator alone (DKOSPLAT-57, out of scope).
- **Planted violation** means a test that deliberately breaks the rule and must be rejected. Every exit gate ships one. **Positive control** means the paired test that must pass.

### Requirement homes (extend, never respin)

| Stage | Plane | Owning spec / plan (extended) | Exit-gate line written into | Owning ids |
|---|---|---|---|---|
| 1 | DKOSPLAT-60 | ad-hoc plan `.dk/plans/2026-09-28-dkosplat-60-plane-stage-work-item.md` (created by Stage 1) | that plan, `## Exit gate (DKOSPLAT-60)` | — |
| 2 | DKOSPLAT-77 part B, phase 1 | stage machinery (`/dk-stage close`, `dk.stage-status.v1`, run-sync `feature` section #400); addendum plan `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md` (created by Stage 2) | that plan, `## Exit gate (DKOSPLAT-77b)` | — |
| 3 | DKOSPLAT-77 part A | spec `010-runtime-split` T130–T132 → new T133–T136 under the same "plan gate" heading | `010/tasks.md` T136 | 010 T133–T136 |
| 4 | DKOSPLAT-75 | plan `.dk/plans/2026-09-28-480-dkos-run-sync.md` → new "Follow-ups (DKOSPLAT-75)" section | that plan, `## Exit gate (DKOSPLAT-75)` | #483, #484 |
| 5 | DKOSPLAT-61 | spec `011-identity-and-attribution` Phase 4 T230–T233, plus #438 | `011/tasks.md` under Phase 4 | 011 T230–T233 |
| 6 | DKOSPLAT-64 | #427 recover/`record_blockers` work (#462, #461); #426/#299 pointer work (#430); spec 011 Phase 5 T244 (as rewritten by 011 plan V3); a new doctor rule | `011/tasks.md` after T244 | 011 T244; #462, #461, #430 |
| 7 | DKOSPLAT-77 part B, phase 2 | same as Stage 2 (addendum plan) | that plan, S7 block | — |

### Stage order and waves

| Stage | Plane | Title | Due | Depends on (in-repo) | Wave |
|---|---|---|---|---|---|
| 1 | DKOSPLAT-60 | `/dk-plane`: stage = one work item; merged → Verifying, never Done | **2026-10-01** | — | 1 |
| 2 | DKOSPLAT-77 (B1) | Stage closure from recorded evidence; `dk.stage-status.v2`; `feature evidence` / `feature verify` | start now | — | 1 |
| 3 | DKOSPLAT-77 (A) | Plan gate judges code edits by this work's plan | start now | Stage 2 | 2 |
| 4 | DKOSPLAT-75 | Run sync: #483, #484, live staging recording | start now | — | 1 |
| 5 | DKOSPLAT-61 | Attribution enforced at construction, `commit-msg` hook, CI | **2026-10-09** | Stage 1 | 2 |
| 6 | DKOSPLAT-64 | Context and memory say only what is true | start now | Stages 3, 5 | 3 |
| 7 | DKOSPLAT-77 (B2) | `dk.run.sync.v3` wire + capability negotiation (dkify side) | start now | Stages 2, 4 | 2 |

"Due" is a deadline, not a start date. Every wave-1 stage starts now. The dependencies come from shared files (brief §Staging file map), plus two functional dependencies that each have a stated fallback, so no stage waits on another for correctness.

## User Scenarios & Testing

### Stage 1 — DKOSPLAT-60 · `/dk-plane` tracks stages as work items

#### US-1: Each stage is one Plane work item (P1)

**As a** delivery lead, **I want** each stage in a feature's `stage-status.md` to appear as exactly one Plane work item under the feature's epic, with the stage's tasks as its children, **so that** Plane tracks delivery the way the v3 kickoff defined it.

**Acceptance Scenarios:**

```gherkin
Given feature F whose stage-status.md lists stages 1–3 and a bound Plane project
When a dry-run push (or /dk-plane populate) runs
Then the plan holds one work-item creation per stage, referenced as stage:F/<n>, parented to F's epic,
     named "F · Stage <n> — <title>"
  And each task's work item is parented to its stage's work item (task → stage from the stage's task range)
  And the plan creates zero cycles

Given the same push is run a second time
Then nothing changes (links are keyed by stage:F/<n>, never by title)

Given a stage item that was seeded by hand (e.g. DKOSPLAT-61)
When the operator links stage:F/<n> to DKOSPLAT-61
Then the next push updates that item instead of creating a duplicate

Given the binding sets stage items to link-only
When push runs with an unlinked stage
Then no stage item is created and the stage is listed as unmapped in the report
```

**Edge Cases:**
- dkify is not on PATH, so the stage evidence view (Stage 2) is unavailable. Stages are read from headings, task parents are not mapped, and the report says so.
- Stage 2 is not merged yet. Closure falls back to the ✅ mark, and the report states `closure_source: mark`.

#### US-2: dkify never writes Done (P1)

**As the** validator owner, **I want** nothing dkify writes to set a work item to a Done-group state, **so that** only the validator can move an item to Done.

```gherkin
Given a stage whose closure is verified (or ✅ before Stage 2), or a ticked task
When the desired state is computed
Then it is the project's Verifying state, or the dk:verifying label if the project has none

Given any action whose payload would set a state in Plane's completed group
     (resolved by state group, not by name) — via move, handover, lifecycle, populate or push
When the client is about to write it
Then the write is refused with a typed error naming the validator as the only writer of Done
  And no HTTP write was issued

Given a manifest that asks for state: Done
When push --dry-run runs
Then it fails loudly
```

#### US-3: PRs carry the work item's real reference (P1)

**As a** reviewer, **I want** a PR opened by `/dk-plane run` to be titled `[<PROJECT>-<seq>] <conventional subject>` from the work item's real identifier and sequence id, **so that** the PR and the Plane item are linked unambiguously.

```gherkin
Given a work item in project DKOSPLAT with sequence id 61
When the operator asks for its reference
Then "DKOSPLAT-61" is printed, from the API's project identifier and work-item sequence id

Given that PR merges
When /dk-plane reconcile runs
Then the item moves to Verifying and loses dk:in-flight — never Done
```

#### US-4: Cycles are only the time boxes a planner declared (P2)

**As a** planner, **I want** cycles to be only the weekly time boxes someone declared, **so that** dkify never derives a cycle from a stage or invents one.

```gherkin
Given a source repo that declares no cycles
When the Plane scaffold is generated
Then no cycle is emitted and no item carries a synthetic "delivery" cycle
  And per-stage items appear when stage-status.md exists

Given a new project is initialised
Then its Plane config says stages map to work items

Given an existing project whose config still says stages map to cycle (the unedited old default)
When dkify upgrade runs
Then the value is rewritten to work_item and the rewrite is reported
  And any other non-default value is left alone with a warning
  And a project doctor run reports stage→cycle as unsupported
```

### Stage 2 — DKOSPLAT-77 part B, phase 1 · stage closure from evidence

#### US-5: Closing a stage records evidence, not a keystroke (P1)

**As a** maintainer, **I want** `/dk-stage close` to record the closing commit SHA and the CI run for it, **so that** a closed stage carries proof instead of an emoji.

```gherkin
Given stage 1 of feature F whose PR #N is merged and gh is authenticated
When `dkify feature evidence F --stage 1 --pr N` runs
Then stage-status.md gains, under Stage 1 only, one line
     "**Closed by**: <40-hex sha> · CI <run url> · <conclusion> · recorded <RFC3339>"
  And nothing else in the file changes

Given the same command inside GitHub Actions with --sha HEAD
Then the CI URL is built from the Actions environment and the conclusion from --ci-conclusion, without gh

Given gh is unavailable and no --ci-url/--ci-conclusion is given
Then the command exits 2 naming the remedy and writes nothing

Given the operator supplies --sha, --ci-url and --ci-conclusion by hand
Then the line is recorded and marked source: manual

Given /dk-stage close runs and evidence recording fails
Then ✅ is not written — unless --no-evidence was passed, in which case ✅ is written and later reported as claimed
```

#### US-6: The validator can tell verified from claimed (P1)

**As the** validator, **I want** every stage's closure derived from its evidence and checkable with one command, **so that** a ✅ without proof, or with contradicting proof, is reported and fails strict mode.

```gherkin
Given a stage marked ✅ whose evidence SHA is an ancestor of the default branch and whose conclusion is success
Then its closure is verified

Given ✅ with no evidence                                       Then closure is claimed
Given evidence whose SHA is not in the local object store       Then closure is unverifiable and the remedy is git fetch
Given a local SHA that is not on the default branch, or conclusion ≠ success   Then closure is contradicted
Given no ✅                                                      Then closure is open

When `dkify feature verify F` runs
Then each stage's closure is printed; claimed warns; contradicted errors
When `dkify feature verify F --strict` runs
Then it exits 1 on any claimed, unverifiable or contradicted stage, naming the stage and the reason
When `dkify feature verify F --json` runs
Then it emits dk.stage-status.v2: every dk.stage-status.v1 field (including task_ids) plus closure and evidence

Given any existing stage-status fixture
Then the dk.stage-status.v1 output is byte-for-byte unchanged
  And "closed" (as used by implement --stage, swarm and the MCP stage tool) still means the stage carries ✅
      (any closure other than open); closure is additive information, and `feature verify --strict` is the gate
```

### Stage 7 — DKOSPLAT-77 part B, phase 2 · DK-OS receives evidence only once it asks

#### US-7: Negotiated evidence on the wire (P2)

**As** DK-OS, **I want** to receive per-stage closure and evidence only after I advertise that I understand it, **so that** no consumer ever gets a shape it cannot read.

```gherkin
Given a binding recorded run_sync: dk.run.sync.v3 at mesh enroll because DK-OS's capabilities listed it
When a run is enqueued
Then the envelope is dk.run.sync.v3, its feature.stage_status validates against dk.stage-status.v2, and its run validates against dk.run.v3

Given a binding that did not record v3
When a run is enqueued
Then the envelope is dk.run.sync.v2, byte-identical to today's fixture
```

**Edge Cases:**
- A binding enrolled before DK-OS ships v3 keeps v2 until it is re-enrolled. `dkify mesh enroll` is the documented upgrade step.
- The dkify version stays only in `User-Agent: dkify/<version>`. It is not copied into the envelope, because that would give one fact two sources.

### Stage 3 — DKOSPLAT-77 part A · plan before code, for code

#### US-8: Code edits on a feature branch need that feature's plan (P1)

**As a** maintainer, **I want** an agent editing code on a feature branch to be blocked when that feature has no plan, **so that** "plan before code" is a gate for code and not only for spec artifacts.

```gherkin
Given branch feature/014-example and no .dk/specs/014-example/plan.md
When the agent edits src/x.py
Then the edit is blocked and the message names 014-example and the wanted plan path, with the command that creates it

Given the same branch and that plan exists
Then the edit is allowed

Given feature resolution would only be a guess (several spec dirs, non-feature branch — the "latest" rule)
Then the newest spec directory is NOT treated as the active feature; the branch-plan rule applies (US-9)
```

#### US-9: Ad-hoc work needs a plan written for this branch (P1)

**As an** implementer on ad-hoc work, **I want** a code edit to pass only when a plan for this branch exists, **so that** one old plan on the default branch no longer unlocks every future edit (the D209 defect).

```gherkin
Given branch fix/foo, a plan for another feature on the default branch,
  And nothing under .dk/plans/ or .dk/bugs/ added or changed relative to the merge-base
When src/x.py is edited
Then the edit is blocked with "no plan for this branch"      # the planted violation

Given branch fix/foo and .dk/plans/2026-09-30-foo.md added on this branch (committed or in the working tree)
Then the edit is allowed                                      # the positive control

Given no git repository, or dkify not on PATH
Then the gate falls back to its previous behaviour and says so once on stderr — it never blocks every edit

Given an edit to a planning artifact under .dk/specs/<f>/
Then the existing spec-path behaviour is unchanged (planning artifacts exempt; tasks.md gated by its feature's plan)
```

#### US-10: Headless task agents are judged by their task (P2)

**As** `dkify implement`, **I want** the task agents I launch to receive the active feature and task id, **so that** the gate judges by the task without guessing and warns when an edit falls outside the task's declared outputs.

```gherkin
Given DK_FEATURE=015-app-harness and DK_TASK_ID=T009 in a task agent's environment and a plan for 015
When the agent edits a path outside T009's declared outputs
Then the edit is allowed with a warning naming T009 and its declared paths
```

**Edge Cases:**
- In this repo, branches are `feat/NNN-…`. No feature resolves from the branch, so the branch-plan rule governs. This is deliberately stricter than today. Stages still open when Stage 3 merges run under `dkify implement` or with `DK_FEATURE=030-dkv3-fortnight` exported.
- The generated context block states the rule truthfully: code edits need the active feature's plan or a plan added on this branch.

### Stage 4 — DKOSPLAT-75 · run sync neither loses nor mis-states a run

#### US-11: A feature state that returns to an earlier value reaches DK-OS (#483) (P1)

**As an** operator, **I want** DK-OS to show the feature state my checkout actually has after tasks are ticked and then unticked, **so that** the control plane is never silently stale.

```gherkin
Given a run whose feature section was accepted as X, then as Y
When the checkout's state returns to X and the run is saved again
Then a new sync entry is queued whose idempotency key differs from X's first key
  And after `dkify runs sync` DK-OS's feature content hash equals X's

Given an identical re-save with no intervening accepted Y
Then nothing new is queued

Given rows already queued or accepted before this change
Then their idempotency keys are unchanged byte-for-byte
```

#### US-12: A run saved while the store was locked still reaches DK-OS exactly once (#484) (P1)

**As an** operator, **I want** a run that was saved while the local store was busy to reach DK-OS the next time sync runs, exactly once, **so that** a lock never silently loses a run.

```gherkin
Given another connection holds a write lock on the store for longer than 5 s while an ended run is saved
Then the local run is kept and stderr says the export is pending, naming `dkify runs sync` as the remedy
When the lock is released and `dkify runs sync` runs
Then the run is queued and sent exactly once and the report shows recovered: 1
When `dkify runs sync` runs again
Then nothing new is queued (recovered: 0)
```

#### US-13: A recorded live exchange with DK-OS staging (P1)

**As the** validator, **I want** to replay a recorded live staging exchange made with the client that shipped, **so that** "done" rests on the real service and not only on the loopback stub.

```gherkin
Given an enrolled checkout holding dkos:runs:write against DK-OS staging
When the opt-in recording script runs
Then a redacted recording is committed showing (a) first send accepted, not replayed,
     (b) identical re-send accepted as replayed, (c) same key with another body refused as idempotency_key_reused
  And the sync report's held list names (c)
  And an offline test validates the recording's shape, its staging host, (b) and (c)

Given DK_API_BASE does not point at staging
Then the recording script refuses to run
```

**Edge Cases:**
- Staging returned 404 for `/v1/capabilities` unauthenticated on 2026-09-28. If that persists when authenticated, the recording covers bare-run envelopes and says so.
- The recording needs a staging credential that a human holds. Until one is available, the live half of the exit gate stays an honest unchecked box.

### Stage 5 — DKOSPLAT-61 · attribution enforced at every layer

#### US-14: No commit dkify creates carries a banned trailer (P1)

**As a** maintainer, **I want** every commit dkify creates to carry the configured trailer exactly once and no banned phrase, **so that** the attribution rule is enforced at construction. This covers implement, auto, swarm, mesh, the remote worker, project bootstrap, adopt/tick commits, saved attempts and lane merges.

```gherkin
Given attribution: dkify and a task description ending "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
When dkify implement commits the task
Then the commit message has no co-authored-by: claude line (any case)
  And exactly one "Co-Authored-By: Dkify <dkify@datakinetic.com>" line
  And stderr names the stripped phrase and .dk/memory/attribution.md

Given a message whose body prose quotes a banned phrase but whose trailer block is clean
Then the message is byte-identical after finalization (only the trailer block is stripped; the body only warns)

Given a squash of six commits each ending with the trailer
Then the finalized message carries the trailer once
```

#### US-15: An agent's own commit is cleaned by a hook dkify installed (P1)

**As a** maintainer of a scaffolded project, **I want** an agent's own `git commit` carrying a banned trailer to be rewritten by a `commit-msg` hook that dkify installed, **so that** commits dkify did not construct are covered too.

```gherkin
Given a project after dkify init or upgrade with no hook manager
When an agent commits with "Co-authored-by: Claude <c@a>"
Then the commit lands without that line and with the configured trailer, and a warning names the phrase and the rule file
  And the installed hook is in the repository's real hooks directory (correct in linked worktrees too)

Given a repo using husky, lefthook or core.hooksPath
When init or upgrade runs
Then the manager's hook is not overwritten; the one line to add is printed; dkify doctor warns the hook is not installed

Given dkify is not on PATH when the hook fires
Then the commit proceeds with one stderr line (CI is the backstop)
```

#### US-16: CI fails a PR that carries a banned trailer (P1)

**As a** reviewer, **I want** CI to fail a PR whose commits or body carry a banned trailer, **so that** `--no-verify` and hand-written PR bodies are caught before merge.

```gherkin
Given a branch with one commit whose trailer block has "Co-authored-by: GPT-4 <x>"
When `dkify attribution check --range origin/main..HEAD` runs
Then it exits 1 naming the commit SHA, the line and .dk/memory/attribution.md

Given a PR body file containing "🤖 Generated with [Claude Code]"
When checked with --pr-body-file
Then it exits 1

Given the base ref is missing (shallow checkout)
Then the check exits 2 with a named error — never 0

Given attribution: none
Then the hook is a no-op, construction adds no trailer, and the check passes any trailer
```

#### US-17: A repo's own authorship policy is not misread as a ban (#438) (P2)

**As an** owner of a repo with its own authorship policy, **I want** `dkify init` to stop misreading sentences that require co-author trailers as bans, **so that** my project lands in the right attribution mode.

```gherkin
Given AGENTS.md says "Keep Co-authored-by trailers; never edit CHANGELOG.md" or "do not strip co-author trailers"
Then no conflict is detected

Given a workflow step runs ./scripts/check-trailers.sh and that script rejects co-authored-by
Then the conflict is detected and the script line reported (one level of script following)

Given an edited §6 in principles.md
When dkify upgrade runs twice
Then the warning prints once and names the real remedy: replace §6 with the pointer line

Given a malformed attribution.md, or an Author identity line with more than one backticked value
When dkify doctor runs
Then a finding reports it (new code, next free at implementation time)
```

### Stage 6 — DKOSPLAT-64 · context and memory say only what is true

#### US-18: Adopting a retained memory file merges, never erases (#462) (P1)

**As an** operator, **I want** adopting a retained memory file during recovery to merge it, **so that** nothing recorded since the task's base is lost.

```gherkin
Given a rejected task whose retained worktree appended "## T-B001" to memory/blockers.md, and main since appended "## T090-B001"
When `dkify implement recover --adopt-file T:.dk/specs/F/memory/blockers.md` runs
Then the file holds both entries (three-way merge: base = the task's base, ours = HEAD, theirs = retained)

Given overlapping edits to the same lines
Then recover refuses, prints the conflict hunks, exits 1, and leaves the file unchanged

Given --adopt-file on a path outside .dk/specs/*/memory/
Then today's copy semantics are kept
```

#### US-19: Blocker ids are unique whoever writes them (#461) (P1)

**As an** operator, **I want** every blocker id on the default branch to be unique and task-scoped, **so that** two blockers never share an id.

```gherkin
Given a task diff that adds "## B076 — x" to blockers.md while B076 is already defined
When the engine commits the task
Then the agent's section is renumbered to <task>-B<next> by the same allocator record_blockers uses
  And the rewrite is reported on stderr

Given an unscoped new "## B077 — y" with no collision
Then it is re-scoped to <task>-B<next> too

Given the /dk-implement command body
Then it tells agents to report blockers in the result payload and not to allocate ids themselves
```

#### US-20: Upgrade warns about a hand-edited block only when the block was edited (#430) (P2)

**As a** maintainer, **I want** `dkify upgrade` to warn about a hand-edited generated block only when the block itself changed, and a stale block behind a symlink to be flagged, **so that** warnings are true and stale content is found.

```gherkin
Given CLAUDE.md = user notes + an unedited dkify block
When dkify upgrade runs
Then no "hand-edited" warning prints
Given the block itself edited
Then the warning prints

Given CLAUDE.md is a symlink to a file carrying the full pre-3.0 block
Then dkify doctor reports DK028 (stale content behind a symlink) and upgrade still never writes through the link
```

#### US-21: Every enforcement claim in the generated block is backed (P2)

**As an** agent, **I want** every enforcement claim the generated context block makes to be backed by an artifact that exists, **so that** I can act on the block without checking it.

```gherkin
Given the rendered block claims claude enforces plan-before-edit with a PreToolUse hook
  And .claude/settings.json no longer wires the hook
When dkify doctor runs
Then it reports the claim as unbacked (warn)

Given the block claims "dkify doctor reports this" for a malformed attribution.md
Then the claim is backed only if a doctor attribution check is registered (Stage 5); before that it is reported unbacked

Given the block lists active tags or configured agents
Then each is checked against .dk/tags.yaml (active, runnable enforce) and the configured agents
```

#### US-22: The attribution rule file states the squash-merge fact (011 T244) (P3)

**As a** maintainer, **I want** `attribution.md` to say that the author field does not survive a squash merge and that GitHub synthesizes a `Co-authored-by:` line from it, **so that** readers know `--author` is the only lever over that line.

```gherkin
Given the scaffold template and this repo's attribution.md (byte-identical today)
When the rationale is corrected
Then the files stay byte-identical to each other
  And the rule file still parses to the same identity, trailer and ban list, proven by running the parser before and after
```

## Requirements

Each FR's detailed acceptance, reuse map and gap proof is in the cited brief section. FRs name user-visible behaviour, CLI verbs and wire contracts. Those are interfaces, not implementation choices.

### Cross-cutting (every stage)

- **FR-001**: Each stage ships as exactly one PR titled `[DKOSPLAT-n] <conventional subject naming the owning id>`. Its merge moves that Plane item to Verifying, never to Done. For DKOSPLAT-77, the PRs for Stages 2, 3 and 7 say "part k of 3", and only the last merge moves the item.
- **FR-002**: No new spec directory except this one. Each stage writes its exit-gate line into the owning file named in *Requirement homes*. Each task names the owning id it executes and ticks both the umbrella task and the owning line.
- **FR-003**: Every exit gate ships a planted violation (and, where stated, a positive control) as tests on a path that a `pull_request` workflow runs. No gate is checked only after merge.
- **FR-004**: Every gate fails loudly. A missing tool, credential or base ref produces an error that names the cause and the remedy. A gate that passes because it saw nothing counts as a defect.
- **FR-005**: No pinned schema changes. A new shape gets a new schema-version file, and the frozen-schema check passes in every stage.
- **FR-006**: Only one of each: stage parser, declared-output parser, feature-resolution rule set, blocker allocator, attribution finalizer and ban list. Every piece of new machinery maps to a genuine-gap row in the brief, with its grep proof.
- **FR-007**: Generated files are regenerated with `dkify upgrade` from the stage's own tree after each rebase, never hand-merged. `dkify upgrade --check` reporting no drift is part of every stage's exit gate.
- **FR-008**: Each stage appends one entry to the release ledger (`docs/releases-3.0.md` before the 3.0.0 tag, otherwise the next release's notes). The ledger is append-only, and no PR bumps the version.
- **FR-009**: New doctor finding codes are reserved: DK065 `attribution` (Stage 5) and DK066 `context_claims` (Stage 6). Spec 016 holds DK057–DK064.
- **FR-010**: No secrets, tokens or credentials appear in any log, recording or output. New files and tests carry the tags that govern them.

### Stage 1 — DKOSPLAT-60 (brief §DKOSPLAT-60)

- **FR-011**: A push or populate plans one work item per stage (`stage:F/<n>`, parented to the epic, named `F · Stage <n> — <title>`). It parents each task to its stage's item and creates zero cycles. Re-running is a no-op.
- **FR-012**: Stage task ranges and closure come from Stage 2's machine-readable stage view when dkify is available. Otherwise stages come from headings, no task parents are mapped, and the report says which source was used.
- **FR-013**: A merged or closed stage, or a ticked task, maps to Verifying. With no Verifying state, it maps to the `dk:verifying` label. The Done state is no longer required for a project to be writable.
- **FR-014**: Every Plane write path refuses a state in the completed group, resolved by group and falling back to name candidates where groups are absent. The refusal is a typed error that names the validator, and nothing is written. A manifest asking for Done fails its dry run.
- **FR-015**: A `ref` verb prints `<PROJECT>-<sequence_id>` from the API. `/dk-plane run` titles PRs `[<ref>] …`, and `reconcile` moves merged items to Verifying.
- **FR-016**: A `link` verb adopts a hand-seeded work item for a stage. A binding option `stage_items: create | link-only` (default `create`) controls whether push may create stage items, and unlinked stages are reported as unmapped.
- **FR-017**: The scaffold generator emits no synthetic cycle, and emits cycles only when they are declared.
- **FR-018**: New projects default to `stage_maps_to: work_item`. Upgrade migrates the old unedited `cycle` default and reports it, and warns on any other value. The Plane client's doctor reports `cycle` as unsupported.
- **FR-019**: All prose that says stages map to cycles is replaced by the new model: the command body, the scaffold Plane doc and the artifact docstring. This adds no new Plane surface to dkify core (#441).
- **FR-020**: CI runs the vendored Plane client's test suite on `pull_request`.

### Stage 2 — DKOSPLAT-77 part B, phase 1 (brief §DKOSPLAT-77 Part B, acceptance 1–6)

- **FR-021**: `dkify feature evidence F --stage N (--pr N | --sha S [--ci-url U --ci-conclusion C])` writes one `**Closed by**:` line under that stage and changes nothing else. Its sources are `gh` locally, the Actions environment in CI, or operator-supplied values marked `source: manual`. With no source available it exits 2 with the remedy and writes nothing. A stage holds at most one `**Closed by**:` line: re-recording the same SHA and conclusion is a no-op, and different evidence replaces the line and prints the replaced line on stderr.
- **FR-022**: Every stage has a derived closure (`verified | claimed | unverifiable | contradicted | open`), with the semantics in US-6. The ✅ mark is the claim: a stage without ✅ is `open` even when it carries evidence, and v2 still reports that evidence. The default branch is resolved as `origin/HEAD`, falling back to `main`.
- **FR-023**: `dkify feature verify [F] [--strict] [--json]` reports closure. `--strict` exits 1 on claimed, unverifiable or contradicted. `--json` emits `dk.stage-status.v2`, a superset of v1.
- **FR-024**: `dk.stage-status.v1` output is byte-for-byte unchanged. "Closed" keeps meaning "marked ✅" for existing consumers (`implement --stage`, swarm, the MCP stage tool, v1 `state`/exit-gate `met`), whatever the derived closure. Closure is reported alongside, never substituted; `feature verify --strict` is where claimed, unverifiable and contradicted stages fail.
- **FR-025**: `dk.stage-status.v2` has a JSON schema generated from code and validated against real output.
- **FR-026**: `/dk-stage close` records evidence through FR-021 and refuses to write ✅ when recording fails, unless `--no-evidence` is given. The stage templates show the `**Closed by**:` format.
- **FR-027**: A contract test feeds real `dkify feature verify --json` output to the Plane client's stage reader and asserts that it reads task ids and closure. It ships with whichever of Stage 1 and Stage 2 merges second.

### Stage 3 — DKOSPLAT-77 part A (brief §DKOSPLAT-77 Part A)

- **FR-028**: For code paths, the plan-before-edit gate resolves the active feature with the same rules as the MCP feature-context tool. The order is: explicit `DK_FEATURE`, then a `feature/<name>` branch whose directory exists, then the only spec directory. It never uses the "latest" guess. A parity test pins the two implementations to identical answers.
- **FR-029**: With a resolved feature, a code edit requires that feature's `plan.md`. Without one, it requires a plan (`.dk/plans/*.md` other than README, or `.dk/bugs/*/report.md`) that was added or changed on this branch relative to its merge-base, or is untracked. A block names the missing plan path and the command that creates it.
- **FR-030**: With no git repository or no dkify on PATH, the gate falls back to its previous behaviour and says so once. Spec-path behaviour (010 T130) is unchanged.
- **FR-031**: `dkify implement` exports `DK_FEATURE` and `DK_TASK_ID` to task agents. With `DK_TASK_ID` set, an edit outside the task's declared outputs is allowed with a warning. Declared outputs come from `dkify feature context --json [--task T]`, which reuses the one declared-output parser. A task that declares no outputs gets no out-of-scope warning; the hook prints one stderr note that the task declares none, and the plan requirement still applies.
- **FR-032**: The generated context block states the code-path rule truthfully.
- **FR-033**: The rendered hook in this repo equals the constant it renders from. Upgrade reports it as updated on an rc3 scaffold and leaves a hand-edited copy alone.
- **FR-034**: The hook's wall time is below 300 ms p95 on this repo.

### Stage 4 — DKOSPLAT-75 (brief §DKOSPLAT-75)

- **FR-035**: When a run's feature state recurs after a different state was accepted, the re-save gets a new idempotency key, derived with a recurrence count. Keys with no recurrence, and every stored key, are unchanged. An identical re-save with no intervening accepted state is deduplicated.
- **FR-036**: The sync pass first enqueues every ended, non-dry-run ledger run that has no sync row for the bound destination, and reports `recovered: N`. The pass is idempotent.
- **FR-037**: A failed export at save time keeps the local run and names `dkify runs sync` as the remedy on stderr.
- **FR-038**: The loopback DK-OS stub converges a feature's state on content-hash change. The contract fixture gains a regenerated, reviewed recurrence interaction, and every existing interaction's keys stay unchanged.
- **FR-039**: An opt-in script records a redacted live exchange against DK-OS staging (accepted / replayed / 409). It refuses unless the configured base is staging. The recording's README row names the date, the observed DK-OS image SHA and the dkify version. An offline test validates the recording.

### Stage 5 — DKOSPLAT-61 (brief §DKOSPLAT-61)

- **FR-040**: One message finalizer strips banned phrases from the trailer block only, using git's trailer-parse semantics. It warns on banned phrases in the body, leaves exactly one configured trailer, and reads only from the attribution rule file.
- **FR-041**: Every commit dkify constructs passes through the finalizer. That covers the central commit path, saved attempts, lane merges, the remote worker, project bootstrap and the mesh git backend.
- **FR-042**: `dkify attribution check [--range R] [--pr-body-file F] [--commit-msg FILE --fix]` exists. It exits 1 on a violation, naming the commit SHA, the line and the rule file. It exits 2 when the base ref is missing.
- **FR-043**: init and upgrade render a manifest-tracked `commit-msg` hook body. They install a shim in the repository's real hooks directory only when no hook manager is present. The shim never blocks a commit when dkify is absent.
- **FR-044**: A tag `ATTRB` runs the range check in CI. It is active in this repo and available but inactive in the scaffold catalog. This repo's CI fetches the base ref before running tags. On `pull_request` the range is `origin/$GITHUB_BASE_REF..HEAD` plus the PR body; on `push` it is `<event.before>..<event.after>`. A range that cannot be resolved (missing base, all-zero `before` on a new branch without a base) exits 2 — never 0.
- **FR-045**: `attribution: none` disables all three layers.
- **FR-046**: The repo-policy detector stops treating co-author requirements as bans, and follows workflow `run:` scripts one level (#438.1, #438.3). The edited-§6 warning prints once and names the real remedy (#438.2).
- **FR-047**: A doctor attribution check reports three conditions: a malformed rule file, an identity line with more than one value, and a hook that is not installed or is shadowed by a hook manager.

### Stage 6 — DKOSPLAT-64 (brief §DKOSPLAT-64)

- **FR-048**: `recover --adopt-file` three-way-merges files under `.dk/specs/*/memory/`. It refuses on overlap and prints the conflict hunks. All other paths keep copy semantics.
- **FR-049**: At task commit, blocker headings that are newly defined and unscoped or duplicate are renumbered by the one allocator and reported. The `/dk-implement` command body tells agents to report blockers through the result payload.
- **FR-050**: The hand-edited-block warning compares a recorded hash of the generated block, not the whole file.
- **FR-051**: Doctor reports DK028 for a symlinked context file whose target carries the full stale block. Nothing writes through the link.
- **FR-052**: The attribution rule file (template and this repo's copy) gains the squash-merge rationale (011 T244 as rewritten by plan V3). The parser output is unchanged, and a test asserts the template parses to the defaults.
- **FR-053**: A doctor rule checks each enforcement claim the rendered block makes (hook wired, doctor check registered, active tags enforceable, configured agents). It reads the claims from the render functions themselves and warns on any that is unbacked. Drift of the block itself stays `upgrade --check`'s job.

### Stage 7 — DKOSPLAT-77 part B, phase 2 (brief §DKOSPLAT-77 Part B, acceptance 7)

- **FR-054**: `dk.run.sync.v3` = v2 + a `feature.stage_status` in `dk.stage-status.v2` form, and `run` is `dk.run.v3` (contract owned by the DKDEVOPS-418 spec). It is sent only to a binding whose recorded capabilities list v3. Every other binding gets v2, byte-identical. The v3 schema is generated from code.
- **FR-055**: The new schema files are added to the frozen-schema pins only after DK-OS pins them. DK-OS's consumer half and its gate stay an explicit unchecked box until DK-OS ships.

### Key Entities

| Entity | Description | Key Attributes |
|---|---|---|
| Stage | One PR-sized unit in `stage-status.md` | number, title, mark, task ids, entry/exit gate, evidence, closure |
| Stage evidence | Proof a stage closed | 40-hex SHA, CI run URL, CI conclusion, recorded-at, source (gh / actions / manual) |
| `dk.stage-status.v2` | Machine-readable stage view | all v1 fields + per-stage closure and optional evidence |
| `dk.run.sync.v3` | Run-sync envelope, negotiated | v2 + v2 stage status in the feature section |
| Plane stage work item | A stage mirrored in Plane | local ref `stage:F/<n>`, parent epic, name, state (never completed-group) |
| Sync row | One queued/accepted/superseded run-sync entry | run id, destination, idempotency key, status, recurrence |
| Attribution rule | `.dk/memory/attribution.md` | identity, trailer, ban list, mode |
| Enforcement claim | A statement in the generated block | claim, artifact that backs it, backed? |

## Success Criteria

- **SC-001**: For each of the five Plane items, the stage's planted violation is quoted failing on `origin/main` (red), and passing after the change. Its positive control passes both before and after.
- **SC-002**: All seven exit-gate lines exist in their owning files, and each probe passes on `main` after merge. The exceptions are the human-held or cross-repo halves (Stage 4 live recording, Stage 7 DK-OS half), which remain explicit unchecked boxes and are not reported as passes.
- **SC-003**: Zero occurrences remain in `templates/` and `src/` of the stage-to-cycle wording, the cycle default and the synthetic delivery cycle.
- **SC-004**: In a dry run against a 3-stage fixture feature, the plan has 3 stage items with correct parents, zero cycles and zero Done-group states.
- **SC-005**: Running `dkify feature verify --strict` on this repo's own specs lists every ✅ stage without evidence as `claimed`. No evidence is backfilled that cannot be proven.
- **SC-006**: The Stage 3 planted violation (old plan on the default branch, none on this branch, code edit) exits 0 on `origin/main` and 1 after. The hook is under 300 ms p95 over 20 runs.
- **SC-007**: A run with feature state X → Y → X converges DK-OS back to X. A run saved under a >5 s lock is recovered and sent exactly once. A committed staging recording shows all three outcomes.
- **SC-008**: Every commit construction site calls the finalizer (today 0 callers). A planted `Co-authored-by: Claude …` is stripped by construction and by the hook, and is rejected by the CI check when the hook was bypassed.
- **SC-009**: After Stage 5 merges, `dkify doctor` on this repo reports zero unbacked context claims. Before Stage 5, exactly one (the attribution claim) is reported.
- **SC-010**: Every pinned schema is byte-identical in every stage, and `dkify upgrade --check` reports no drift at every stage's merge.
- **SC-011**: DKOSPLAT-60 reaches Verifying by 2026-10-01 and DKOSPLAT-61 by 2026-10-09. DKOSPLAT-77 moves only after the last of its three stages merges.

## Assumptions

- **A-001**: Plane exposes a state group (`backlog|unstarted|started|completed|cancelled`) in both Cloud and Community v1.3.1. Where it does not, the Done guard falls back to name candidates, and both paths are tested.
- **A-002**: Hand-seeded Plane stage items (e.g. "dkify S6 …") keep their names and are matched by link, not by title.
- **A-003**: "CI conclusion" is the aggregate of the required checks on the closing SHA as `gh` reports it. When several workflows ran, the one named by `--workflow` is used.
- **A-004**: A plan "for this branch" is any `.dk/plans/*.md` (not README) or `.dk/bugs/*/report.md` that differs from the merge-base or is untracked. `.claude/plans/*`, `todo.md` and `*.plan.md` count only under the same test. `feat/NNN-slug` branches are not mapped to spec `NNN-…` here; that is a follow-up decision for spec 010.
- **A-005**: The recurrence count is the number of accepted rows for (run, destination). It is local and monotone, and a run has exactly one checkout.
- **A-006**: The git version dkify requires supports trailer parsing wherever dkify commits.
- **A-007**: The scaffold CI backstop for attribution is only as real as the scaffold's tag step. Making that step fail closed is DKOSPLAT-50 (due 2026-10-03), a dependency. Until then the ATTRB gate is real in this repo and best-effort in scaffolded projects, and the Stage 5 PR says so.
- **A-008**: GitHub squash-merge synthesizes `Co-authored-by:` from branch authors after dkify exits. The enforcement points are therefore the branch commits and the PR body. Switching the repo's squash message to `PR_BODY` is repository governance; the Stage 5 PR recommends it and does not change it.
- **A-009**: "Append-style memory files" means every `*.md` under `.dk/specs/*/memory/`.
- **A-010**: The dkd distributor's own hardcoded trailer stripper is left unchanged, because the distributor is off by default and being retired. A follow-up issue records it.
- **A-011**: A stage closed before Stage 2 reaches `main` gets its `**Closed by**:` line recorded with `dkify feature evidence` once Stage 2 merges. Its SHA and CI run exist, so the line is proof rather than a guess. Until then `verify` reports it as `claimed`.

## Out of Scope

- Every dk-os, dk-alchemy, dk-roadmap and dk-proof change. Each is named in its stage as a cross-repo dependency. This includes binding dk-os's Plane bindings to DKOSPLAT and the DK-OS v3 consumer change.
- The validator that sets Done (DKOSPLAT-57).
- Moving Plane to a plugin (#441). Creating the weekly cycles.
- Repository governance: squash-merge setting, branch protection and rulesets, org grants.
- Prod run-sync evidence (DKOSPLAT-76, gated on DK-OS #36/#37).
- Making `verify --strict` a required CI step in scaffolded projects. Backfilling historical evidence. A DK-OS evidence UI.
- Enforcement for non-Claude agents (they have no hook surface), and shell writes that bypass Edit/Write.
- 011 Phase 5 T240–T243; `--adopt-patch`; adopting deletions (#380).
- Spec 015 Stage 6 work (T023 `## App commands` and the 015 context/doc tasks).

## Clarifications

### Session 2026-09-28 — 030-dkv3-fortnight — 2026-09-28T09-56-16Z-dk-clarify-c857d0406070

Mode: `dkify auto`. Every answer below is an **autonomous assumption** (the recommended option), not a user answer.

- **Q1**: When a ✅ stage's derived closure is `unverifiable` or `contradicted`, is it still "closed" for existing consumers (`implement --stage`, swarm, the MCP stage tool, v1 `state`)? FR-024 said "verified or claimed", but v1 derives `state: closed` and exit-gate `met` from the ✅ mark, so that reading would change v1 output and re-open stages in a shallow clone.
  - Options: (A) closed = marked ✅; closure is additive and `verify --strict` is the gate. (B) closed = verified or claimed; unverifiable/contradicted stages re-open. (C) closed = verified only.
  - **Answer**: A. Source: autonomous assumption. Rationale: the only option compatible with FR-024's byte-for-byte v1 guarantee; B and C make a missing `git fetch` re-run merged work. Tradeoff: a contradicted stage stays closed to schedulers until strict verify fails it. Updated: US-6, FR-024.
- **Q2**: What does `dkify feature evidence` do when the stage already has a `**Closed by**:` line?
  - Options: (A) one line per stage — same evidence is a no-op, different evidence replaces it and prints the old line. (B) append; the last line wins. (C) refuse without `--force`.
  - **Answer**: A. Source: autonomous assumption. Rationale: keeps "exactly one line" (US-5) and idempotent re-runs; git history keeps the replaced line. Tradeoff: no in-file history of earlier evidence. Updated: FR-021.
- **Q3**: What closure does a stage have when it carries evidence but no ✅?
  - Options: (A) `open`, with the evidence still reported in v2. (B) `verified`/`contradicted` from the evidence alone.
  - **Answer**: A. Source: autonomous assumption. Rationale: US-6 makes ✅ the claim being checked; evidence without a claim proves nothing is closed. Updated: FR-022.
- **Q4**: With `DK_TASK_ID` set, what does the plan gate do when the task declares no outputs (FR-031)?
  - Options: (A) no out-of-scope warning, one stderr note that the task declares none; the plan rule still applies. (B) warn on every edit. (C) block.
  - **Answer**: A. Source: autonomous assumption. Rationale: the warning is advisory and has nothing to compare against; B is noise, C adds a block the spec never asked for. The note keeps it loud (FR-004). Updated: FR-031.
- **Q5**: Which commit range does the `ATTRB` CI tag check on events other than `pull_request`?
  - Options: (A) `pull_request`: `origin/$GITHUB_BASE_REF..HEAD` + PR body; `push`: `before..after`; unresolvable range exits 2. (B) run only on `pull_request`, skip elsewhere. (C) always check `origin/main..HEAD`.
  - **Answer**: A. Source: autonomous assumption. Rationale: B passes by seeing nothing on push (FR-004 defect, L033); C is empty on a push to main. Updated: FR-044.

## References

- Brief: `briefs/00-dkv3-dkify.md` (it consolidates the six per-item briefs from the `dkv3/philipp-briefs` branch, which are not carried into `main`).
- Owning specs: `.dk/specs/010-runtime-split`, `.dk/specs/011-identity-and-attribution`. Stage machinery precedent: `.dk/specs/015-app-harness/stage-status.md`.
- Plans: `.dk/plans/2026-09-28-480-dkos-run-sync.md`. Stages 1 and 2 create the DKOSPLAT-60 and DKOSPLAT-77b addendum plans.
- Issues: #483, #484, #438, #462, #461, #430, #441, #488. Plane: DKOSPLAT-50, -57, -60, -61, -64, -75, -76, -77.
- Lessons cited: L014 (vacuous post-merge gate), L025 (run the new gate on your own branch), L033 (skip that renders green), L034 (numbering collisions), L036 (prove a rule file by running its consumer), L038 (scaffold tests in CI).
