# Research: 742-product-model

All numbers here come from code at `07e8476b`, from the planned contracts of 740-requirement-trace and 741-grounding-notes, and from four bounded spikes I ran on 2026-10-20 in my scratch directory with this checkout's `uv run --frozen python`. None of them is committed. The real repository behind #711's example was read only for counts. Its names are not written here; R10 reduces it to a fixture with neutral names.

## R1 — The node format, and what it reuses from 741

**Question**: how is a node written, so that one parser and one staleness rule serve both grounding notes and the model?

**Decision**: a node is a grounding fact with more lines in it (D-2026-10-20-model-node-format):
- the heading is 741's `FACT`, `## <id>: <claim>`, and it runs to the next level-1 or level-2 heading, as a fact does (741 `contracts/note-format.md`);
- its source lines are 741's `CITE` lines (`Sources:` or `Proof:`, paths at a commit, an optional digest), judged by `ground.check`;
- 742 adds `For: <who>`, `Changed by: `.dk/specs/<feature>/``, bold invariants `**<AREA>-<n>**`, and at most one generated section.

One area per file, `.dk/model/<area>.md`, the same area grammar as `.dk/ground/`.

The parser is 741's `ground.facts(text)`. In 741 it is private to the command, and its return shape is not in the seam contract. 742 needs four things from it per fact: the id, the claim, its first and last line, its parsed source lines (each with its line number), and the problems 741 already detects (malformed line, duplicate id). The change is in 741's module, as its `contracts/seam.md` asks: `facts()` becomes part of the seam, and each fact carries `end`, its last line. About two lines. `contracts/seam-use.md` fixes the shape. 741's `contracts/seam.md` gets the same section in the same row.

**Rationale**:
- One grammar for every claim about the system: a fact in `.dk/ground/` can be promoted to a node by moving it and adding lines.
- One staleness rule (741 R10): "the code behind a node changed and the node did not" is exactly "a source line is not fresh".
- Plain markdown that a person can review in a PR.

**Alternatives considered**:
- YAML front matter per node, or a JSON sidecar: a second parser and a format agents edit badly.
- A node per file: hundreds of files for a real product, and an area's prose has no home.
- A second heading grammar (`### node:`): two parsers for one idea.

## R2 — Staleness after a squash merge and in a shallow clone

**Question**: the first Done-when bullet must hold on the PR, on the default branch after a squash merge, and in a `--depth 1` clone. Does 741's rule do that for nodes, and in which order must a change commit its code and its node?

