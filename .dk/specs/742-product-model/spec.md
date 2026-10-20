# Feature specification: a product model of what the system does now, cited by every spec and checked so it cannot drift

**Feature**: `742-product-model`   **Branch**: `742-product-model`   **Created**: 2026-10-20   **Re-scoped**: 2026-10-20, against v3.9.0
**Input**: data-kinetic/dkify#711, "product model: what the system does now, cited by every spec and checked so it cannot drift". Philipp's chief-of-staff relayed it for planning (Plane DKOSPLAT-122, 2026-10-20).

dkify's specs describe changes. Nothing describes what the system does now. So:
- each spec works out the current behaviour again;
- two open specs can hold beliefs about the same behaviour that contradict each other;
- once a spec merges, nothing records what changed in the product.

A model kept as plain prose would drift the way feature artifacts do. The design has to make drift mechanical to detect.

Seen in a real repository on 2026-10-13 and 2026-10-14 (the example in #711):
- **Contradicting beliefs.** One open spec used a sandboxed job as a control in its measurement. Another open spec, open at the same time, turned that job into a command job. Neither spec could see the other's belief. An analyze pass, re-run after the last task, found it, and a task then edited the first spec.
- **Drift.** The same re-run found ten places where the feature's own spec, plan and contracts had drifted from the shipped code.
- **A model already exists, by hand.** The repository's scheduler config states every job. Beside it, a hand-kept job inventory describes them. The inventory stays current only because a task was written to update it.

The issue asks for five steps:
1. sections generated from sources of truth, where an edit by hand fails the check;
2. small hand-written nodes with stable ids, whose invariants cite the tests that hold them;
3. specs that cite the nodes they change, a last task that updates them, and a check that fails a PR changing a node's code without the node;
4. a report of two open specs, on any branch, that cite the same node;
5. seeding from the grounding notes and the code, in one agent pass that a person reviews.

Done when:
- a PR that changes a node's cited code without updating the node fails `dkify check`;
- two open branches whose specs cite the same node are reported, naming both;
- `dkify model show <area>` prints each node with the spec that last changed it;
- a generated section edited by hand is reported.

## Re-scoped against v3.9 (2026-10-20)

I first planned this feature on 07e8476b, where nothing read or wrote a model. v3.9.0 (origin/main 36690320) ships #711's first step: 005's T015, commit `4d7415b4`, merged in `c9ff7d3d` (#746). It is `src/dkify/ground.py`:
- a node is one file, `.dk/model/<area>/<name>.md`, with free text, `**Cites**:` (the code behind it) and `**Tests**:` (`path::name`) (`ground.py:8-12`, `:68-76`);
- `dkify model init` writes a README, an example node and `INDEX.md`; `render` regenerates `INDEX.md` between `dk:generated` markers, and `render --check` reports it stale or hand-edited; `show` prints each node with the commit that last changed it (`ground.py:113-145`);
- `dkify check` has a `model` leg. It is a SKIP without `.dk/model/`. It fails on a stale or hand-edited `INDEX.md`, and on a node whose cited code changed since the merge-base with the default branch while the node did not. It warns when a spec on another local or remote-tracking `NNN-*` branch cites a node that the active feature's spec cites (`ground.py:88-110`, `check.py:146-158`);
- tests: `tests/unit/test_ground_model.py:87-154`.

I checked each of #711's asks and Done-when bullets against that code on 2026-10-20. I prototyped what is left and ran probes on v3.9 and on the prototype (research.md R1, R2).

| #711 | v3.9 | This feature |
|---|---|---|
| Done-when 1: cited code changed without the node fails `dkify check` | **met**: `ground.py:95-99`, test `:108-124` | proves it on the reduced fixture (T019) |
| Done-when 2: two open branches citing one node, both named | **met** on a feature branch for branches named `NNN-*` (`ground.py:100-109`, test `:127-144`) | the specs a change touches count too, so a detached CI checkout reports it; a lane marker such as `[model:mid]` is not a citation (FR-007, FR-010) |
| Done-when 3: `model show` prints each node with the spec that last changed it | prints the last **commit** (`ground.py:141-145`) | names the spec folder that commit touched (FR-012) |
| Done-when 4: a generated section edited by hand is reported | **met** for `INDEX.md` (`ground.py:91-94`, test `:87-101`) | a section generated from the project's config is written by the project's renderer and checked by a `command` tag in `dkify check` (FR-004, FR-005) |
| Ask 2: invariants cite the tests that hold them, checked | `**Tests**:` is read and printed, never checked | a `**Tests**:` entry that names a missing file or test is a finding (FR-006) |
| Ask 3: specs cite nodes; the last task updates them | the citation form `[model: <area>/<name>]` (`ground.py:10`) | guidance in `/dk-specify`, `/dk-plan`, `/dk-tasks`, `/dk-analyze` (FR-013) |
| Ask 5: seeding in one agent pass a person reviews | `model init` writes a skeleton (`ground.py:118-129`) | `/dk-model init` and `update`, a command body (FR-014) |

What this feature adds to `src/dkify` is three small changes to `ground.py`, measured on the prototype at +6 non-blank lines (plan.md, Core budget).

## User scenarios

### US1 — Code behind a node cannot change without the node (P1) — Met by v3.9

A developer or an agent changes code that a node describes. `dkify check` fails and names the node and the changed path until the node changes too.

**Met by v3.9**: `ground.py:95-99`; `tests/unit/test_ground_model.py:108-124`. This feature adds no code for it. T019 proves it on the reduced fixture, through the `dkify` binary.

**Acceptance scenarios**:

1. **Given** the fixture's node `jobs/job-a` citing `src/job_a.py`, **When** a branch commits a change to `src/job_a.py` and leaves the node alone, **Then** `dkify check` fails its `model` leg with `jobs/job-a: its cited code changed (src/job_a.py) but .dk/model/jobs/job-a.md did not`.
2. **Given** a commit to a file no node cites, **When** `dkify check` runs, **Then** the `model` leg passes.

### US2 — Generated sections come from the sources of truth, and a hand edit is reported (P1) — Re-scoped

Some of the product's behaviour is already stated in configuration: for example, every scheduled job's name, schedule, kind and destination. A node holds that part as lines that the project's own renderer writes from the configuration. The node cites the configuration and the renderer. A `command` tag runs the renderer's check in `dkify check`.

**Why this priority**: it is the issue's first step and fourth Done-when bullet. What a config states should never be retyped.

**Independent test**: on the reduced fixture, `python3 scripts/model/jobs.py` writes the inventory node's generated lines. Change one cell by hand and commit: `dkify check` fails its `tags` leg. Run the renderer again: it passes. Commit a change to `config/jobs.json` without rendering: the `model` leg fails, because the node's cited config changed without it, and the `tags` leg fails too.

**Acceptance scenarios**:

1. **Given** the fixture, **When** `dkify check` runs on a clean copy, **Then** the `tags` leg (the `MODELGEN` tag) and the `model` leg pass.
2. **Given** a rendered inventory, **When** one cell is edited by hand, **Then** the `tags` leg fails and its fix names the renderer.
3. **Given** a committed change to `config/jobs.json` that was never rendered, **When** `dkify check` runs, **Then** the `model` leg fails naming `jobs/inventory` and `config/jobs.json`, and the `tags` leg fails.
4. **Given** `.dk/model/INDEX.md` edited by hand, **When** `dkify check` runs, **Then** the `model` leg fails. Met by v3.9 (`ground.py:91-94`).
5. **Given** any project, **When** `dkify check` runs, **Then** dkify itself runs no render command. Only a tag the project declared runs one.

### US3 — Two open specs that cite the same node are reported, naming both (P1) — Met by v3.9, two gaps closed

Two features are open at the same time on different branches, and both specs cite one node. `dkify check` warns, naming the node, both features and where each was found.

**Met by v3.9**: on a checkout whose branch is a feature, against every local and remote-tracking `NNN-*` branch (`ground.py:100-109`, test `:127-144`).

**What is left**:
- CI checks out a detached merge ref, so v3.9 finds no active feature (`features.py:33-46`) and the scan never runs there. The features whose spec folders the change touches must count too.
- v3.9 reads `[model:mid]`, a tasks.md lane marker quoted in a spec, as a citation of a node named `mid`, so two specs that quote lanes warn about each other. A node id has a slash.

**Independent test**: in a temporary repository, two branches `001-first` and `002-second` each commit a spec citing `[model: jobs/digest]` and quoting `[model:mid]`. From a detached checkout of `002-second`, `ground.findings` returns one warning naming `jobs/digest`, both features and `HEAD`, and no warning about `mid`.

**Acceptance scenarios**:

1. **Given** that repository, **When** the check runs from a detached checkout of `002-second`, **Then** one warning names `jobs/digest`, `002-second` on `HEAD` and `001-first` on its branch.
2. **Given** two specs that both quote `[model:mid]` and cite no node, **When** the check runs, **Then** there is no warning.
3. **Given** the fixture with two branches whose specs cite `jobs/job-b`, **When** `dkify check` runs on one of them, **Then** the warning names both, and the `model` leg passes.

### US4 — Every spec cites its nodes, and the feature updates them (P1) — Re-scoped to guidance

A developer or an agent writing a spec cites each node the feature changes or relies on as `[model: <area>/<name>]`, or says the feature makes no product change. The feature's last task updates the nodes it changes.

**Re-scoped**: v3.9's citation form carries this (`ground.py:10`). v3.9's drift rule already fails a PR whose code changes a node's sources without the node (US1). That is the check the issue asks for in its third step. The rules the first plan added on the spec itself (a required header line, a required update row, a `Changed by:` line) are not built: see FR-007 to FR-009. The command bodies carry the procedure (FR-013).

**Acceptance scenarios**:

1. **Given** a project with a model, **When** `/dk-specify` writes a spec, **Then** the spec cites the nodes the feature changes or relies on, or states "no product change".
2. **Given** a spec that cites a node the feature changes, **When** `/dk-tasks` writes the rows, **Then** the last code row is followed by a row that updates that node file and runs `dkify model render`.
3. **Given** a feature, **When** `/dk-analyze` runs, **Then** it reports the `model` leg's failures and warnings from `dkify --json check`, and every cited node id that `dkify --json model show` does not list.

### US5 — See what the system does now (P2) — Re-scoped

A developer, a reviewer or an agent planning a feature reads the model of an area. Each node is printed with the spec that last changed it, and the tests that hold it are real.

**Met by v3.9**: `dkify model show [<area>]` prints each node with its last commit, cites and tests (`ground.py:141-145`, test `:147-154`).

**What is left**: the spec. dkify's default branch is squash-merged, and a task commit includes its feature's `tasks.md`, so the commit that last changed a node also touched the spec folder of the feature that changed it. And a `**Tests**:` entry nobody checks drifts like prose.

**Acceptance scenarios**:

1. **Given** a node last changed by a commit that also changed `.dk/specs/004-digest/tasks.md`, **When** `dkify model show` runs, **Then** the node's line shows `spec: 004-digest`, and `--json` gives `"spec": "004-digest"`.
2. **Given** a node last changed by a commit that touched no spec folder, **When** it is shown, **Then** its line shows `spec: not recorded` and `--json` gives `"spec": null`.
3. **Given** a node whose `**Tests**:` names `tests/test_a.py::test_digest`, **When** the file is missing, or holds no `test_digest`, **Then** the `model` leg fails with `jobs/digest: **Tests** names tests/test_a.py::test_digest, which is not there`. Once the test exists, it passes.

### US6 — Seed the model in one pass a person reviews (P2)

A project that already has grounding notes gets a first model drafted from those notes and the code, in one agent pass. The pass writes draft node files and leaves them uncommitted for a person to review. From then on, specs maintain the nodes.

**Why this priority**: it is the issue's fifth step. v3.9's `dkify model init` writes a skeleton (`ground.py:118-129`), so without the pass, adopting the model still means writing it from scratch.

**Independent test**: `/dk-model init` on the fixture project, with its nodes removed and its two grounding notes kept, leaves `.dk/model/<area>/<name>.md` files uncommitted, one per user-visible behaviour the notes and the code describe. Each node cites its code. It prints the review list (each node, its cites, and the invariants with no test yet). `dkify check`'s `model` leg then passes or names only what the review list names.

**Acceptance scenarios**:

1. **Given** a project with grounding notes and no model, **When** `/dk-model init` runs, **Then** it runs `dkify model init`, writes node files from the notes and the code, runs `dkify model render` and `dkify --json check`, commits nothing, and ends with the list a person must review.
2. **Given** a stale or unverifiable grounding fact (`dkify --json ground status`), **When** `/dk-model init` drafts from it, **Then** it first checks the fact against the code, and never seeds an unchecked claim.
3. **Given** a model that already exists, **When** `/dk-model init` runs, **Then** it adds only areas that have no folder and leaves existing nodes untouched.
4. **Given** a node whose code changed, **When** `/dk-model update <area>/<name>` runs, **Then** it reads the node against the committed code, edits it, runs `dkify model render`, and commits the node.

### Edge cases

- **No model**: `.dk/model/` is missing. The `model` leg is a SKIP (v3.9), and no guidance step applies.
- **A citation of a node that does not exist yet**: a feature that adds a behaviour cites the node its last task creates. There is one citation form, so dkify cannot tell that from a typo, and nothing fails on it. `/dk-analyze` lists cited ids that `model show` does not have.
- **A commit that touched two spec folders**: `model show` names the first in the commit's file order.
- **A config change that does not change the rendered lines**: the renderer writes nothing, so the node is unchanged and the `model` leg fails until a person touches the node. That is v3.9's rule for every node: cited code changed, so check the node.
- **A clone without the default branch** (a `--depth 1` checkout of only the PR ref): `tags.changed_files` falls back to the working tree (`tags.py:245-256`), so the drift rule sees no change and passes. dkify's CI template fetches the full history (`templates/github-ci.yml:32`). This is v3.9's behaviour for the tags leg too, and I note it for Nick rather than change it here.
- **A branch not named like its feature** (`topic/sandbox-control`): v3.9 scans branches named `NNN-*` only. Not built here (FR-010).

## Requirements

### Functional requirements

- **FR-001**: Node files and their format. **Met by v3.9**: one file per node, `.dk/model/<area>/<name>.md`, with `**Cites**:` and `**Tests**:` (`ground.py:8-12`, `:68-76`; commit `4d7415b4`). The first plan's area files with `## <id>: <claim>` headings are superseded.
- **FR-002**: A node whose cited code changed without it is a finding. **Met by v3.9**: against the merge-base with the default branch and the working tree (`ground.py:95-99`). The first plan's commit-anchored source lines are superseded.
- **FR-003**: The rule survives a squash merge and a fresh clone. **Met by v3.9**: the rule reads no cited commit, so a squash merge loses nothing. A clone that lacks the default branch is the edge case above.
- **FR-004** *(re-scoped)*: A node MAY hold lines generated from configuration. The project's own renderer writes them, the node's `**Cites**:` names the configuration and the renderer, and a `command` tag in the project's `.dk/config.toml` runs the renderer's check mode. dkify adds no render command and runs none. `/dk-model` and the fixture show the pattern. *(US2)*
- **FR-005** *(re-scoped)*: A hand edit of generated lines MUST fail `dkify check`. **Met by v3.9** for `INDEX.md` (`ground.py:91-94`). For config-generated lines, through the tag of FR-004, and a configuration change never rendered fails the `model` leg through FR-002. *(US2)*
- **FR-006** *(re-scoped)*: Each `**Tests**:` entry `path::name` MUST name a file that exists and holds `name` (a `path` alone needs only the file). Otherwise it is a finding of the `model` leg: `<node>: **Tests** names <entry>, which is not there`. The first plan's invariant ids traced by 740's `check.trace` are not built: v3.9's `**Tests**:` line is the citation. *(US5)*
- **FR-007** *(re-scoped)*: A spec cites a node as `[model: <area>/<name>]` (**met by v3.9**, `ground.py:10`). A citation MUST contain a slash, so a quoted tasks.md lane marker such as `[model:mid]` is not one. The first plan's `**Product model**:` line is superseded. *(US3, US4)*
- **FR-008**: Rules on the spec itself (a required citation or "no product change", an update row for each changed node, no reliance on a missing node). **Cut, for the core budget**: guidance only (FR-013). With one citation form, a check could not tell a node that the feature creates from a typo.
- **FR-009**: A `Changed by:` line in each node. **Superseded** by FR-012: the spec is read from git.
- **FR-010** *(re-scoped)*: Two open specs citing one node. **Met by v3.9** for feature-named branches (`ground.py:100-109`). The specs this check compares MUST include, beside the active feature, every feature whose spec folder the change touches (`tags.changed_files`), so a detached CI checkout reports overlaps. **Cut, for the core budget**: branches not named like a feature, a warning about unfetched origin branches, dropping features finished on the default branch, and the first plan's split between "changes" and "relies on". An overlap stays a warning. *(US3)*
- **FR-011**: `check.model = error | warn | off`. **Cut, for the core budget**: v3.9's leg fails on a finding and is a SKIP without `.dk/model/` (`check.py:146-154`).
- **FR-012** *(re-scoped)*: `dkify model show [<area>]` MUST print, for each node, the spec folder that the node's last commit touched: `spec: <feature>`, or `spec: not recorded`, and `"spec"` in `--json` (a feature name or null). It costs no git call beyond the one v3.9 makes per node. **Met by v3.9**: the rest of `show` (`ground.py:141-145`), and `render --check` (`ground.py:133-140`) in place of the first plan's `model status`. *(US5)*
- **FR-013**: The guidance that drives agents MUST make the model part of every feature, in projects that have one. `/dk-specify` cites the nodes the feature changes or relies on, or states "no product change", and reconciles each overlap that the `model` leg of `dkify --json check` warns about. `/dk-plan` reads `dkify model show` as the current behaviour. `/dk-tasks` ends a feature that changes nodes with a row that updates their files and runs `dkify model render`. `/dk-stage` puts that row in the stage whose code changes the nodes' cited code, because the stage's exit runs `dkify check`. `/dk-analyze` reports the `model` leg's failures and warnings, and cited ids that `model show` does not list. A new `/dk-model` command body carries `init` and `update`, and the generated-section pattern of FR-004. *(US4, US6)*
- **FR-014**: `/dk-model init` MUST draft node files from the grounding facts and the code in one pass. It MUST check a stale or unverifiable fact against the code before using it, run `dkify model render` and `dkify --json check`, commit nothing, and end with the list a person reviews. On a project that already has a model, it MUST add only areas that have no folder. *(US6)*
- **FR-015**: The leg's git calls. **Met by v3.9**, and this feature adds no git call to the leg; the `ground` module is not on a hook path.

### Key entities

- **Node**: `.dk/model/<area>/<name>.md`, id `<area>/<name>`: free text (what it does, for whom, its invariants), `**Cites**:` and `**Tests**:` (v3.9).
- **Generated lines**: lines of a node that the project's renderer writes from configuration, between markers the renderer owns, checked by a `command` tag.
- **Citation**: `[model: <area>/<name>]` in a spec.
- **Overlap**: a node cited by the spec of a feature this checkout works on or this change touches, and by a spec on another feature branch.
- **Finding**: one problem that fails the `model` leg.

## Success criteria

- **SC-001**: On the reduced fixture, through the `dkify` binary, a commit to `src/job_a.py` fails the `model` leg naming `jobs/job-a`, and a commit to an uncited file passes (Done-when 1).
- **SC-002**: Two branches whose specs cite one node give one warning naming both features, from a feature branch and from a detached checkout. Two specs that quote only `[model:mid]` give none (Done-when 2).
- **SC-003**: `dkify model show <area>` names the spec that last changed each node, or `not recorded`, and the JSON result carries the same (Done-when 3).
- **SC-004**: A hand edit of the fixture's generated inventory fails `dkify check`, and the renderer restores it; a hand edit of `INDEX.md` fails it too (Done-when 4).
- **SC-005**: The reduced fixture of a real repository's scheduler config renders its job inventory node from the config. Its counts and shape are those of the original, with every name replaced.
- **SC-006**: A `**Tests**:` entry that names no existing test fails the `model` leg, and a real one passes.
- **SC-007**: What this feature adds to `src/dkify` is measured and is at most 8 non-blank lines (the prototype measured 6). `CORE_LINES` is never raised by this feature. If `src/dkify` plus this feature's lines would exceed `CORE_LINES` when T020 runs, the build stops at T020 and reports; it does not land T020 over budget.

## Assumptions

- **Built on v3.9.0**, not stacked on 740-requirement-trace or 741-grounding-notes. It calls no code from either: v3.9's `ground.py` already has the node reader, the drift rule and `ground status`. `/dk-model init` reads `dkify --json ground status`, whose keys are v3.9's (`ground.py:51-65`).
- **The model is opt-in by its files.** A project without `.dk/model/` sees a SKIP and nothing else. dkify's own repository gets no model in this feature.
- **Nodes are hand-written.** dkify writes only `INDEX.md`; a project's renderer writes its generated lines. A person or an agent checks a node's claim against the code; that check is the point.
- **Overlaps are warnings everywhere.** Two features touching one node in sequence is ordinary work. The warning makes the second feature's author read the first spec, which is what the example needed.
- **Specs edited but not committed in other worktrees are not scanned.** Their branches are.

## Clarifications

### Session 2026-10-20

The five answers below were recorded for the first plan. The re-scope keeps the last one and supersedes the rest.

- Q: Where does a generated section's command live: in `.dk/config.toml`, or in the section's start marker? → A: In the start marker. (source: assumption) — **Superseded** by the re-scope's first answer below.
- Q: Does "two open specs that cite the same node" mean only specs that change the node, or also specs that rely on it? → A: Both kinds. (source: assumption) — **Met by v3.9 in effect**: v3.9 warns on any shared citation, which includes both.
- Q: What makes a spec "open"? → A: Not finished on the default branch. (source: assumption) — **Cut** (FR-010): v3.9 reads open branches.
- Q: Does the check fail or warn in CI, and under which key? → A: `check.model`, default `error`. (source: assumption) — **Cut** (FR-011): v3.9's leg fails on a finding.
- Q: Is `dkify model init` a core command? → A: No. The agent pass is `/dk-model init`, a command body. (source: assumption) — **Kept**. v3.9's `dkify model init` writes the skeleton the pass starts from.

### Session 2026-10-20 (re-scope against v3.9)

- Q: Does dkify run render commands for config-generated lines (`dkify model render` running a command named in a marker, with a digest in the end marker), or does the project's renderer write them, checked by a `command` tag? → A: The project's renderer and a tag. (source: assumption, for the core budget) — The tag mechanism exists (`tags.py:1-25`), runs in `dkify check`, and fails closed. The core route measured about 17 to 24 more lines on the prototype (research.md R3), against 25 free lines for the whole 739–743 stack. If the stack's budget gets room, the core route is the alternative on file.
- Q: Does this feature still stack on 740 and 741? → A: No. (source: v3.9 code) — v3.9's `ground.py` replaces every seam the first plan took from them (research.md R1).
- Q: Does a spec that cites no node, or a missing one, fail the check? → A: No: guidance and `/dk-analyze`. (source: assumption, for the core budget) — With one citation form, a check could not tell a node the feature creates from a typo.
