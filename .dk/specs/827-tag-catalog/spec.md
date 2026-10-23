# Feature specification: Common tag catalog and change-scaled checks (C1 and the rest of C2)

**Feature**: `827-tag-catalog`   **Branch**: `827-tag-catalog`   **Created**: 2026-10-23
**Input**: Coordination items C1 and the remainder of C2 from dkify#759 (hub: dk-alchemy-v3#24). C1: a versioned common tag catalog that consumers reference as `use = "dk/<ID>@<major>"` with parameters, collision handling unless `override = "<reason>"`, catalog selftests before the real check, and an explicitly enumerated set of 27 entries at major 1. The rest of C2: `dkify check --changed` on the CI entry, `proven_by` reuse of exact same-job CI test proof with a fall-back to the real command, CI template modes `docs`/`affected`/`full`, tool-install caching in the template, the uv cache in dkify's own CI, and tag runtime reported apart from end-to-end CI latency. C1 and C2 ship together as 3.11.0; dk-os T030 (dk-os#181, part of dk-os#164) and dk-alchemy-v3 006 T021 adopt the release. Planned from the operator's 2026-10-23 catalog architecture pass, designed against 427a8b4e and re-checked on 75c944f1 (no `src/dkify` change between them). Grounding: `.dk/ground/tag-catalog.md`.

## User scenarios

### US1 — Adopt a shared rule by reference (P1)

A maintainer of a consumer repository wants to enforce a rule that several repositories share, such as strict typing or pinned actions, without copying its definition. They reference the catalog entry by id and major, supply the parameters it needs, and may narrow its scope, change its severity or add stronger rules of their own. They cannot silently change what the shared id means.

**Why this priority**: copies drift; one meaning per id is the point of C1, and dk-os T030 is a V3 launch condition that needs it.

**Independent test**: in a temporary repository with an isolated dkify home, write a reference with its parameters, run the tag check, and see the catalog's rules run with the parameters substituted; then try each refused shape and see it refused with a message that names the problem.

**Acceptance scenarios**:

1. **Given** a project config with `[tags.TYPED] use = "dk/TYPED@1"` and both required params, **When** the tags run, **Then** the catalog's TYPED rules run with the params substituted and report under `[TYPED]`.
2. **Given** a reference that also sets `enforce` or `title`, names an unknown id or major, misses a required param, uses a table key that differs from the referenced id, or contains an unknown `{{name}}`, **When** the config loads, **Then** that tag is refused with a message naming exactly what is wrong.
3. **Given** a reference with `also = [ … ]`, **When** the tags run, **Then** the added rules run after the catalog's rules and none of the catalog's rules is removed.
4. **Given** a local tag that reuses a catalog id with `override = "<reason>"`, **When** the tags are listed, **Then** it shows as overriding `dk/<ID>@<major>` with its reason, and its local rules run.
5. **Given** a local tag that reuses a catalog id with neither `use` nor `override`, **When** `dkify tag list` or `dkify check` runs, **Then** a collision warning names the id and the one-line fix, and the local definition runs as today; the per-edit hook prints nothing about it.
6. **Given** `dkify tag add ACTPIN` or `dkify constitution apply C-08 --param …`, **When** it writes the config, **Then** it writes a reference with the given params, not a copy of the entry's body; a parameterised entry added without its params is refused, naming what is missing.

### US2 — A catalog whose every entry is proven able to fail (P1)

A consumer adopting an entry wants proof that the shared check still catches what it claims to catch, every time it runs. Every entry ships a planted violation and a control, and the selftests for the entries a project uses run before that project's real checks.

**Why this priority**: an entry that has stopped catching its violation is a gate that always passes ([GATENEG]); consumers adopt only proven entries.

**Independent test**: run the catalog self-test and see one row per entry with control exit 0 and violation exit 1; break one entry's rule and see the tags leg of `dkify check` fail before any real check runs.

**Acceptance scenarios**:

1. **Given** the shipped catalog, **When** the self-test runs, **Then** it reports exactly the 27 entries of `contracts/catalog-v1.md`, each with control exit 0 and violation exit 1.
2. **Given** a project that uses some catalog entries, **When** `dkify check` or `dkify tag check` runs, **Then** the selftests of exactly those entries run first, and a failing selftest fails the tags leg with "planted fixture no longer caught" before any real check.
3. **Given** an entry with parameters, **When** its selftest runs, **Then** it uses stand-in parameters that exercise the wiring, and the fixture tree, not the parameters, makes the difference between control and violation.