**Spike** (`stale_spike.py`, 741's rule re-implemented from its contract): a bare origin; a branch that changes a config file in one commit and then commits a node citing that commit, pinned; a squash merge; the branch deleted; then `git clone --depth 1 --no-local`.

| Case | State |
|---|---|
| A. On the branch, full clone (the PR's CI) | fresh |
| B. Depth-1 clone after the squash merge, pinned | fresh (by digest) |
| C. The same, without a digest | unknown (`commit … is not in this clone`) |
| D. Depth-1 clone, the cited file changed later without the node | stale (`changed since its digest …`) |

**Decision**:
- Nodes use `ground.check` and `ground.pin` unchanged.
- A node that is not `fresh` is a finding, whatever the reason; `unknown` is never taken as current (FR-002, FR-003).
- The order that works is two commits: commit the code, then check the node, cite HEAD (`git rev-parse --short HEAD`), pin, and commit the node. A node committed with its code cites the parent, where the code was different, so it is stale. Every finding carries that fix, and `/dk-model update` and the feature's last task follow it.
- `dkify model render` pins every unpinned line of the areas it is given, so one command after the citation does the pinning.

**Rationale**: case B is the default branch after every merge of dkify's own repository. Without a digest, every node on `main` would be `unknown` after its first squash merge.

**Alternatives considered**:
- Cite the merge base instead of the branch commit: the merge base does not hold the new code, so the node would be stale at once.
- Compare file contents to a digest only, with no commit: the commit is what a reader checks out to see what the node was written against.

## R3 — Generated sections

**Question**: how are configuration-derived sections produced, and how is a hand edit, or a config change never rendered, caught without running anything in CI?

**Decision** (D-2026-10-20-model-render-in-marker):
- The command lives in the start marker, `<!-- dk:render <command> -->`. The end marker carries the body's digest, `<!-- dk:render:end <12 hex> -->`: the first 12 hex characters of the SHA-1 of the body's UTF-8 bytes.
- The sources of truth are the paths of the node's first source line, which therefore cites the configs and the renderer.
- `dkify check` runs no command. A hand edit shows as a body that does not match its digest. A config change never rendered shows as a stale source line, through R2's rule.
- `dkify model render [<area> …]`:
  - refuses a section whose cited paths have uncommitted changes, or whose state cannot be read;
  - runs the command with `proc.run` in a shell, from the project root, with a fixed 120 s timeout (`proc.py:151`), so a signal ends it and everything it started;
  - refuses output that holds a render marker;
  - writes the body, the digest and the re-cited source line (HEAD), atomically per file;
  - then pins the areas through `ground.pin`.
- `render` re-cites only the line of a generated section. A hand-written node is re-cited by the person or agent who checked it, never by dkify.

**Rationale**:
- The node file says how it is made. A reviewer sees the command in the diff, and no config table is needed.
- CI never executes repository commands on behalf of the model, so a PR from a fork cannot run code through `dkify check`.

**Alternatives considered**:
- A `[model.render]` table in `.dk/config.toml`: a second place to look, and one more `FREE_TABLES` entry (`config.py:22`).
- Re-rendering inside `dkify check` and comparing: it runs code in CI, and the output can depend on the machine.
- Hashing the sources into the end marker instead of the body: it would miss a hand edit of the body.

## R4 — Invariants and the tests that hold them

**Question**: how do invariants cite tests, with which ids, and what does the trace not cover?

**Decision** (D-2026-10-20-model-invariant-prefix):
- 740's `check.trace(project, cfg, docs)` runs once over every area, with each area file as a doc, `scope = None` (every test file counts), and a copy of `cfg` whose `check.trace_prefixes` are the areas in capitals (`jobs` gives `JOBS`). This is the "caller with another id family" case of 740's `contracts/cli.md` (Python seam).
- Its findings come through verbatim: `model/<area> <ID>: no test cites it`, the exemption errors, and `<file>:<line>: cites <ID>, which no spec defines`.
- 742 adds the two checks the trace does not make:
  - an invariant id defined twice in the model: the trace keeps the first definition and says nothing;
  - an area whose prefix is also a requirement prefix (`check.trace_prefixes`, default `FR`, `SC`): a test's `FR-3` would cover both.
- `model show` prints, per invariant, the first citation in `covered`, the evidence in `exempt`, or `no test cites it`.

**Rationale**: the trace already has the grammar, the ranges, the exemptions, the test globs and its one git call. A second scanner would duplicate about 45 lines (740 R6).

**Alternatives considered**:
- One prefix for the whole model (`INV-12`): ids collide when two branches add invariants to different areas.
- Node-qualified ids (`jobs/job-a#1`): the trace's grammar is `<P>-<digits>`, and changing it is 740's scope.

## R5 — The spec line and the rules on specs

**Question**: how does a spec say which nodes it changes, what can be checked, and what of the specs written before the model?

**Decision**:
- One line in the spec header: `**Product model**: changes `<area>/<id>`, …; relies on `<area>/<id>`, …` or `**Product model**: no product change`. Parts are separated by `;`, and nodes are backticked. The regex is `^\*\*Product model\*\*:(.*)$` (multi-line).
- `templates/spec.md` gets a comment line under the header (`<!-- With a product model … -->`). A comment never matches, so an unfilled template is still "no line". `/dk-specify` writes the real line when `.dk/model/` exists.
- The rules apply to features in this checkout that are not finished on the default branch (FR-008, FR-009):
  - no line: a finding;
  - changes a node, and no row declares `.dk/model/<area>.md` or `.dk/model/`: a finding, once `tasks.md` exists;
  - relies on a node the model does not have: a finding;
  - every row done or held here: each changed node exists and its `Changed by:` names the feature.
- "Finished on the default branch" means the default branch's `tasks.md` for the feature has rows and each is done (`[x]`) or held (`Row.held`, `tasks.py:71`). That is the same test 740 uses to pick traced features.
- Specs finished before the model existed are never asked for the line. They are history.
- No default branch (`tags.default_branch` returns None, `tags.py:220-232`): a feature counts as finished when its rows are done or held in this checkout, so FR-009 does not fire.

**Rationale**:
- A line in the header is where `/dk-specify` already writes the feature's identity (`templates/spec.md:3-4`), and a reviewer sees it first.
- `Changed by:` is checked at the PR, not derived from history, because squash merges erase which feature made a change.

**Alternatives considered**:
- A section `## Product model` with a bullet list: more to parse, and it invites prose.
- Inferring the changed nodes from the files a feature's tasks declare, matched against node sources: it finds the code-level overlap, not the behavioural one. The example's contradiction was about a job's role, and only one of the two specs touched its code.

## R6 — Open specs on every branch, and the scan's cost

**Question**: how are the open features found on every branch at a bounded cost, and should 676's ref reading be factored or copied?

**Spike** (`scan_spike.py`, on dkify's own clone, 2026-10-20): 166 refs, 128 distinct tips, 35 distinct `.dk/specs` trees, 29 features, 462 asks of `<tree>:<feature>/spec.md|tasks.md`, 431 found, 72 distinct blobs (1,470,322 bytes). It took 5 git calls (no `ls-remote`), in 76 ms on a first run and 42 ms on a second:
1. `for-each-ref` of heads and remotes;
2. `cat-file --batch-check` of `<tip>` and `<tip>:.dk/specs`;
3. `show` of the distinct trees, split per tree on its `tree <id>` header;
4. `cat-file --batch-check` of `<tree>:<feature>/spec.md` (and `tasks.md` at the default branch's tree);
5. `cat-file --batch` of the distinct blobs.

**Decision** (D-2026-10-20-model-spec-trees-helper):
- Factor calls 1 and 2, `ls-remote`, and the `show` out of `features.taken_numbers` (`features.py:100-127`) into `features.spec_trees(project)`. It returns the refs, each tip's specs tree, each tree's feature names, the unfetched origin branches, and whether origin could not be listed or the trees could not be read.
- `taken_numbers` keeps its three warnings, word for word: 676's tests assert them.
- `model.py` adds the two reads (calls 4 and 5).
- Cost: `spec_trees` is about +10 lines net in `features.py`. A copy in `model.py` would be about 13, and would be a second ref reader to keep in step with 676 and #704's rules. The helper costs fewer lines.
- `cat-file --batch` sizes are bytes, but `paths.git` decodes text (`paths.py:86-92`). `paths.git` takes `input` as bytes and then returns bytes (`text=not isinstance(input, bytes)`): one changed line, no new one.
- The legs' git calls: two for `ground.check`, one for the trace, and six for the scan (`for-each-ref`, `ls-remote`, two `cat-file --batch-check`, `show`, `cat-file --batch`). That makes nine. A tenth, `git remote`, runs only when `ls-remote` fails, to tell offline from no origin, as 676 does (FR-015). `tags.default_branch` reads from disk first (`tags.py:221-225`).
- A feature's stance is its first copy: this checkout, then local branches, then remote-tracking ones (for-each-ref order). So an unpushed edit wins over its own branch's tip.
- Overlap rule (D-2026-10-20-model-open-spec-overlap): a feature is open unless the default branch finishes it. Two open features touch a node when one changes it and the other changes it or relies on it. One warning per node and pair. Never a failure.

**Rationale**: the example's two specs were open at the same time on two branches, and one branch carried no number. Only a scan of every tip finds that. The cost is the 676 cost plus two batched reads.

**Alternatives considered**:
- Scan only branches whose names carry a feature number: misses the example (#704 made the same call for numbers).
- `git log --all` over `.dk/specs/*/spec.md`: one call, but it walks history (seconds on a large repository) and gives commits, not tips.
- Fail on overlaps: two features touching one node in sequence is ordinary work.

## R7 — The check level, CI and staged work

**Question**: does the leg fail, and where does it run?

**Decision** (D-2026-10-20-model-check-level):
- `check.model = "error" | "warn" | "off"`, default `error`, in `config.CHOICES` (`config.py:26-41`) and `[check]` of `config.defaults.toml` (`config.defaults.toml:24-26`). Its comment names each word, which a test holds.
- A project opts in by creating `.dk/model/`, so the default fails. `warn` prints findings as warnings and passes. `off` is a SKIP. Overlap warnings print whenever the leg runs.
- The `model` leg is the last of `check.LEGS` (`check.py:132`), after 740's `trace`. It is imported lazily, so `dkify check` in a project without a model pays one directory listing.
- CI: the template `share/templates/github-ci.yml:32` checks out with `fetch-depth: 0`, so every origin branch is a remote-tracking ref and the scan sees them all; `dkify check --format github` (`github-ci.yml:73`) turns a FAIL into an annotation (`check.py:163-165`).
- Staged PRs (`/dk-stage`): a stage whose code changes a node's sources fails `dkify check` until that stage also updates the node, so `/dk-stage init` puts the node update into such a stage. `/dk-build`'s stage exit already runs `dkify --json check` (`dk-build.md:42`) and needs no change.
- `dkify model status` is the leg on demand, with findings as plain lines and exit 1 on any. It runs even when `check.model = "off"`, as 740's `--trace` does.

**Alternatives considered**:
- Default `warn`, as 740's trace: the issue asks that the check fail a PR that changes a node's code without the node. A trace finding is an id without a test; a model finding is a false statement about the product.
- A gate per task: the node update is the feature's last row, so every earlier task would fail.

## R8 — `/dk-model` is a command body, not core

**Question**: where do `init` (seeding) and `update` (after a change) live?

**Decision** (D-2026-10-20-dk-model-command-body):
- A new body, `share/commands/dk-model.md`, carries both procedures. Core gives it `dkify model render`, `status` and `show`.
- `init`: read `dkify --json ground status`; re-check stale facts against the code; draft one node per user-visible behaviour with its sources; render and pin; run `model status`; commit nothing; print the review list.
- `update <node>…`: commit the code first; read the node against the code; edit the claim, invariants and `Changed by:`; cite HEAD; `dkify model render <area>`; commit the node.
- Rendering adds one line to the AGENTS block's command list. The block is 4,875 bytes against `test_agents_block_budget`'s 8,192 (`tests/acceptance/test_budgets.py:45`).
- The dogfood test (`tests/acceptance/test_dogfood.py:54-58`) needs the re-rendered `AGENTS.md` committed. The row runs the guarded two-line sync from AGENTS.md's notes, so `.git/hooks` gets no commit-msg hook.
- `dk-model` joins `validate.CORE_COMMANDS` (`validate.py:465-469`), so no harness can take the name, and `test_bodies_exist` (`tests/unit/test_skill_lint.py:68-75`).
- The skill lint's CLI map gains `"model": {"status", "show", "render"}` (`test_skill_lint.py:19-41`), and `KNOWN_DK_PREFIXES` gains `.dk/model/` (`:50`).
- Codex allows `dkify model status` and `dkify model show` without a prompt (they only read). `render` runs project commands, so it keeps Codex's prompt (`share/hooks/codex-dkify.rules`).

**Rationale**: dkify's rule is that the agent does the work and dkify reports and verifies. A core `model init` that starts an agent with write tools would be new ground for core, for a pass that runs once per project.

**Alternatives considered**: a core `dkify model init` that writes skeleton nodes from the notes, with no judgement (it seeds unchecked claims, which US6 forbids); a section in `/dk-specify` (it would run on every spec, not once).

## R9 — The guidance bodies and their sizes

Byte sizes at `07e8476b` against `MAX_BYTES = 9 * 1024` (`test_skill_lint.py:16`): `dk-specify` 2,879, `dk-plan` 3,953, `dk-tasks` 4,114, `dk-analyze` 5,719, `dk-stage` 5,955. 740 and 741 add to `dk-specify`, `dk-plan`, `dk-tasks` and `dk-analyze`, each well under 1 KiB. Each 742 edit is one to three sentences, under 500 bytes per body:
- `dk-specify`, after the spec is written (step 4, `dk-specify.md:20`): with `.dk/model/`, write the `**Product model**:` line; run `dkify --json model status`; reconcile each overlap it names by reading the other spec, and say what was reconciled under Assumptions.
- `dk-plan`, step 3 (`dk-plan.md:15`): read `dkify model show <area>` for the nodes the spec names. Fresh nodes are the current behaviour; a stale node is re-checked against the code before the plan relies on it.
- `dk-tasks`, step 6 (`dk-tasks.md:31`): a feature that changes nodes ends with a `[kind:docs]` row that runs `/dk-model update` for them, after the code rows, declaring `.dk/model/<area>.md`.
- `dk-stage`, init step 2 (`dk-stage.md:24`): a stage whose code changes a node's sources also takes that node's update row.
- `dk-analyze`, step 4 (`dk-analyze.md:24`): `dkify --json model status`. Each finding is a high, and each overlap a medium, with `"source": "model"`. Step 6's source list (`:31`) gains `model`.

A lint test holds each mention, with a planted body that lacks it.

## R10 — The reduced fixture

**Question**: which project do the tests use, so that SC-005 holds and no name from the example lands in dkify?

**Decision**: `research/model-fixture/` in this feature folder, copied by T003 into `tests/fixtures/model-example/`. Its README gives the provenance and the copy map. It keeps the shape and counts of the example's scheduler config and job inventory:
- 22 jobs (19 enabled), and 6 removed, kept by name;
- 20 cron and 2 fixed-interval schedules, one with jitter;
- 15 command jobs and 7 agent turns;
- reports: 5 post to a channel, 5 post nothing, 12 post nothing and name a default target;
- 2 channels, and no person.

It also holds a renderer, the code of two jobs, a check script citing `JOBS-1` to `JOBS-3`, the area file with three nodes, two grounding notes, and two finished features. Every name is neutral: `job-<letter>`, `channel-<letter>`, `removed-<letter>`, `NNN-<plain words>`, and commit `0000000` until a test replaces it. The fixture's own test asserts those patterns for every name and path, with no list of real names. The fixture holds no `.dk/` folder of its own (the copy map adds it), so no dkify run takes the feature folder for a project.

I checked it by hand. `python3 scripts/model/jobs.py` prints the 24-line table that the area file holds, with a matching digest. `sh tests/jobs.sh` passes. The node, note and source lines match 741's grammar. `tasks.parse_text` reads both finished features' rows as done.

## R11 — How it fits 739, 740, 741, 678 and 743

- **740-requirement-trace**: `check.trace` is called once with the model's docs (R4). 742 adds no second trace and no config key of 740's.
- **741-grounding-notes**: `ground.cite`, `ground.check` and `ground.pin` are used unchanged. `ground.facts` joins the seam with an `end` key (R1). 741's `D-2026-10-20-no-ground-check-leg` says that 742 adds a check for nodes: this is it.
- **739-feature-rename**: its rename rewrites inline-backtick `.dk/specs/<old>/` paths in Markdown, so `Changed by:` lines follow a rename. A stale ref holding the old name can show the feature twice until it is updated (spec Edge cases).
- **678-merged-head-gates**: nothing changes there. Merging 740 and 741 into this branch makes it NOT VERIFIED until a full run, which T016 provides.
- **743-remote-gates** (Nick's PR raises `CORE_LINES` to 15,000): the stack is over 13,500 until it lands. Philipp accepted that on 2026-10-20.
- **Merge order** (T002): this branch merges `740-requirement-trace` and `741-grounding-notes` once their code rows are done, keeping both sides in `UPGRADING.md`, `capabilities.toml`, `config.defaults.toml`, `cli.py`, `test_skill_lint.py` and the bodies. **PR order**: #739, #749, #750, then 740-requirement-trace and 741-grounding-notes in either order, then 742-product-model. Its PR opens after both merge, or as a draft based on 741's branch whose description says that it also carries 740.

## R12 — Core lines

Counted as `test_core_line_budget` counts: non-blank lines of `src/dkify/**/*.py`. Base: 13,489 at `07e8476b`. The estimate comes from a prototype of the whole design (`model_proto3.py`, 203 non-blank lines, plus one warning line) that parses with this checkout's Python. It cannot run until 740 and 741 exist.

| Area | Lines |
|---|---|
| `model.py`: docstring, imports, patterns, `digest`, `_text`, `areas` | 29 |
| `model.py`: `nodes` (parse, markers, states in one `ground.check`) | 20 |
| `model.py`: `spec_line`, `finished`, `_read`, `open_specs`, `overlaps` | 48 |
| `model.py`: `trace`, `findings` | 32 |
| `model.py`: `leg` | 14 |
| `model.py`: `render` | 28 |
| `model.py`: `show`, `cmd_model`, `register` | 33 |
| `features.py`: `spec_trees`, and `taken_numbers` calling it | 10 |
| `check.py`: the `LEGS` entry, lazily imported, and the docstring | 2 |
| `config.py`: `CHOICES` entry | 1 |
| `cli.py`: `COMMAND_MODULES` | 1 |
| `ground.py`: `facts` carries `end` | 2 |
| `paths.py`: `git` takes bytes (a changed line) | 0 |
| **This feature** | **about +220** |

The range is about 200 to 235. The trim pass (T015) works inside these modules only. Running totals: 13,489 at `07e8476b`, plus 740 (about 84) and 741 (about 101), plus 742 gives about 13,894. With 739's about 100, it is about 13,994. That is over 13,500 and under 15,000.
