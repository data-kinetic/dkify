# Feature: Repo-local App Harness (dkify 3.1)

**Feature**: 015-app-harness · **Issue**: data-kinetic/dkify#439 · **Release**: 3.1
**Status**: specified, not implemented · **Pilot consumer**: dk-data `dataset` harness (dk-data#371)

## Summary

An application repository can declare its own agent tooling, such as skills, a CLI, rules and gates, under `harness/<name>/harness.yaml`. dkify renders those skills to every configured agent as `<name>-<verb>` commands, tracks the renders the same way it tracks core commands, and verifies them in the app's CI. dkify never writes into the harness itself. App teams build app-specific skills in the app, and dkify supplies the rendering, provenance, upgrade safety and verification. Until now those only existed for dkify's own commands.

## Background and vocabulary

- **Harness**: agent tooling for an app or a line of work, declared by `harness.yaml`. This feature covers only the **repo-local** kind. Its source lives in `harness/<name>/` of the app repo, and the manifest owner is `app:<name>`. Marketplace harnesses (owner `harness:<name>`) and plugins are later releases. Vocabulary comes from spec 013 amendment A003 and decision D027 (2026-09-27).
- **Command ID**: an app command is named `<name>-<verb>`, for example `dataset-onboard`. The same dashed string is stored in the manifest and the ledger, shown in reports and context, and typed by the user (`/dataset-onboard`, or `$dataset-onboard` in codex). No dotted command ID exists anywhere (owner ruling, 2026-09-27; amendment A001). Core commands are `dk-*` and keep their current rules.
- **Command registry**: the one table that says which owner a command ID belongs to. `dk-*` is core only. `<name>-<verb>` is an app command only when `<name>` is a registered `app:<name>` owner. Resolution is by registry lookup, never by the shape of the string (FR-009, FR-031).
- **DK-OS**: the control plane. DK-OS v3 supersedes Carbon (owner ruling, 2026-09-27; amendment A002). This feature has no control-plane integration: the DK-OS handoff for app runs is deferred until after spec 016.
- **Render**: one agent's copy of one command, written where that agent loads commands from.
- **Agents**: claude, codex and goose. These are the only agent targets in 3.x; gemini, qwen, cursor and opencode were retired in 3.0.0rc2.

## User Scenarios & Testing

### US-1: Render an app harness to every agent (P1)

**As an** app team maintaining a dkify project, **I want** the skills I author once under `harness/<name>/skills/` to become commands in every agent the project configures, **so that** agents in my repo can run app-specific workflows without anyone hand-copying skill files per agent.

**Acceptance Scenarios:**

```gherkin
Given a dkify project configured for claude, codex and goose
  And harness/dataset/harness.yaml declares skills onboard, status, doctor and retire
When the user runs `dkify upgrade`
Then each of the four skills is rendered once per agent (12 renders) as the command dataset-<verb>
  And every render is recorded in the manifest with owner "app:dataset", its repo-relative source path and the source's hash
  And no file under harness/ is created, modified or deleted

Given the same project immediately after that upgrade
When the user runs `dkify upgrade` again
Then no file changes
  And `dkify upgrade --check` exits 0

Given a project with no harness/ directory
When the user runs `dkify init`, `dkify upgrade` or `dkify upgrade --check`
Then output, written files and manifest are identical to the behaviour without this feature
```

**Edge Cases:**
- A SKILL.md frontmatter carries keys beyond `description`. They are dropped from every render.
- A skill directory contains sibling files, such as scripts or examples. They are not rendered.
- The project configures only one agent. Only that agent's renders are produced.
- A harness has no `cli` block. It is skills-only, renders normally, and verify reports the CLI check as not applicable.

### US-2: Detect a stale render in CI (P1)

**As an** app maintainer reviewing a PR, **I want** an edited SKILL.md without regenerated renders to fail the check, **so that** the source and its renders are always committed together, as with generated code.

**Acceptance Scenarios:**

```gherkin
Given a project whose harness renders are up to date
When a contributor edits harness/dataset/skills/onboard/SKILL.md and does not run `dkify upgrade`
Then `dkify upgrade --check` exits non-zero
  And it names exactly the three dataset-onboard renders as stale
  And it writes nothing

Given the same edit
When the contributor runs `dkify upgrade`
Then the three renders are rewritten and `dkify upgrade --check` exits 0
```

**Edge Cases:**
- A render was hand-edited in place (disk ≠ recorded hash). Upgrade reports it as locally modified and keeps it; it is never silently overwritten.
- Only harness.yaml metadata that does not affect renders changes (for example `version`). No render is reported stale.

### US-3: Verify a harness in the app's CI (P1)

**As an** app maintainer, **I want** one command that proves the harness and its renders are coherent, **so that** I can add it to my existing required CI job without changing any ruleset.

**Acceptance Scenarios:**

```gherkin
Given a valid, up-to-date dataset harness whose CLI implements --describe --json
When CI runs `dkify harness verify dataset`
Then it checks: harness.yaml validity, the running dkify against requires.dkify, every app:dataset render (disk == recorded hash == fresh render of the source, per agent), every CLI command a skill names against the CLI's --describe listing, and the absence of any CI-skip token in every render
  And it exits 0 and writes nothing

Given a skill body that invokes a CLI command the CLI's --describe listing does not contain
When CI runs `dkify harness verify dataset`
Then it exits non-zero and names the skill and the missing command

Given no harness name
When CI runs `dkify harness verify`
Then every harness in the repo is verified, and so is every app: owner in the manifest whose harness no longer exists
```

**Edge Cases:**
- The named harness does not exist. It is a usage error with a distinct exit code, not a verification failure.
- The CLI cannot be started or returns malformed describe output. The verification fails, reporting the CLI's exit code and the first part of its error output.
- A render contains `[skip ci]` in any letter case. The verification fails and names the file and the token.

### US-4: Remove a skill or a whole harness safely (P2)

**As an** app maintainer, **I want** removed skills and removed harnesses to disappear from agent surfaces without losing anyone's local edits, **so that** agents never offer commands that no longer exist and hand edits are never destroyed.

**Acceptance Scenarios:**

```gherkin
Given dataset-retire was rendered and later removed from harness.yaml
When the user runs `dkify upgrade`
Then pristine dataset-retire renders are deleted and their manifest rows removed
  And an edited dataset-retire render is kept and reported

Given harness/dataset/harness.yaml has been deleted
When the user runs `dkify upgrade`
Then every pristine app:dataset render is deleted and its row removed
  And every edited app:dataset render is kept, reported, and its row retained

Given harness/dataset/harness.yaml exists but is invalid
When the user runs `dkify upgrade` or `dkify upgrade --check`
Then the command exits non-zero with the validation errors
  And no render of any owner is written, pruned or re-recorded
```

**Edge Cases:**
- `upgrade --check` after a harness was deleted reports the would-be prunes and exits non-zero without writing.
- A core-only or pack-only upgrade invocation (for example `--packs`) still includes app harness plans, so an app owner is never mistaken for an omitted one.

### US-5: Keep command namespaces unambiguous (P2)

**As a** dkify maintainer, **I want** harness names and command IDs that can never collide with core commands, other harnesses, or reserved plugin names, **so that** an app harness can never shadow or overwrite another owner's command.

**Acceptance Scenarios:**

```gherkin
Given a harness named "dk", or a name starting with "dk-"
When any render-producing command runs
Then it refuses before writing, naming the reserved namespace

Given a harness named after a core command's verb, such as "plan" or "specify"
When any render-producing command runs
Then it refuses before writing, because the bare alias "plan" must keep meaning dk-plan

Given a harness whose command ID equals a core command's bare alias, such as harness "release" with verb "notes" against a core dk-release-notes (no core verb contains a hyphen today; the rule keeps a future one unambiguous)
When any render-producing command runs
Then it refuses before writing and names both owners

Given a harness whose rendered command path equals a file owned by core, a pack or another harness
When any render-producing command runs
Then it refuses before writing and names both owners

Given a harness named "plane"
When any render-producing command runs
Then it refuses because the name is reserved for a plugin
```

**Edge Cases:**
- The harness directory name and the `name` field disagree. The harness is invalid.
- A verb or name outside the allowed grammar, such as upper case, a dot, a leading digit, a trailing hyphen, `--`, or a command ID longer than 64 characters. The harness is invalid.
- Two harnesses whose IDs coincide, such as `data` with verb `set-onboard` and `data-set` with verb `onboard` (both `data-set-onboard`). The run is refused and both owners are named.

### US-6: Enforce the dkify version a harness requires (P2)

**As an** app maintainer, **I want** my harness to state the dkify range it works with, and to have that range enforced, **so that** an older or newer dkify cannot silently render it wrongly.

**Acceptance Scenarios:**

```gherkin
Given requires.dkify is ">=3.1,<4" and the running dkify is 3.0.2
When the user runs `dkify upgrade`, `dkify upgrade --check` or `dkify harness verify`
Then it exits non-zero, naming the harness, its range and the running version
  And nothing is written, pruned or re-recorded
```

### US-7: Record app command runs in the local ledger (P2)

**As an** operator, **I want** runs of app commands recorded in the local run ledger just like core commands, **so that** run history, results and reports cover app work, while nothing reaches a hosted contract that cannot represent it.

An app run enters the ledger the way a core run does: through dkify's one local invocation path (`runtime.invoke`), which every dkify orchestrator uses. That path resolves the command through the registry and records the resolved ID (FR-035).

**Acceptance Scenarios:**

```gherkin
Given a run of dataset-onboard
When it finishes
Then the local ledger stores command "dataset-onboard" verbatim (never rewritten to a dk- form)
  And its result report carries the same command ID
  And listing and filtering runs by "dataset-onboard" returns it without error

Given a ledger containing app command runs
When runs are synced under dk.run.sync.v1 or v2
Then those runs are withheld with the named refusal app-command-local-only, and the sync output states how many and why
  And core runs sync unchanged

Given an app command ID
When hosted dispatch is requested
Then it is refused locally, before any network call, with the named refusal app-command-local-only

Given a ledger holding a historical run recorded as "cap.setup" before the 3.1 migration
When runs are listed or filtered by "cap.setup" or by "cap-setup"
Then both queries return that run, and its stored ID is still "cap.setup"
```

**Edge Cases:**
- An app command ID read from config, tags or routing input is neither rewritten by config migration nor raised on. Routing treats it as unknown and uses the default route.
- A stored ID whose owner is no longer registered, such as a run of a deleted harness, is read and listed verbatim, never raised on.

### US-8: Put harness rules and commands into agent context (P3)

**As an** agent working in the app repo, **I want** the project's context file to list the harness commands and point at the harness rules, **so that** I discover and follow them without per-agent rule files.

**Acceptance Scenarios:**

```gherkin
Given harness dataset declares rules: RULES.md
When the user runs `dkify upgrade`
Then the generated context block in AGENTS.md lists every dataset-<verb> command with its description
  And it links harness/dataset/RULES.md by repo-relative path without copying its content
  And no per-agent rules file is created
```

### US-9: Signal the pack deprecation (P3)

**As a** user still installing packs, **I want** `dkify pack add` to keep working and tell me packs are deprecated, **so that** I can plan a move to harnesses without breaking today.

**Acceptance Scenarios:**

```gherkin
When the user runs `dkify pack add <slug>`
Then the pack installs exactly as before and the exit code is unchanged
  And stderr contains "packs are deprecated" with the 4.0 removal note
```

### US-10: Migrate dotted pack command IDs to dashes (P2)

**As a** user with a pack installed before 3.1, **I want** `dkify upgrade` to move my pack's dotted commands (for example `cap.setup`) to the dashed form (`cap-setup`), **so that** every command in the project follows one naming rule and no dotted ID remains, without losing my edits.

**Acceptance Scenarios:**

```gherkin
Given a project scaffolded by 3.0.0rc1 with the cap pack installed by 3.0.0rc2, whose renders include .claude/skills/cap.setup/SKILL.md
When the user runs `dkify upgrade --check`
Then it exits non-zero, names every dotted pack render it would rename, and writes nothing

Given the same project
When the user runs `dkify upgrade`
Then every pristine dotted render is removed and its dashed render (.claude/skills/cap-setup/SKILL.md and the codex and goose equivalents) is written and recorded
  And every edited dotted render is kept, reported, and keeps its row, while the dashed render is still written
  And config references to cap.setup are rewritten to cap-setup and reported
  And a second `dkify upgrade` changes nothing and `dkify upgrade --check` exits 0
```

**Edge Cases:**
- A bare `dkify upgrade`, with no `--packs`, still migrates installed packs. The rename is decided per manifest row, not by the pack plan, so the "omitted pack plan is not a removal plan" rule is not weakened.
- Historical ledger records keep their stored dotted IDs (US-7).

## Requirements

### Functional Requirements

**Declaration and schema**

- **FR-001**: dkify MUST publish a schema `dk.app-harness.v1` in `schemas/`. Required fields are `name`, `version` (semver), `requires.dkify` (a version range) and `skills[]`, where each skill has a `verb` and a `source`. Optional fields are `requires.plugins`, `cli.command` (an argv list) with `cli.contract` (constant `dk.app-harness-cli.v1`), `rules` and `gates`. The fields `lane` (per skill) and `worktree_setup` are optional and **reserved**: they are accepted and ignored until #431 and #424 land. `requires.plugins` is accepted and not resolved in 3.1. Any other unknown key is a validation error.
- **FR-002**: dkify MUST publish a contract `dk.app-harness-cli.v1` that the harness CLI implements:
  - `--describe --json` prints a JSON document on stdout that lists the CLI's commands. A command may be multi-word, such as `catalog lint`. The document is an object with `contract` (constant `dk.app-harness-cli.v1`) and `commands`, an array of objects, each with a required `name` (space-separated words, each matching `[a-z][a-z0-9-]*`) and an optional `description`. Other keys, at either level, are allowed and ignored. dkify publishes this shape as `schemas/dk.app-harness-cli.v1.json` (Clarification Q3).
  - Exit code `0` means success, `1` means the operation failed, `2` means usage error, and `3` means an unmet precondition or environment problem.
- **FR-003**: A harness is exactly one direct subdirectory of `harness/` at the repository root that contains `harness.yaml`. A subdirectory without `harness.yaml` is not a harness. The `name` field MUST equal the directory name.
- **FR-004**: Every `source`, and `rules` if present, MUST resolve to an existing file inside that harness's directory. A path that is absolute, contains `..`, or reaches outside the directory through a symlink makes the harness invalid.
- **FR-005**: Each skill source MUST carry a non-empty `description` in its own frontmatter. A missing or empty description makes the harness invalid.

**Naming and collisions**

- **FR-006**: Harness names and verbs MUST match `[a-z][a-z0-9]*(-[a-z0-9]+)*`, which admits no trailing hyphen and no `--`. The command ID is `<name>-<verb>` and MUST be at most 64 characters. No verb may repeat within a harness.
- **FR-007**: dkify MUST refuse, before any write, a harness whose name is `dk`, starts with `dk-`, equals the verb of any core command (the `<verb>` of any `dk-<verb>` in the catalog, such as `plan` or `specify`), or is reserved for a plugin. The reserved plugin names in 3.1 are `plane`, `hubspot`, `google`, `slack` and `plaid`.
- **FR-008**: dkify MUST refuse, before any write, a harness whose command ID or any rendered path equals one owned by core, by any installed pack, or by another harness, or whose command ID equals the bare alias of a core command (the `<verb>` of a `dk-<verb>`). Two harnesses whose IDs coincide (`data` + `set-onboard` against `data-set` + `onboard`) collide. The refusal names both owners. "Owned" means recorded in the manifest or planned in the same run. A file at a render path that no owner records is not a collision: it is classified `untracked`, as a core file would be. It is kept and reported, it is counted as drift by `upgrade --check`, and only `--force` replaces it, after backing it up (Clarification Q2).
- **FR-009**: Command IDs MUST be resolved by registry lookup, never by string shape (FR-031). `dk-*` belongs to core only. A `<name>-<verb>` ID is an app command only when `<name>` is a registered `app:<name>` owner and `<verb>` is one of its verbs. App command IDs MUST never pass through `normalize_command`, and MUST never be rewritten into a `dk-` form anywhere they are stored or displayed. `normalize_command` keeps its legacy dot-to-dash and bare-verb rewrites for the `dk` namespace only.

**Rendering and ownership**

- **FR-010**: `init`, `upgrade` and `upgrade --check` MUST always include every discovered harness, whatever pack selection flags are given. Rendering each skill once per configured agent produces the command `<name>-<verb>` in that agent's usual command location and format:
  - claude and codex receive `<dir>/<name>-<verb>/SKILL.md`, whose frontmatter contains only `name` (the command ID) and `description`;
  - goose receives `.goose/recipes/<name>-<verb>.yaml`, a recipe that carries the description and the body.
- **FR-011**: A render MUST contain only the SKILL.md body plus that agent's frontmatter. The description comes from the SKILL.md frontmatter; all other frontmatter keys are dropped. Sibling files of SKILL.md are never rendered. Renders are produced by each agent integration's existing `render_command(command_id, description, body)`, as pack commands are today. In the goose recipe, `$ARGUMENTS` in the body maps to the recipe's `arguments` parameter exactly as for core commands, and every other `{` and `}` in the body is escaped, so Jinja-looking text in a SKILL.md (for example `{{ table }}` or `{% raw %}`) reaches the agent byte-for-byte instead of being evaluated as a template. The dk result-reporting block is appended as for core commands, so a headless goose run of an app command reports like a core run.
- **FR-012**: App skills MUST render through the same command-body resolution path as core commands. It gains an app source, and the SKILL.md in the repository is the only input. There is no override layer for app commands. An override file named for an app command (`.dk/overrides/commands/<name>-<verb>.md`) is ignored, and `init`, `upgrade` and `upgrade --check` each print a warning naming it.
- **FR-013**: Every render MUST be recorded in the manifest with:
  - owner `app:<name>`;
  - the repo-relative source path, such as `harness/dataset/skills/onboard/SKILL.md`;
  - `source_sha256`, the hash of the source file's bytes;
  - the rendered-content hash.
- **FR-014**: dkify MUST never create, modify or delete any path under `harness/`, in any command.
- **FR-015**: Rendering MUST never run the harness CLI or import app code.
- **FR-016**: Rendering MUST be deterministic. The same source, harness name, verb, agent and dkify version always yield byte-identical renders. A second consecutive `upgrade` MUST change nothing.
- **FR-017**: `upgrade --check` MUST exit non-zero and name each affected render when a render is stale, missing, orphaned or would be pruned. It writes nothing.

**Removal and blocking**

- **FR-018**: When a skill leaves `harness.yaml`, `upgrade` MUST remove its pristine renders and manifest rows. Edited renders are reported, kept, and keep their rows.
- **FR-019**: When a harness's `harness.yaml` no longer exists, `upgrade` MUST treat that owner as planned-with-no-files: every pristine `app:<name>` render is pruned, every edited one is reported and kept, and removal is decided by owner alone. This is the only case in which an owner absent from the plan is reconciled; pack owners keep today's rule (an omitted pack plan is not a removal plan).
- **FR-020**: If any harness is invalid (schema, paths, description, naming, collision) or its `requires.dkify` range is unsatisfied, then `init`, `upgrade` and `upgrade --check` MUST each exit non-zero with every error before any write. No file of any owner is written, pruned or re-recorded in that run.

**Version requirement**

- **FR-021**: `requires.dkify` MUST be evaluated against the running dkify version at render time (FR-020) and at verify time (FR-024), using standard version-specifier semantics. A pre-release matches only a range that admits it, so `3.1.0rc1` does not satisfy `>=3.1`.

**Context**

- **FR-022**: The generated context block MUST list every app command (ID and description), sorted by harness then verb. The ID is the invocation: `/<name>-<verb>` in claude and goose, `$<name>-<verb>` in codex. For each harness that declares `rules`, the block MUST link that file by repo-relative path without copying its content. AGENTS.md is canonical. Agent context files that carry the block receive it through the existing mechanism, and no per-agent rules file is created.

**Verify**

- **FR-023**: `dkify harness verify [name]` MUST be a new CLI group and command. Without a name it verifies every discovered harness, plus every `app:` owner in the manifest whose harness no longer exists. It writes nothing.
- **FR-024**: Verify MUST check, per harness, and report every failing check rather than stopping at the first:
  - (a) schema validity and FR-003 to FR-008;
  - (b) the `requires.dkify` range;
  - (c) for every `app:<name>` row and every expected render, that the file on disk, the recorded hash and a fresh render of the current source are equal. Verify uses the same classifier as `upgrade --check`, scoped to that owner, but is stricter: only `up-to-date` passes. `local` (a hand-edited render), `converged` (a row not yet re-recorded), `conflict`, `untracked`, a missing render and a would-be prune all fail. `upgrade --check` keeps core semantics for app renders, so `local` alone does not make it exit non-zero (Clarification Q1);
  - (d) when `cli` is declared, that every CLI command a skill names appears in the CLI's `--describe --json` output. A skill names a command when its body contains the declared `cli.command` invocation followed by that command's words. Matching is token-based over the whole body, including code blocks: an invocation is the `cli.command` argv as consecutive whitespace-separated tokens. The word run is the tokens that follow it and match `[a-z][a-z0-9-]*`, stopping at the first token that does not. The named command is the longest described command that is a prefix of the word run. An invocation with an empty word run, such as `… --help`, names nothing. A non-empty word run that no described command prefixes fails, and the failure names the skill and the word run (Clarification Q4);
  - (e) that no render contains a CI-skip token.
- **FR-025**: The CI-skip token set MUST be defined once and matched case-insensitively: `[skip ci]`, `[ci skip]`, `[no ci]`, `[skip actions]`, `[actions skip]`, `***NO_CI***`, and a line of the form `skip-checks: true`.
- **FR-026**: Verify exit codes MUST be `0` when every check passes, `1` when any check fails, and `2` when verify cannot run: an unknown harness name, no dkify project, or a manifest that is corrupt or was written by a newer dkify.
- **FR-027**: Verify MUST run the harness CLI only as a subprocess in the app's own environment, with its working directory at the repository root. It MUST never use dkify's own interpreter environment for it and MUST never import it. A CLI that cannot start, exits non-zero from `--describe`, or prints output that does not match the contract fails check (d), reporting its exit code and the start of its stderr. The `--describe --json` call runs with stdin closed and a fixed 60-second timeout. On timeout the process is killed and check (d) fails with a timeout message. The timeout is not configurable in 3.1 (Clarification Q5).

**Run ledger and wire contracts**

- **FR-028**: The local run ledger and the local command result report MUST accept app command IDs verbatim. Every ledger reader, including listing, filtering, reports, pipeline lookups, routing, tags and config migration, MUST tolerate an app command ID, and any stored ID whose owner is no longer registered, without raising, and MUST NOT rewrite it. Historical records keep the IDs they were stored with. A query by a migrated pack command matches both its legacy dotted ID and its dashed ID (FR-034).
- **FR-029**: The frozen contracts `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2` and `dk.routing.v1` MUST remain byte-identical.
  - App command runs are withheld from `dk.run.sync.v1` and `dk.run.sync.v2` sync and from telemetry export, under the named refusal `app-command-local-only`. Sync output reports how many runs were withheld and why, and nothing is dropped silently.
  - Hosted dispatch refuses app command IDs locally, before any network call, under the same named refusal.
  - App runs stay local. The DK-OS handoff that would carry them off the machine is deferred until after spec 016 (A002). This feature designs no control-plane integration and no new wire schema.

**Packs**

- **FR-030**: `dkify pack add` MUST keep its current behaviour and exit codes, and additionally print to stderr a warning containing "packs are deprecated" that names the 4.0 removal.

**Command registry**

- **FR-031**: dkify MUST have one command registry, built read-only from the core catalog, the installed packs and the valid discovered harnesses. Each entry is an owner (`core`, `pack:<slug>`, `app:<name>`) with its namespace and its command IDs. The owner kinds are an open set: spec 016 adds `plugin:<name>` (and 3.4 `harness:<name>`) by registering entries, without changing resolution. `command_id(value, registry)` resolves in this order: (1) a value starting `dk-` or `dk.`, or a bare core verb, is core and goes through `normalize_command`; (2) an exact registered non-core ID is returned verbatim; (3) a legacy dotted ID of a registered pack command (`<slug>.<cmd>`) resolves to its dashed ID; (4) anything else is unknown. Writers (invocation, dispatch) refuse an unknown ID. Readers (ledger, listing, reports) keep an unknown stored ID verbatim.
- **FR-032**: Namespaces MUST be disjoint by construction: `dk` is core only; no harness, pack or plugin name may be `dk`, start with `dk-`, or equal a core verb; no registered ID may equal a core bare alias; and no two owners may register the same ID (FR-007, FR-008).

**Pack command ID migration**

- **FR-033**: Pack command IDs MUST be dashed (`<slug>-<cmd>`, for example `cap-setup`) in the wheel's pack templates, in the pack manifest validator, and in every render. The pack validator rejects a dotted command name with a hint naming the dashed form. `dk.pack.v1` keeps its version: `name` is a free string there, and only its description text changes.
- **FR-034**: `dkify upgrade` MUST migrate an installed pack's dotted renders, per manifest row and whatever `--packs` says: a pristine dotted render is removed with its row, and its dashed render is written and recorded; an edited dotted render is kept, reported, and keeps its row, and the dashed render is still written. `upgrade --check` reports every rename it would make, exits non-zero while any is pending, and writes nothing. Typed config references (`CommandId` fields: `.dk/pipelines/auto.yaml` phases and `profile_overrides`) to a dotted pack ID are rewritten to the dashed ID through `config/yaml_write.py` and reported. Tag `applies_to` scopes are free strings and are not rewritten; they match through the registry's pack aliases. Ledger records are never rewritten.

**Invocation**

- **FR-035**: dkify's local invocation path (`runtime.invoke`) MUST accept a registered app command: it resolves the ID through the registry, reads the body through the app source (FR-012), skips profile admission (an app command is active whenever its harness is valid), and records the run in the ledger under the resolved ID. An unregistered ID is refused before any agent starts.

### Key Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| App harness | App-owned tooling declared at `harness/<name>/harness.yaml` | name, version, requires (dkify, plugins), cli (command, contract), skills, rules, gates; reserved: lane, worktree_setup |
| Skill | One verb of a harness, authored once as SKILL.md | verb, source path, description (from its own frontmatter), body |
| App command | The invocable unit an agent sees | command ID `<name>-<verb>` (also its invocation), one render per configured agent |
| Command registry | Which owner a command ID belongs to | owners `core`, `pack:<slug>`, `app:<name>` (016 adds `plugin:<name>`), each with its namespace and IDs |
| Render | One agent's copy of one app command | path, agent, content hash |
| Manifest row | dkify's provenance record for a render | path, owner `app:<name>`, source (repo-relative), `source_sha256`, rendered hash, dkify version |
| Harness CLI | The app's own executable, reached only by subprocess | argv, `dk.app-harness-cli.v1` describe output, exit codes 0/1/2/3 |
| Run record | A local ledger entry for a command run | command (a core `dk-*` ID, an app or pack `<name>-<verb>` ID, or a historical ID stored verbatim), outcome |

## Success Criteria

- **SC-001**: Given the pilot dataset harness (4 skills) and 3 configured agents, one `dkify upgrade` produces exactly 12 app renders and 12 `app:dataset` manifest rows, each with a non-empty `source_sha256`, and changes 0 bytes under `harness/`.
- **SC-002**: A second consecutive `dkify upgrade` changes 0 files, and `dkify upgrade --check` exits 0.
- **SC-003**: Editing one SKILL.md makes `dkify upgrade --check` exit non-zero and name exactly that skill's 3 renders.
- **SC-004**: Deleting a harness prunes 100% of its pristine renders and keeps and reports 100% of its edited renders. An invalid harness changes 0 files of any owner.
- **SC-005**: Every collision and reserved-name case in US-5 is refused before any write, verified by one test per case.
- **SC-006**: For a project with no `harness/` directory, init, upgrade and check output and the manifest are byte-identical to 3.0.0rc2 behaviour, verified against existing goldens.
- **SC-007**: The four frozen schema files are byte-identical to their 3.0.0rc2 content.
- **SC-008**: dk-data adds `dkify harness verify` to its existing `unit` CI job with no ruleset change, and the job passes on a clean dataset harness.
- **SC-009**: A run of an app command appears in `dkify runs` listing and filter output with its verbatim ID, and 0 errors are raised by any ledger reader.
- **SC-010**: On the 3.0.0rc1 fixture with a pack installed by 3.0.0rc2, one `dkify upgrade` leaves 0 of the pristine dotted pack renders, keeps and reports 100% of the edited ones, and a following `upgrade --check` exits 0. After the migration, no command ID in the manifest, the renders or the context block contains a dot, apart from edited dotted renders that were kept.

## Assumptions

- Harness discovery is by filesystem convention (`harness/` at the repository root). No `.dk/config.yaml` key is added, so the version pin and the "upgrade is the only pin mover" rule are unaffected.
- `upgrade --check` stays pure, as it is today. Only `upgrade` and `init` write renders, and verify writes nothing.
- Command IDs are dashed everywhere (owner ruling, 2026-09-27). The dashed form is valid under the Agent Skills standard and invocable in claude, codex and goose (research R1), so the ID and the invocation are the same string.
- The rendered-content format for each agent follows that agent's existing core-command renderer. This spec fixes only which frontmatter is kept.
- `source_sha256` hashes the whole SKILL.md file, including frontmatter, so any source change is detectable without re-rendering.
- Blocking the whole run on any invalid harness (FR-020) is preferred to partial rendering. It is the simplest rule that can never prune on bad input, and it matches "invalid → block, do not prune" in #439.
- `requires.plugins` is schema-validated only. Resolution, `.dk/dkify.lock`, marketplaces, owner `harness:<name>`, visibility, `harness add/update/eject`, the `harnesses.py` rename, `.claude-plugin/marketplace.json` and retiring dk-data's stale `dk.*` directories are spec 016 and later (reference: `.dk/plans/2026-09-27-plugin-harness-split.md`).
- The harness CLI's environment is the app's responsibility. dkify supplies no interpreter for it, so NFR-002 as amended by A003 holds.
- The reserved plugin names are the plugins named in the accepted split plan (2026-09-27). `grafana` is only a candidate and is not reserved.
- The control plane is DK-OS v3, which supersedes Carbon. No DK-OS integration is designed here; the handoff is deferred until after spec 016 (A002).
- Constraints carried from prior features and checked again for this one:
  - "An omitted pack plan is not a removal plan" (lessons, 2026-09-12). FR-019 is the one explicit exception, limited to `app:` owners.
  - "Generated markers do not authorize deleting local edits" (2026-09-26). Removal is hash-gated per render.
  - "Golden capture needs behavioral gates" (2026-09-26). SC-006 requires CHECK exit 0 before goldens are compared.

## Clarifications

*`/dk-clarify` records this feature's current sessions here. Link source features as references; never copy their Q&A as this feature's answers.*

### Session 2026-09-27 — 015-app-harness — 2026-09-28T02-38-04Z-dk-clarify-c857d07c8580

Mode: autonomous (`dkify_mode: auto`). Every answer below is an **autonomous assumption**, not a user answer, and each can be reversed during planning.

- **Q1: How does verify's check (c) treat a render that `upgrade --check` accepts, such as a hand-edited one (`local`)?** The spec asked for "the same classification" and also for disk == recorded == fresh. `refresh.classify` does not count `local` as drift.
  - Options: (A) verify is strict and passes only `up-to-date`, while `upgrade --check` keeps core semantics; (B) verify mirrors `upgrade --check` exactly, so `local` passes; (C) `upgrade --check` also becomes strict for `app:` owners.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: verify exists to prove that a render equals its SKILL.md, and a `local` render does not. Option C would fork core's classifier semantics by owner. Option B would let CI pass while an agent runs content that no reviewer saw in SKILL.md.
  - Tradeoff: an app team that edits a render by hand passes `upgrade --check` but fails verify.
  - Updated: FR-024(c).
- **Q2: What happens when a file that no manifest owner records already exists at a render path?** An example is a hand-made `.claude/skills/dataset-onboard/SKILL.md`.
  - Options: (A) classify it `untracked` as core does (kept, reported, counted as drift, replaced only by `--force` with a backup); (B) refuse it as an FR-008 collision and block the run; (C) adopt it silently.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: this reuses the existing refresh table, and a file with no owner has no second owner to name. Option B would block the pilot on its own hand-made files. Option C would relabel user bytes as dkify's, which `refresh.py` forbids.
  - Updated: FR-008.
- **Q3: What exact shape must `--describe --json` output have?**
  - Options: (A) an object `{contract, commands:[{name, description?}]}` with unknown keys allowed, published as `schemas/dk.app-harness-cli.v1.json`; (B) a bare JSON array of command-name strings; (C) the shape left to each CLI, with a heuristic parse.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: the `contract` field self-identifies the output, and the object can gain fields without a version bump. A published schema gives dk-data#371 a concrete target.
  - Updated: FR-002.
- **Q4: How does verify decide which CLI command a skill body names, given multi-word commands, positional arguments and flags?**
  - Options: (A) token match of the `cli.command` argv anywhere in the body, then the longest described command that prefixes the following word run; (B) only fenced code blocks, each line parsed with shlex; (C) exact match of the whole remainder of the line.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: longest-prefix matching handles `catalog lint <dataset>` and nested commands without knowing the arity of positional arguments. Scanning the whole body catches inline prose invocations that agents also follow.
  - Tradeoff: a lowercase positional argument after an unknown command appears in the reported word run. That is acceptable, because the report is diagnostic only.
  - Updated: FR-024(d).
- **Q5: Does verify bound the harness CLI's `--describe` call?**
  - Options: (A) a fixed 60-second timeout with stdin closed, where a timeout fails check (d); (B) no timeout, relying on the CI job's limit; (C) a timeout configurable in `harness.yaml`.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: a hung CLI must not hang a required CI job. 60 seconds allows a cold `uv run` environment sync. Option C would add a schema field, which is a new requirement.
  - Updated: FR-027.

### Owner rulings — 2026-09-27

These are owner decisions, not autonomous assumptions. They supersede anything above that disagrees.

- **Dash IDs everywhere.** Command IDs are `<name>-<verb>` wherever stored or shown, with no dotted ID anywhere. Resolution is by registry, not string shape. Existing dotted pack IDs migrate through `dkify upgrade`. Updated: US-1, US-2, US-4, US-5, US-7, US-8, US-10 (new), FR-006 to FR-012, FR-022, FR-028, FR-031 to FR-035 (new), SC-010 (new); amendment A001; decision D028.
- **DK-OS v3 supersedes Carbon.** Every control-plane handoff in this kit becomes "DK-OS handoff, deferred until after 016". App runs stay local and are withheld from sync under the named refusal `app-command-local-only`; the frozen contracts are unchanged. Updated: Background, US-7, FR-029, Assumptions; amendment A002.

## References

- Issue data-kinetic/dkify#439 (its acceptance list is authoritative for scope)
- `.dk/plans/plugins-and-app-harnesses.md` (v3, approved 2026-09-25): §2, §3, §5 row 3.1
- `.dk/plans/2026-09-27-plugin-harness-split.md` (accepted 2026-09-27)
- `.dk/specs/013-pack-harness-catalog/amendments.md` A003; `.dk/memory/decisions.md` D027 (2026-09-27), and D028 to D033 for this feature
- dk-data#371 (pilot consumer)