### US3 — Reuse the test run CI just did, exactly, or run the real check (P1)

A consumer whose behavioural tag (for example "every privileged action writes an audit event") is proven by a test that CI already runs in the same job wants the tag check to reuse that exact result rather than run the suite a second time. Anything less than an exact, complete, passing, same-job proof must fall back to running the real command, and a missing proof test file must fail.

**Why this priority**: dk-os T030 replaces its interim tag-proof script with this; dk-os CI time (dk-os#164) is the reason for C2.

**Independent test**: in a temporary repository with a simulated CI environment, wrap a test command so it records a proof, then run the tag check and see it pass without running the rule's command (a sentinel is not written); change any one identity input and see the sentinel written.

**Acceptance scenarios**:

1. **Given** a CI job that ran its tests through `dkify proof run` and then runs `dkify check` on the unchanged tree, **When** a rule declares `proven_by` test files that all passed in that report, **Then** the rule passes with "proven by `<report>` (`<n>` tests, run `<run>`/`<attempt>`)" and its command does not run.
2. **Given** a declared proof test file that does not exist on disk, **When** the rule runs, **Then** it FAILs naming the file, even when the real command would pass.
3. **Given** any rejection in the table of `contracts/proof-envelope.md` (not in CI; no, unreadable or wrong-schema envelope; tree, checkset, build, producer, run, job, runner or attempt unequal; producer exit not 0; report changed; declared file unattributed or with zero testcases; a failed, errored or skipped testcase; a suite-level error; an exception in proof handling), **When** the rule runs, **Then** the real command runs and the reason is in the result detail and a `tag.proof` event.
4. **Given** `dkify proof run` outside CI, or a tree that changed while the wrapped command ran, **When** the command finishes, **Then** no proof is recorded and dkify exits with the command's own exit code.

### US4 — PR checks that scale with the change, never below safety (P2)

A consumer that opts in wants `dkify check` on a pull request to run only the tags whose scope the change touches, while every push to the default branch, every doubt and every error still runs everything. Consumers that do not opt in see no change.

**Why this priority**: it delivers C2's speed-up, but only after a consumer opts in, so it can follow US1–US3.

**Independent test**: in temporary repositories with planted violations, run `dkify check --changed --base <sha>` under each mode and event and see the planted violation fail exactly when the mode is full or the violating file is in scope.

**Acceptance scenarios**:

1. **Given** `check.pr_mode = "affected"` on a pull request, **When** a planted violation is in a changed, in-scope file, **Then** the tags leg fails; **When** it is in an unchanged file, **Then** the leg passes; **When** the same tree also changes `.dk/config.toml`, **Then** the run is full and fails.
2. **Given** a base that cannot be resolved (a shallow clone or no `--base`), an event other than `pull_request` (including a push and an unset event), or any error while deciding, **When** `dkify check --changed` runs, **Then** it runs full and the planted violation fails.
3. **Given** the default `check.pr_mode = "full"`, **When** `dkify check --changed` runs, **Then** it runs full and says that `--changed` had no effect.
4. **Given** `check.pr_mode = "docs"`, **When** every changed path is a docs path, **Then** the run narrows; **When** one changed path is not, **Then** it runs full and the planted violation fails.
5. **Given** a narrowed run in which no changed file is in any tag's scope, **When** the tags leg runs, **Then** it PASSes with "affected: 0 of N changed files in any tag's scope; full run on the merge", the used entries' selftests still ran, and the CI template's tags guard still matches.
6. **Given** a changed path that was deleted or renamed, **When** the mode is decided, **Then** the run is full.

### US5 — A CI template adoptable under the catalog's own rules (P2)

A consumer that adopts `dk/ACTPIN@1` wants the workflows dkify renders into its repository to pass that rule, and wants the dkify install step cached. dkify's own CI should cache uv as well.

**Why this priority**: without it, adopting ACTPIN turns a consumer's CI red on dkify's own template.

**Independent test**: run the ACTPIN entry over every shipped workflow template and see it pass; render the CI template into a temporary repository and see one check step that passes the pull request's base, with no step condition.

**Acceptance scenarios**:

1. **Given** every workflow template dkify ships, **When** ACTPIN@1 runs over it, **Then** every `uses:` names a 40-hex commit with its version in a comment.
2. **Given** the rendered CI template, **When** it runs on a pull request, **Then** its single check step passes `--changed --base` with the pull request's base and dkify decides the mode; the install step's tool cache is keyed on the dkify pin.
3. **Given** dkify's own CI, **When** any job sets up uv, **Then** the uv cache is enabled.

### US6 — Tag runtime reported apart from CI latency (P3)

Consumers measuring delivery speed want dkify to report how long its own legs and each tag took, so end-to-end CI latency (each consumer's metric) is not confused with tag runtime.

**Why this priority**: the governing correction on #759 asks for it; it is reporting only.

**Independent test**: run `dkify --json check` and read per-leg and per-tag seconds, the mode, its reason and the changed paths from the result.

**Acceptance scenarios**:

1. **Given** any `dkify check` run, **When** it finishes, **Then** the JSON result carries `mode`, `reason`, `changed`, each leg's `seconds` and each tag's `seconds`.

### Edge cases

- A catalog id spelled with a hyphen (the historical `dk/PLATFORM-PIN@1`) is not a valid id; the reference is refused and the message names `PLATFORM_PIN`.
- A reference to a major that does not ship (`dk/TYPED@2` while only `@1` exists) is refused; a project keeps its major until it edits `use`.
- An entry's selftest fixture would need a file that dkify's own repository ignores or scans for secrets (NOENV's `.env`, SECRT's credential shapes): fixture content is synthetic and the file is force-added with a scoped allowance.
- A `{{name}}` placeholder appears inside a regex quantifier or a shell construct with single braces (`{3,8}`, `${VAR}`): single braces are never placeholders and are left alone.
- The wrapped test command writes untracked, non-ignored files (a cache, a report outside an ignored directory): the tree changes during the run, so no proof is recorded and the rule runs its real command.
- The same job runs `dkify check` twice: each run verifies the same envelope independently; nothing is consumed.
- A matrix leg runs on another runner with the same job id: the runner name and the job-local temporary directory keep its proof apart.
- A re-run of a failed job (attempt 2) never reads attempt 1's proof.
- `dkify check --changed` on a local machine (no CI event): full.
- A consumer's existing local TYPED tag (a copy of the 3.10 annotation grep) collides with the new TYPED@1: it warns in 3.11 and keeps running as written until the project chooses `use` or `override`.

## Requirements

### Functional requirements

- **FR-001**: The system MUST ship catalog entries identified by id and major, read only from the dkify build itself; no override, machine or central layer can change what `dk/<ID>@<major>` means. *(US1, US2)*
- **FR-002**: A project MUST be able to reference an entry with `use = "dk/<ID>@<major>"` in a table whose key equals the id, and set only `params`, `scope`, `severity`, `active`, `fix` and `also` beside it; `enforce` or `title` beside `use`, an unknown id or major, or a key that differs from the id MUST be refused with a message naming the problem. *(US1)*
- **FR-003**: An entry MUST be able to declare required parameters; a reference missing any of them MUST be refused naming each missing one; placeholders are `{{name}}`, substituted only in command, file-exists, scope and `proven_by` values, never in grep patterns; a list parameter named alone in a list is spliced; an unknown placeholder MUST be refused; two built-ins name the running dkify's interpreter and its packaged data directory. *(US1)*
- **FR-004**: A reference MUST be able to add rules with `also`, which run after the entry's rules and can never remove or replace them. *(US1)*
- **FR-005**: A local tag that reuses a catalog id with a non-empty `override` reason MUST run as written and be listed as overriding `dk/<ID>@<major>` with its reason; an empty reason MUST be refused. *(US1)*
- **FR-006**: A local tag that reuses a catalog id with neither `use` nor `override` MUST produce a collision warning, printed by `tag list` and `check` and never by the per-edit hook, while its local definition runs as today (the 3.11 behaviour; see Clarifications N1). *(US1)*
- **FR-007**: `dkify tag add <ID>` for a catalog entry and `dkify constitution apply` MUST write a reference with params from a repeatable `--param name=value`, not a copy of the entry; a parameterised entry written without its params MUST be refused, naming what is missing. Explicit check flags on `tag add` keep creating a local tag as today. *(US1)*
- **FR-008**: `dkify tag list` MUST show each reference as `dk/<ID>@<major>`, each override with its reason, each collision with its one-line fix, and the entries not yet added. *(US1)*
- **FR-009**: The catalog MUST ship exactly the 27 entries at major 1 enumerated in `contracts/catalog-v1.md`, with the meanings, default scopes, severities and parameters recorded there. *(US2)*
- **FR-010**: Every entry MUST ship a control and a violation fixture; the self-test MUST require control exit 0 and violation exit 1; a parameterised entry MUST carry one set of stand-in parameters shared by both fixtures. *(US2)*
- **FR-011**: `dkify check` and `dkify tag check` MUST run the selftests of the catalog entries the project uses before any real tag check and fail the tags leg if one fails; the per-edit hook MUST NOT run them. *(US2)*
- **FR-012**: TYPED@1 MUST mean "the strict typecheck passes and no explicit any/Any escape hatch is used", checked through two parameters; the previous Python return-annotation grep MUST no longer ship. *(US2)*
- **FR-013**: Entries whose check cannot be a grep or a short command (FROMDIGEST, VERSN) MUST run a parser that dkify ships as Python, run with the running dkify's interpreter in isolated mode, and counted against the core line budget like any other Python in the package. *(US2)*
- **FR-014**: `dkify proof run --junit <path> -- <command>` MUST run the command with its output passed through and exit with the command's own exit code; only in CI MUST it record a `dk.proof.v1` envelope in the job's own temporary directory, atomically, and it MUST NOT record when the tree changed while the command ran. *(US3)*
- **FR-015**: `proven_by` MUST be accepted on any `command` rule (catalog entry, `also`, or a plain local tag) as a list of test files; if any listed file is missing on disk the rule MUST FAIL naming it, whatever the command would do. *(US3)*
- **FR-016**: A rule with `proven_by` MUST pass without running its command only when every condition in `contracts/proof-envelope.md` holds (in CI; envelope readable with the right schema; tree, checkset, build, producer workflow, run, job, runner and attempt equal to now; build stamped; producer exit 0; report unchanged; every declared file attributed at least one testcase, none failed, errored or skipped; no suite-level error or failure); otherwise it MUST run the real command and record why. *(US3)*
- **FR-017**: Any exception while reading or judging proof MUST lead to running the real command. *(US3)*
- **FR-018**: The `dk.proof.v1` envelope MUST be published as a public JSON schema, and the threat model (what same-job proof does and does not defend against) MUST be stated with it. *(US3)*
- **FR-019**: `dkify check` MUST accept `--changed` and `--base <sha>`, and decide the mode itself: full whenever `check.pr_mode` is `full` (the default, saying `--changed` had no effect), the event is not exactly `pull_request`, the base cannot be resolved, any changed path is in the force-full list, any changed path was deleted or renamed, or anything fails; otherwise `docs` narrows only when every changed path matches `check.docs_paths`, and `affected` always narrows. *(US4)*
- **FR-020**: Only the tags leg MUST narrow; the config, sync, graph, harness and model legs MUST run as today. *(US4)*
- **FR-021**: A narrowed tags leg with no changed file in any tag's scope MUST PASS with the detail "affected: 0 of N changed files in any tag's scope; full run on the merge", after the used entries' selftests ran. *(US4)*
- **FR-022**: `check.pr_mode` (`full` | `docs` | `affected`, default `full`) and `check.docs_paths` MUST be configuration keys with explanations; an invalid `pr_mode` MUST fail the config leg. *(US4)*
- **FR-023**: `dkify tag check --changed` MUST accept `--base <sha>`. *(US4)*
- **FR-024**: The shipped CI template MUST run one check step with `--changed --base <pull request base>` and no step condition, cache the tool install keyed on the dkify pin, and every shipped workflow template MUST pin each action by a 40-hex commit with its version in a comment. *(US5)*
- **FR-025**: dkify's own CI MUST enable the uv cache on every uv setup step. *(US5)*
- **FR-026**: The `dkify check` JSON result MUST carry the mode, its reason, the changed paths, each leg's seconds and each tag's seconds. *(US4, US6)*
- **FR-027**: Every new mode MUST have an acceptance test with a planted failure, every `proven_by` rejection a negative fixture, and every catalog entry a control and a violation. *(US2, US3, US4)*
- **FR-028**: A consumer config written for 3.10 MUST produce the same tag results under 3.11 apart from collision warnings, and `check.pr_mode` MUST default to `full`. *(US1, US4)*
- **FR-029**: The package's non-blank Python lines MUST stay within the core line cap Nick rules on after the Stage 1 measurement, at every commit. *(US1–US6)*

### Key entities

- **Catalog entry**: id, major, title, default severity, required parameter names, rules (each a grep, command, file-exists or line kind, optionally with `proven_by`), fix, fixtures. Its meaning is fixed by the dkify build that ships it; a meaning change is a new major.
- **Reference**: a consumer's `[tags.<ID>]` table with `use`, parameter values and the allowed adjustments (`scope`, `severity`, `active`, `fix`, `also`).
- **Override**: a consumer's local tag that keeps a catalog id, with the reason it differs.
- **Collision**: a local tag with a catalog id and neither `use` nor `override`.
- **Proof envelope (`dk.proof.v1`)**: a record, made in CI by `dkify proof run`, binding a test report to the tree, checkset, dkify build, producer, run, job, runner and attempt that produced it.
- **Check mode**: `full`, `docs` or `affected`, with the reason it was chosen and the changed paths it was chosen from.

## Success criteria

- **SC-001**: The catalog self-test reports 27 entries, each with control exit 0 and violation exit 1.
- **SC-002**: Each rejection case in `contracts/proof-envelope.md` has its own test that proves the real command ran (a sentinel was written), the valid control proves it did not, and the missing-file case FAILs.
- **SC-003**: Each of the seven mode cases in US4 has an acceptance test whose planted violation fails exactly when the run is full or the violating file is in scope.
- **SC-004**: A 3.10.1-era consumer config fixture (copied dictionary tags, local tags with catalog ids, no `use`) gives the same pass/fail per rule under the new version, with only collision warnings added.
- **SC-005**: The per-edit hook's p95 latency and `dkify --version` budgets stay green, and the per-edit hook prints no collision warning.
- **SC-006**: With `check.pr_mode = "docs"`, a docs-only pull request runs no tag whose scope it does not touch, and the result reports tag runtime in seconds separately from anything else.
- **SC-007**: Every `uses:` in every shipped workflow template passes ACTPIN@1.
- **SC-008**: The non-blank Python line count of the package is at or under the ruled cap at every commit of the feature.
- **SC-009**: The whole-catalog self-test time bound is re-measured and set at twice the measured time, recorded in the commit that sets it.

## Assumptions

- The architecture pass of 2026-10-23 is the design input; its §4.2 defaults N3, N4, N6, N8, N10 and N13 stand as recorded defaults (see Clarifications).
- "In CI" means `GITHUB_ACTIONS = true` with a `GITHUB_RUN_ID`; only GitHub Actions is supported as a proof producer in 3.11.
- The force-full path list is `.dk/config.toml`, every other `.dk/**` tag or plugin config, `.github/**`, `pyproject.toml`, lockfiles and `.github/dkify.pin` (`contracts/cli.md` names the exact globs). A deleted or renamed path also forces full: a deletion leaves nothing in the changed set to scope by, so narrowing would check less.
- Shadow mode (run full, record what a narrowed run would have missed) is not part of this feature; consumers that need shadow evidence keep their own (dk-alchemy-v3 does).
- The guided-upgrade migration that would rewrite copied tags to references (`tags.catalog.v1`) is not in this feature; `tag list` prints the one-line fix per collision instead, and the migration is offered to Nick as a follow-up.
- No new `dkify doctor` finding is added, so guided upgrade's closed finding-code catalog is untouched.
- Pinning every action in all three shipped workflow templates covers the pinning part of dkify#859; that issue's other two points (`dkify-tools.json`, the background boot's exit) stay with it.
- All fixture text is synthetic: no internal hostname, customer name, Plane id or private repository content, because this repository is being prepared for publication.
- C3 (`verdict.json` in consumer templates), C2b (postures) and C7 for dkify come after this feature.

## Clarifications

### Session 2026-10-23

Decided by Philipp (recorded as decided, not as assumptions):

- Q: N5 — which test report formats count as proof? → A: JUnit XML only; dk-os switches its Vitest reporter to JUnit in T030. (source: user — Philipp, 2026-10-23) — pytest, vitest, jest-junit and gotestsum all emit it; one parser keeps core small.
- Q: N9 — do packaged parsers count against the core line budget? → A: Yes; no Python hidden in TOML strings. (source: user — Philipp, 2026-10-23) — enforcement must be truthful (principles, non-negotiables).
- Q: N11 — one release or two? → A: C1 and C2 ship together as 3.11.0; Nick cuts the release. (source: user — Philipp, 2026-10-23) — dk-os T030 needs both.
- Q: N12 — are C3, C2b and C7-for-dkify in this feature? → A: No; they come after 827. (source: user — Philipp, 2026-10-23)
- Q: NOENV@1's seed → A: dk-data's definition ("secret env files are never tracked"). (source: user — Philipp, 2026-10-23) — the only definition found; its check shape is adapted in `contracts/catalog-v1.md` so a fixture can fail.
- Q: ENVSEP@1's meaning → A: a non-production deployment never writes to production services; dk-alchemy-v3 keeps its "staging is an overlay, not a branch" rule as an override. (source: user — Philipp, 2026-10-23)
- Q: TYPED@1's meaning → A: strict typecheck plus no explicit any/Any; the old Python annotation grep retires. (source: user — Philipp, 2026-10-23)
- Q: NODUP's name → A: NODUP keeps its name. (source: user — Philipp, 2026-10-23) — renaming would reopen the agreed 25.

Recorded defaults from the design (Philipp: they stand as recorded defaults):

- Q: N3 — do `tag add` and `constitution apply` write a reference instead of a copy? → A: Yes, documented in UPGRADING. (source: assumption) — copies are the drift the catalog exists to stop; Nick reviews in the PR.
- Q: N4 — may a table key alias a catalog id (`[tags.ACTPN] use = "dk/ACTPIN@1"`)? → A: No; the key must equal the id. (source: assumption) — one name per meaning.
- Q: N6 — where may proofs come from and live? → A: CI only, stored in the job's runner temp directory. (source: assumption) — local results never count (dk-alchemy-v3 D067), and a PR's tree cannot ship a proof.
- Q: N8 — when does `docs` mode narrow? → A: Only when every changed path is in `check.docs_paths`. (source: assumption) — the shape of dk-alchemy-v3's selection contract.
- Q: N10 — placeholder syntax and reach? → A: `{{name}}`, applied to command, file-exists, scope and `proven_by` only. (source: assumption) — regexes and shell use single braces.
- Q: N13 — licensing of catalog data and fixtures? → A: Apache-2.0 under `REUSE.toml`'s `**` default; nothing is copied into consumer repositories once `tag add` writes `use`; no MIT-0 list change. (source: assumption) — Nick informed as licensing owner.
- Q: N7 — default PR mode? → A: `full`; `docs` and `affected` are opt-in. (source: brief) — #759's consumer constraint.

Open, for Philipp's follow-up to Nick:

- Q: N1 — a local tag reusing a catalog id without `override`: refuse at once or warn first? → Pending — recommended: warn in 3.11, refuse in 3.12 (refusing at once turns every consumer's CI red on its next pin bump; dk-os alone has 18 tags that reuse catalog ids). The build implements the warning; the refusal is a one-condition change in 3.12.
- Q: N2 — the core line raise. → Pending — recommended: ask after the Stage 1 measurement for the exact number, about 18,610 after the friction trim PR (18,350 + measured catalog lines − the free lines left after 824–826, 743 and the trim PR). Stage 2 does not start without the ruling.
- Q: PRRUNNER — runner policy for repositories that do run on self-hosted runners (dkify and dk-alchemy-v3 use `vars.CI_RUNNER`). → Pending — recommended: PRRUNNER@1 keeps dk-os's meaning (no workflow names a `self-hosted` label; `runs-on: ${{ … }}` expressions are not judged); where public repositories may run is dkify 823 Stage 7's runner decision.
- Q: C7 for dkify — weekly median/p90 per mode for dkify's own CI, in scope of #759? → Pending — recommended: a separate script-only follow-up after 827 (no core lines), if Nick wants it.

Open, for the dk-alchemy-v3 lead:

- Q: N14 — the four departures from the dk-alchemy-v3 tag-catalog contract (one data file instead of per-id files; params and rule-level scope instead of `[stack.*]`; `proven_by` as a rule-level list of test files proven by `dk.proof.v1`; fixtures at `share/data/tag-tests/<ID>/`). → Pending — recommended: accept all four (`contracts/dkav3-deviations.md`); if (1) and (2) are refused, add about 40 core lines and a day.
- Q: GITOP@1 — dk-alchemy-v3's verb list (kubectl and helm; apply, create, replace, patch, edit, delete, install, upgrade, …) as the seed? → Pending — recommended: yes, the superset; dk-os checks its new hits at T030.
- Q: NODUP@1's meaning — "generic checkers come from the pinned dkify, never vendored"? → Pending — recommended: yes, dk-alchemy-v3's meaning; a second site repository and dk-web-v3 keep theirs as overrides.
- Q: VERLOG@1 — dk-alchemy-v3's `## Unreleased` + semver `VERSION` checks as the seed? → Pending — recommended: yes, dk-alchemy-v3 owns the meaning.
